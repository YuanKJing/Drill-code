"""A RAX controller context (``ctx``) over the newstruct simulator, so an unmodified RAX bundle runs in our sim.

A RAX controller's ``main(ctx)`` only talks MCP: ``ctx.call(tool, **arguments)`` returns
``{"content": [{"type": "text", "text": <JSON>}, <image blocks>]}`` or raises ``RuntimeError("MCP tool failed: ...")``.
The replies are built here by RAX's own code, imported read-only from the checkout ($NEWSTRUCT_RAX):

- the episode: ``services/dexjoco/session.py`` ``DexjocoSession`` (observation, calibration, depth, ``chunk_step``,
  ``hold``, frames, termination and success), subclassed only to run on a newstruct ``Sim(images=True)``
  (newstruct/sim.py: the official env built as a RAX episode builds it) and to write no operator files or video;
- the packets: ``services/dexjoco/backend.py`` ``DexjocoBackend`` (attachments, PNG/uint16-mm depth encoding with
  ``meters_per_unit``, ``transition``, ``frame_sequence``, preview, pixel_to_position, rotation_math), subclassed only to
  talk to the in-process episode and to write no frame files;
- the MCP layer: ``services/controller/gateway.py`` ``Gateway`` (JSON-RPC, validation, ``sanitized``, ``episode_limits``,
  ``episode_ended``, ``task_complete``, error replies), and the sandbox's own rule that once the episode has ended every
  further request is answered ``Episode ended; artifact cleanup only`` (services/controller/sandbox.py).

Differences from a RAX episode, none of which changes what the controller is sent except the noted fields:
frame files are not written (``frame_sequence`` paths point where RAX would put them; intermediate frames are only
counted), ``dexjoco_preview_run`` runs RAX's ``PreviewSession`` in this process (one per context instead of one per
episode; it rebuilds its start state every run) so ``preview_seconds`` differs, there is no real-time pacing unless
``realtime=True`` (the official step only sleeps to 30 Hz; the hanoi env's wall-clock illegal-reset delay acts only
after the episode has terminated), the bundle subprocess runs without bubblewrap, and Gemini is not available.

In-process use (the inner loop runs a program through the same interface it is deployed with):

    ctx = ShimContext("bimanual_hanoi_wide")
    ctx.start_formal(0)            # formal layout 0: seed 0, first reset, exactly as RAX; or ctx.start(layout={...})
    reply = ctx.call("dexjoco_observe")
    ctx.outcome()                  # {"task_complete": ..., "step_id": ..., ...} as RAX's evaluation reads it

Run a bundle (its controller.py) on formal layouts, as RAX's sandbox runs it (runtime.py JSON-RPC over stdin/stdout,
the host Python the sandbox uses, the same environment variables and resource limits):

    PYTHONPATH=harness-src/imprint "$NEWSTRUCT_RAX/runtime/envs/dexjoco/bin/python" \\
        -m newstruct.bridge.ctx_shim --bundle <dir> --task bimanual_hanoi_wide --layouts 0 2 4 \\
        --workspace-path code/hanoi --out results.jsonl --log-dir logs [--trace]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import random
import resource
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import numpy as np

RAX = Path(os.environ.get("NEWSTRUCT_RAX") or os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco"))  # as newstruct.sim.RAX
HOST_PYTHON = RAX / "runtime/envs/host/bin/python"  # the sandbox runs bundles with the supervisor's (host) Python
RUNTIME_API = RAX / "auto_research_agent/api/runtime.py"  # the controller runtime the sandbox mounts at api/runtime.py
os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("PYOPENGL_PLATFORM", "egl")
if Path("/usr/share/glvnd/egl_vendor.d/10_nvidia.json").is_file():  # as services/dexjoco/process.py
    os.environ.setdefault("__EGL_VENDOR_LIBRARY_FILENAMES", "/usr/share/glvnd/egl_vendor.d/10_nvidia.json")
if str(RAX) not in sys.path:
    sys.path.append(str(RAX))

from services.controller.gateway import PRIVATE, Gateway  # noqa: E402
from services.dexjoco import tasks as T  # noqa: E402
from services.dexjoco.backend import DexjocoBackend  # noqa: E402
from services.dexjoco.objects import read_all as read_live  # noqa: E402
from services.dexjoco.session import CLICK_MOUSE_PREROLL, DexjocoSession, _jsonable_info, _Tap  # noqa: E402
from services.mcp_contract import Contract  # noqa: E402
from services.mcp_reply import _TASK_EVALUATION_KEYS  # noqa: E402
from services.simulator.io import (PartialExecutionError, RejectedBeforeAction, SimulatorError,  # noqa: E402
                                   require)

FINALIZATION_SECONDS = 10  # BundleSandbox.finalization_seconds: the controller's time to exit after the episode ends
# The formal limits of every (b) session (configuration.json "formal"); wall_seconds follows the task.
LIMITS = {"cpus": 4, "memory_mb": 8192, "artifact_bytes": 10737418240, "open_files": 128}
_TINY = np.zeros((1, 1, 3), dtype=np.uint8)


# ---------------------------------------------------------------------------------------------------- episode
class ShimSession(DexjocoSession):
    """RAX's episode on a newstruct Sim: RAX's observation, calibration, depth, step, hold and frame code; no operator
    files, video or live frames; intermediate frames (saved by RAX, never returned to the controller) only counted."""

    def __init__(self, task, collection, include_depth):
        super().__init__(tempfile.gettempdir(), task, collection, include_depth=include_depth)  # creates nothing
        self.sim = None
        self.outcome = None

    def attach(self, sim):
        """Use ``sim`` (Sim(images=True)) as the environment, with RAX's pass-through tap around the gym env."""
        if not isinstance(sim.env.env, _Tap):
            sim.env.env = _Tap(sim.env.env)
        self.sim, self.env, self.tap = sim, sim.env, sim.env.env

    def begin(self, *, layout_id=None, layout=None):
        """DexjocoSession.reset on the attached env: a harness layout id (official seed; the env must be freshly built
        with it) takes ``episode + 1`` resets, as the official evaluation; otherwise one reset on ``layout``."""
        require(self.episode_id is None, "One episode per session")
        if layout_id is not None:
            self.layout_id = int(layout_id)
            self.layout = T.layout(self.task, self.collection, self.layout_id)
            for _ in range(self.layout["episode"] + 1):
                self.sim.reset()
        else:
            self.layout_id, self.layout = None, {"seed": None, "episode": None}
            self.sim.reset(layout)
        self.initial_state = np.asarray(self.tap.last_obs["state"], dtype=np.float64).tolist()
        self.initial_info = _jsonable_info(self.tap.last_info)
        self.initial_live = read_live(self.tap.unwrapped._data, self.info["env_name"])
        for _ in range(self.info["preroll_steps"]):
            self.env.step(action=CLICK_MOUSE_PREROLL)
        label = self.layout_id if self.layout_id is not None else "sim"
        self.episode_id = f"{self.task}_{self.episode_mode}_{label}_{uuid.uuid4().hex[:8]}"
        self.step_id = 0
        self.in_stay = False
        self.obs = self._agent_observation()
        return {"episode_id": self.episode_id, "step_id": 0, "native_step_limit": self.step_limit}

    def _agent_observation(self, *, depth=None):
        if depth is False:  # an intermediate frame of a motion: RAX saves it as files, the controller never gets it
            return {"state": np.asarray(self.env.obs["state"], dtype=np.float64).tolist(),
                    "instruction": self.config["prompt"], "step_id": int(self.step_id)}
        return super()._agent_observation(depth=depth)

    def _after_step(self):
        self.sim.steps += 1
        return super()._after_step()

    def _write_operator_state(self, reason=None):
        pass

    def _write_goal_report(self, reason):
        pass

    def _write_summary(self, reason):
        if self.episode_id is None:
            return
        self.outcome = {"reason": self.finish_reason or reason, "complete": bool(self.terminated),
                        "native_success": bool(self.success), "native_control_steps": self.step_id}

    def close(self):  # the context owns the env
        pass


class _SimLink:
    """The backend's handle of the in-process episode, in place of DexjocoProcess (the simulator process): the same
    identity-checked requests, step_id tracking and error kinds as the RPC client."""

    def __init__(self, session=None, run_id=None):
        self.session, self.run_id = session, run_id
        self.episode_id = session.episode_id if session else None
        self.step_id = session.step_id if session else 0
        self.metadata = session.metadata if session else None
        self.finished = session is None
        self.process = self.output_dir = None

    @property
    def active(self):
        return self.episode_id is not None and not self.finished

    def request(self, op, **kwargs):
        if self.episode_id is None or self.finished:
            raise RuntimeError("No active DexJoCo episode")
        try:
            result = self.session.dispatch(op, {"episode_id": self.episode_id, "step_id": self.step_id, **kwargs})
        except RejectedBeforeAction as exc:  # services/simulator/rpc.py reports it as "<type>: <message>"
            raise RejectedBeforeAction(f"{type(exc).__name__}: {exc}") from exc
        except Exception as exc:  # noqa: BLE001 - as the RPC server: the episode continues where it stands
            state = {"episode_id": self.session.episode_id, "step_id": self.session.step_id}
            if state["episode_id"] == self.episode_id:
                self.step_id = int(state["step_id"])
            kind = PartialExecutionError if isinstance(exc, PartialExecutionError) else SimulatorError
            raise kind(f"{type(exc).__name__}: {exc}", state) from exc
        if isinstance(result, dict) and result.get("step_id") is not None and result.get("episode_id") == self.episode_id:
            self.step_id = int(result["step_id"])
        return result

    def finish(self, reason):
        self.finished = True
        return self.session.finish(reason) if self.session else None

    def stop(self):
        self.finished = True


class _Preview:
    """RAX's robot-only preview (services/dexjoco/preview_session.PreviewSession) in this process, in place of
    PreviewProcess. Global RNG state is saved and restored around each run so the episode's stream is untouched."""

    def __init__(self, task, enabled=True):
        self.task, self.enabled = task, enabled
        self.session = None
        self.metadata = None

    def run(self, initial_state, actions):
        if not self.enabled:
            raise RuntimeError("dexjoco_preview_run is disabled in this shim context")
        if self.session is None:
            from services.dexjoco.preview_session import PreviewSession
            self.session = PreviewSession(self.task)
            self.metadata = copy.deepcopy(self.session.metadata)
        np_state, py_state = np.random.get_state(), random.getstate()
        try:
            result = self.session.dispatch("run", {"initial_state": initial_state, "actions": actions})
        except RejectedBeforeAction as exc:
            raise RejectedBeforeAction(f"{type(exc).__name__}: {exc}") from exc
        finally:
            np.random.set_state(np_state)
            random.setstate(py_state)
        for frame in result["frames"][:-1]:  # saved by RAX, never returned: skip their PNG encoding
            frame["images"] = {name: _TINY for name in frame["images"]}
        return result

    def stop(self):
        if self.session is not None:
            self.session.close()
            self.session = None


class ShimBackend(DexjocoBackend):
    """RAX's DexJoCo backend (packets, validation, preview, pixel geometry) over the in-process episode."""

    def __init__(self, task, *, observation_profile="rgbd", external_perception=False, preview=None):
        self.config = SimpleNamespace(task=task, observation_profile=observation_profile, benchmark="dexjoco",
                                      external_perception=external_perception, exploration_envs=1, subagents=0,
                                      agent_formal=False)
        self.info = T.task_info(task)
        self.contract = Contract.from_config(self.config, isolated=True)
        self.observation_profile = self.contract.observation_profile
        self.frame_workspace = self.frame_root = None
        self.sim = _SimLink()
        self.preview = preview or _Preview(task, enabled=False)
        self._evaluation = None
        self._raw = None
        self._environment_spec = None

    def attach(self, link, mode):
        self.sim, self._raw, self._evaluation = link, None, None
        limit = T.native_step_limit(self.config.task)
        self._environment_spec = {"benchmark": "dexjoco", "episode_mode": mode, "episode_step_limit": limit,
                                  "native_step_limit": limit, "control_frequency_hz": T.CONTROL_HZ,
                                  "startup_seconds": 0.0}

    def _save_sequence(self, records, contents, transition, *, kind="dexjoco"):
        """The sequence id and manifest path RAX's backend would write; no files."""
        sequence_id = f"seq_{self.sim.step_id:06d}_{uuid.uuid4().hex[:8]}"
        logical = Path("runtime") / "frames" / kind / (self.sim.run_id or "unscoped") / sequence_id
        return sequence_id, (logical / "manifest.json").as_posix()

    def evaluate(self, agent_assessment=None, confidence=None):
        session = self.sim.session
        return {"status": "completed", "task_complete": bool(session.success), "episode_id": session.episode_id,
                "step_id": session.step_id, "task": self.config.task, "evaluation_kind": "binary_task_completion"}

    def close(self):
        pass


# ---------------------------------------------------------------------------------------------------- context
class ShimContext:
    """``ctx`` for RAX controllers on newstruct's Sim. One episode at a time; a new episode resets the MCP layer."""

    def __init__(self, task, *, observation_profile="rgbd", external_perception=False, preview=True,
                 realtime=False, trace=None):
        if external_perception:
            raise ValueError("Gemini (external_perception) is not available in the shim")
        self.task = task
        self.observation_profile = observation_profile
        self.realtime = realtime
        self.preview = _Preview(task, enabled=preview)
        self.trace = open(trace, "a") if trace else None
        self.sim = self.session = self.backend = self.gateway = None
        self.finalizing = False
        self.ended_at = None
        self._sequence = 0

    # ------------------------------------------------------------------ episodes
    def _new_sim(self, seed):
        from newstruct.sim import _NO_SLEEP, Sim
        self.close_sim()
        self.sim = Sim(self.task, seed=seed, images=True)
        if not self.realtime:
            self.sim._envmod.time = _NO_SLEEP  # no 30 Hz wall-clock pacing; rendering and physics unchanged

    def start_formal(self, layout_id):
        """Formal (official evaluation) layout ``layout_id`` (0..149), built exactly as RAX builds it."""
        return self._start_official(T.FORMAL_COLLECTION, layout_id)

    def start_exploration(self, layout_id):
        """Exploration layout ``layout_id`` (first reset of seed 1000 + id), as a RAX exploration/rehearsal episode."""
        return self._start_official(T.EXPLORATION_COLLECTION, layout_id)

    def _start_official(self, collection, layout_id):
        lay = T.layout(self.task, collection, int(layout_id))
        self._new_sim(lay["seed"])  # RAX builds a fresh env per episode, seeded with the layout's seed
        return self._begin(collection, layout_id=int(layout_id))

    def start(self, layout=None, *, seed=0):
        """An episode on an explicit layout (newstruct Sim.reset(layout)); reuses the current env (built with
        ``seed`` if there is none). Sim.reset seeds numpy's and Python's global RNGs from ``episode_seed(layout)``,
        so the episode's draws, its visual randomisation included, follow the layout, not the env's construction
        seed. For the inner loop only: formal layouts go through start_formal."""
        if self.task in ("bimanual_assembly_random", "bimanual_microwave_cook", "bimanual_block_stack6") and layout is not None and set(layout) == {"seed"}:
            # Native RAX constructs the environment with the episode seed before
            # its first reset. Reusing an environment and merely reseeding reset
            # would omit the RNG draws made during construction.
            self._new_sim(int(layout["seed"]))
            return self._begin(T.EXPLORATION_COLLECTION)
        if self.sim is None:
            self._new_sim(seed)
        return self._begin(T.EXPLORATION_COLLECTION, layout=layout)

    def _begin(self, collection, *, layout_id=None, layout=None):
        session = getattr(self, "session_class", ShimSession)(self.task, collection,
                                                             include_depth=self.observation_profile == "rgbd")
        session.attach(self.sim)
        session.begin(layout_id=layout_id, layout=layout)
        mode = "formal" if collection == T.FORMAL_COLLECTION else "exploration"
        self.run_id = f"{'formal' if mode == 'formal' else 'rehearsal'}-{uuid.uuid4().hex}"
        # RAX connects a fresh backend and gateway for every episode (Supervisor._connect).
        self.backend = ShimBackend(self.task, observation_profile=self.observation_profile, preview=self.preview)
        self.backend.attach(_SimLink(session, self.run_id), mode)
        self.gateway = Gateway(self.backend, None, audit=self._audit, charge=_no_gemini, refund=_no_gemini,
                               budget=lambda: None, publish_sequence=self._publish)
        self.token = self.gateway.acquire()
        self.session, self.finalizing, self.ended_at = session, False, None
        self._published = {}
        return {"episode_id": session.episode_id, "layout_id": layout_id, "collection": collection,
                "layout": dict(self.sim.layout)}

    def outcome(self):
        """What RAX's evaluation reads at the end of the controller's run (operator_state native_success), plus the
        layout and step count."""
        s = self.session
        return {"episode_id": s.episode_id, "layout_id": s.layout_id, "layout": dict(self.sim.layout),
                "task_complete": bool(s.success), "native_complete": bool(s.terminated), "step_id": int(s.step_id)}

    def close_sim(self):
        if self.sim is not None:
            self.sim.env.close()
            self.sim = None

    def close(self):
        self.close_sim()
        self.preview.stop()
        if self.trace:
            self.trace.close()
            self.trace = None

    # ------------------------------------------------------------------ MCP
    def handle(self, request):
        """One JSON-RPC message from a controller, answered as RAX's sandbox and gateway answer it."""
        if self.gateway is None:
            raise RuntimeError("No episode: call start_formal/start first")
        if self.finalizing:
            return {"jsonrpc": "2.0", "id": request.get("id"),
                    "error": {"code": -32000, "message": "Episode ended; artifact cleanup only"}}
        response = self.gateway.handle(self.token, request)
        if self.gateway.terminal and not self.finalizing:
            self.finalizing, self.ended_at = True, time.monotonic()
        return response

    def call(self, tool, **arguments):
        """As runtime.Context.call: the request crosses JSON (so non-JSON arguments fail as they would in RAX)."""
        self._sequence += 1
        wire = json.dumps({"jsonrpc": "2.0", "id": self._sequence, "method": "tools/call",
                           "params": {"name": tool, "arguments": arguments}}, allow_nan=False)
        response = self.handle(json.loads(wire))
        if "error" in response:
            raise RuntimeError("MCP tool failed: " + json.dumps({"error": response["error"]}, allow_nan=False))
        result = response["result"]
        if result.get("isError"):
            text = next((b.get("text", "") for b in result.get("content", []) if b.get("type") == "text"), "")
            raise RuntimeError("MCP tool failed: " + text)
        return result

    def _publish(self, value):
        """What RunRecording.sequence publishes for a frame sequence: its fields with the paths rebased to
        runtime/autonomous_controller/runs/<run>/frames/sequence_<n>/ (no files are copied here)."""
        sequence = value.get("frame_sequence")
        if not sequence or not sequence.get("manifest_path"):
            return None
        path = PurePosixPath(sequence["manifest_path"])
        if str(path) in self._published:
            return self._published[str(path)]
        logical = PurePosixPath("runtime/autonomous_controller/runs") / self.run_id / "frames" / \
            f"sequence_{len(self._published):06d}"

        def clean(item):
            if isinstance(item, dict):
                out = {}
                for key, child in item.items():
                    if key in PRIVATE or key.lower() in _TASK_EVALUATION_KEYS:
                        continue
                    if any(x in key for x in ("path", "directory", "root", "artifact_storage")):
                        if isinstance(child, str) and child.startswith(str(path.parent) + "/"):
                            out[key] = str(logical / child[len(str(path.parent)) + 1:])
                        continue
                    out[key] = clean(child)
                return out
            if isinstance(item, list):
                return [clean(x) for x in item]
            return item

        published = self.backend.contract.observation.clean(clean(sequence))
        self._published[str(path)] = published
        return published

    def _audit(self, event):
        """RAX's mcp.jsonl trace format (request arguments, the reply's JSON text as ``returned``), when tracing."""
        if self.trace is None:
            return
        record = {"time": time.time(), "event": event["event"], "tool": event.get("tool")}
        if event["event"] == "mcp_request":
            record["arguments"] = event.get("arguments")
        elif event["event"] == "mcp_result":
            record["returned"] = json.loads(event["result"]["content"][0]["text"])
        else:
            record["error"] = {k: v for k, v in event.items() if k != "event"}
        self.trace.write(json.dumps(record, allow_nan=False) + "\n")
        self.trace.flush()

    # ------------------------------------------------------------------ snapshots (inner loop)
    def snapshot(self):
        """The episode as it stands (simulator, RAX session counters, cached observation, MCP flags)."""
        s, env = self.session, self.sim.env
        return {"sim": self.sim.snapshot(),
                "session": {k: copy.deepcopy(getattr(s, k)) for k in
                            ("step_id", "terminated", "truncated", "success", "in_stay", "obs", "finish_reason")},
                "env": {k: copy.deepcopy(getattr(env, k)) for k in ("_raw_obs", "last_stay_state") if hasattr(env, k)},
                "tap": copy.deepcopy((s.tap.last_obs, s.tap.last_info, s.tap.ever_true, s.tap.sequences)),
                "mcp": (self.gateway.terminal, self.finalizing, self.ended_at)}

    def restore(self, snap):
        s, env = self.session, self.sim.env
        self.sim.restore(snap["sim"])
        for k, v in snap["session"].items():
            setattr(s, k, copy.deepcopy(v))
        for k, v in snap["env"].items():
            setattr(env, k, copy.deepcopy(v))
        s.tap.last_obs, s.tap.last_info, s.tap.ever_true, s.tap.sequences = copy.deepcopy(snap["tap"])
        self.backend.sim.step_id = s.step_id
        self.backend._raw = self.backend._evaluation = None
        self.gateway.terminal, self.finalizing, self.ended_at = snap["mcp"]


def _no_gemini(*_args, **_kwargs):
    raise RuntimeError("Gemini is not available in the shim")


# ---------------------------------------------------------------------------------------------------- bundle runner
def _thread_variables(cpus):
    threads = str(max(1, int(np.ceil(float(cpus)))))  # harness/agent_host.thread_variables
    return {name: threads for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                                       "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")}


def run_bundle(bundle, ctx, *, workspace_path="code/controller", mode="formal", python=HOST_PYTHON, workdir=None,
               wall_seconds=None, finalization_seconds=FINALIZATION_SECONDS, log_dir=None, keep_workspace=False):
    """Run ``bundle``'s controller.py ``main(ctx)`` against ``ctx`` (an episode must be started) as RAX's BundleSandbox
    runs it: ``python -u api/runtime.py <mode> <project> controller.py`` in a workspace with the bundle at
    ``workspace_path``, a writable ``output/``, the sandbox's environment variables and resource limits, JSON-RPC over
    the process's stdin/stdout; prints arrive as ``logs/write``. Not reproduced: bubblewrap (mounts, no network, private
    /tmp; TMPDIR points into the work dir instead). Returns the sandbox's run fields plus ``ctx.outcome()``."""
    work = Path(workdir or tempfile.mkdtemp(prefix="shim-run-"))
    workspace = work / "workspace"
    project = workspace / workspace_path
    shutil.copytree(bundle, project, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (workspace / "api").mkdir()
    shutil.copy(RUNTIME_API, workspace / "api/runtime.py")
    (workspace / "output").mkdir()
    (work / "tmp").mkdir()
    environ = {"HOME": str(workspace), "PATH": f"{Path(python).parent}:/usr/bin:/bin",
               "PYTHONPATH": f"{workspace}:{project}", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
               "PIP_NO_INDEX": "1", "HF_HUB_OFFLINE": "1", "WANDB_MODE": "disabled", "LANG": "C.UTF-8",
               "TMPDIR": str(work / "tmp"), **_thread_variables(LIMITS["cpus"])}

    def limits():
        memory = LIMITS["memory_mb"] * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_DATA, (memory, memory))
        resource.setrlimit(resource.RLIMIT_FSIZE, (LIMITS["artifact_bytes"], LIMITS["artifact_bytes"]))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (LIMITS["open_files"], LIMITS["open_files"]))

    logs = {"stdout": bytearray(), "stderr": bytearray()}
    started = time.monotonic()
    reason, returncode = "exit", None
    process = subprocess.Popen([str(python), "-u", str(workspace / "api/runtime.py"), mode, str(project),
                                "controller.py"], cwd=workspace, env=environ, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                               preexec_fn=limits)
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ, "mcp")
    selector.register(process.stderr, selectors.EVENT_READ, "log")
    pending = bytearray()
    try:
        while selector.get_map():
            now = time.monotonic()
            if ctx.finalizing and now - ctx.ended_at > finalization_seconds:
                reason = "finalization_timeout"
                break
            if wall_seconds is not None and now - started > wall_seconds:
                reason = "timeout"
                break
            for key, _ in selector.select(timeout=1):
                block = os.read(key.fileobj.fileno(), 65536)
                if not block:
                    selector.unregister(key.fileobj)
                    continue
                if key.data == "log":
                    logs["stderr"].extend(block)
                    continue
                pending.extend(block)
                while b"\n" in pending:
                    line, _, tail = pending.partition(b"\n")
                    pending = bytearray(tail)
                    request = json.loads(line)
                    if request.get("method") == "logs/write":
                        logs["stdout"].extend(request["params"]["text"].encode())
                        continue
                    response = ctx.handle(request)
                    if response is not None:
                        try:
                            process.stdin.write(json.dumps(response, allow_nan=False).encode() + b"\n")
                            process.stdin.flush()
                        except BrokenPipeError:
                            pass
                    if ctx.finalizing:
                        reason = "episode_ended"
        if reason not in ("timeout", "finalization_timeout"):
            returncode = process.wait(timeout=5)
    finally:
        selector.close()
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=10)
        for pipe in (process.stdin, process.stdout, process.stderr):
            pipe.close()
    result = {"reason": reason, "returncode": returncode, "wall_seconds": round(time.monotonic() - started, 1),
              **ctx.outcome()}
    if reason == "finalization_timeout":  # Supervisor: the episode had ended; it is evaluated normally
        result.update(reason="episode_ended", finalization_timeout=True)
    if log_dir is not None:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        tag = f"layout{ctx.session.layout_id}" if ctx.session.layout_id is not None else ctx.session.episode_id
        (log_dir / f"{tag}_stdout.log").write_bytes(bytes(logs["stdout"]))
        (log_dir / f"{tag}_stderr.log").write_bytes(bytes(logs["stderr"]))
    if not keep_workspace:
        shutil.rmtree(work, ignore_errors=True)
    else:
        result["workdir"] = str(work)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run a RAX bundle on formal layouts in the newstruct simulator.")
    ap.add_argument("--bundle", required=True, type=Path, help="bundle directory (controller.py at its top)")
    ap.add_argument("--task", required=True)
    ap.add_argument("--layouts", required=True, type=int, nargs="+", help="formal layout ids (0..149)")
    ap.add_argument("--exploration", action="store_true", help="the ids are exploration layouts (collection 0)")
    ap.add_argument("--workspace-path", default="code/controller", help="the bundle's manifest workspace_path")
    ap.add_argument("--out", type=Path, help="append one JSON line per episode")
    ap.add_argument("--log-dir", type=Path, help="controller stdout/stderr (and --trace mcp.jsonl) per layout")
    ap.add_argument("--trace", action="store_true", help="write RAX-style mcp.jsonl traces into --log-dir")
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--realtime", action="store_true", help="keep the official 30 Hz wall-clock pacing")
    args = ap.parse_args(argv)
    for layout_id in args.layouts:
        trace = args.log_dir / f"layout{layout_id}_mcp.jsonl" if (args.trace and args.log_dir) else None
        if trace:
            args.log_dir.mkdir(parents=True, exist_ok=True)
        ctx = ShimContext(args.task, preview=not args.no_preview, realtime=args.realtime, trace=trace)
        try:
            began = time.monotonic()
            start = ctx.start_exploration(layout_id) if args.exploration else ctx.start_formal(layout_id)
            result = run_bundle(args.bundle, ctx, workspace_path=args.workspace_path, log_dir=args.log_dir)
            result.update(task=args.task, collection=start["collection"],
                          total_seconds=round(time.monotonic() - began, 1))
        finally:
            ctx.close()
        line = json.dumps(result)
        print(line, flush=True)
        if args.out:
            with open(args.out, "a") as stream:
                stream.write(line + "\n")


if __name__ == "__main__":
    main()
