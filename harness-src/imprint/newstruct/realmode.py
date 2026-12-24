"""Real mode of the simulator service (Drill v2: analysis/ideas4/IMPL_v2.md; usage: PRACTICE.md, "Real mode").

After the v1 pilot, learning uses no privileged information: the target is a real robot. ``--real-mode`` turns the
service into a stand-in for one: the program's ``world`` is its own perception (``ground.locate`` on rendered cameras,
the stack ``deploy`` uses: bridge.ctx_shim + bridge.rax_robot + deploy.DeployRobot), nothing the agent can read carries
a true pose or the task's judgement, the simulator never ends an episode as far as the program can tell, and scene
resets, restores, observations and labels are charged as a simulated operator would cost.

- **Episodes** run one at a time in one child process (``_worker``; the guard confines program code there). An
  episode: the operator puts the scene in place, the program runs phases [start, stop) on cameras and proprioception,
  the harness reads what it needs from simulator truth (rest test, label, the scene for the next restore) and keeps
  it on its side.
- **No end by the simulator** (``_real_session``): the official environment ends an episode at the task's success, at
  an illegal tower (hanoi) and at its step cap (1500; a longer-episode task's own, newstruct.caps). Here only the step
  limit of the episode ends it; the first
  success / illegal event is noted on the harness side as what the official episode would have ended with (the
  label), physics goes on (the hanoi environment's freeze after an illegal state is lifted), and replies carry no
  ``official_success`` / ``task_complete``.
- **Operator** (``RealMode._operator``): a reset or restore puts the objects of a layout or of a stored rest state in
  place with noise (position sigma 1 cm cut at 2.5 cm, yaw sigma 5 deg cut at 12 deg, clipped to the task's layout
  range; hanoi disks keep their place on the base), arms at the park pose (the pose of an episode start), 0.5 s of
  settling. Charged 500 steps + 300 per object moved (objects whose pose differs from where the last episode left
  them; all of them the first time).
- **Layouts** are named by id (``L<seed>-<k>``: the k-th layout of ``batch --seed <seed>``); poses are never sent or
  returned. **States** are ids of rest states (the hidden scene stays in the service).
- **Charges** (control steps): motion (the steps the episode ran) + operator + 15 per ``observe`` call of the program
  (at most ``cap_lines.obs_cap`` per episode) + ``label_cost`` (150) for a labelled whole run-through. A request is admitted
  only if its upper bound fits in what is left of the step budget.
- **Label**: on request (``run --label``, ``batch --label``, and ``tune``'s own labels), the task's judgement of a
  whole run-through from a reset: what the official episode would have ended with. The only route to it.
- **Truth for our own analysis** (placed poses, end poses, the unrequested labels) goes to
  ``<ledger>.truth.jsonl`` next to the operator ledger, outside the workspace.
- **Rollout units** (units.py; service ``--unit-budget U``): a budget counted in rollouts instead of steps. A whole run
  counts 1 unit, a rollout of phases [start, stop) of a program of N phases (stage, trial, a tune sample) counts
  (stop - start) / N; resets, operator, observation and label charges are recorded, not budgeted. Every episode's
  units, the program's N and the cumulative units go into its truth-ledger row (``units``, ``n_phases``, ``units_used``);
  the budget's bound of a request is ``RealMode.bounds``.

``commands``: what the session may use: ``w0`` whole episodes only (run, batch, deploy), ``d0r`` + stage / trial /
ledger, ``d1r`` + tune, ``d3`` (Drill v3, d3.py: judged segment practice, a unit budget): whole episodes + stage / trial
judged on the operator's view of the end state + practice / digest; no tune, no ledger.
"""
from __future__ import annotations

import json
import math
import multiprocessing as mp
import os
import queue
import threading
import time
import types
from fractions import Fraction
from pathlib import Path

import numpy as np

from .cap_lines import obs_cap
from .caps import step_cap
from .practice import Ledger, Practice, View
from .runtime import segments
from .units import from_ledger, n_phases, num, parse_units, rollout_units

RESET_STEPS, OBJECT_STEPS, OBSERVE_STEPS, LABEL_STEPS = 500, 300, 15, 150  # the observe cap: cap_lines.obs_cap
POS_SIGMA, POS_CUT, YAW_SIGMA, YAW_CUT, SETTLE_STEPS = 0.01, 0.025, 5.0, 12.0, 25
MOVED_POS, MOVED_DEG = 0.005, 3.0  # an object further than this from where it was has been moved by the operator
RESPAWN = 60  # episodes after which the worker process is replaced (rendering leaves memory behind)
STRIP = ("official_success", "task_complete")
COMMANDS = {"w0": ("ping", "info", "run", "batch", "deploy"),
            "d0r": ("ping", "info", "run", "batch", "deploy", "stage", "trial", "ledger"),
            "d1r": ("ping", "info", "run", "batch", "deploy", "stage", "trial", "ledger", "tune"),
            "d3": ("ping", "info", "run", "batch", "deploy", "stage", "trial", "practice", "digest")}
N_OBJECTS = {"bimanual_block_stack6": 6, "bimanual_hanoi": 3, "bimanual_assembly": 2, "bimanual_microwave_cook": 2}
UNLIMITED_STEPS = 10 ** 9  # the step allowance of a tune call in a unit-budget session that gives none


def _clean(v):
    """Plain JSON data without the keys that would carry the task's judgement."""
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items() if k not in STRIP}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if hasattr(v, "tolist"):
        return v.tolist()
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


# ---------------------------------------------------------------------------- the worker process
def _real_session():
    from .bridge.ctx_shim import ShimSession

    class RealSession(ShimSession):
        """RAX's episode, except that only the step limit ends it (module docstring)."""
        first_done = None

        def _after_step(self):
            self.sim.steps += 1
            self.step_id += 1
            info, raw = self.tap.last_info, self.tap.unwrapped
            if self.first_done is None:
                if info.get("succeed"):
                    self.first_done = {"step": self.step_id, "success": True}
                elif info.get("illegal_state"):
                    self.first_done = {"step": self.step_id, "success": False, "illegal": info.get("illegal_reason")}
            if getattr(raw, "_pending_illegal_reset", False):  # hanoi: the official env freezes; physics goes on here
                raw._pending_illegal_reset = False
            self.terminated = self.step_id >= self.step_limit
            self.success = False
            if getattr(self, "observer", None) is not None:
                self.observer.capture()
            return self.terminated

    return RealSession


def _objects(sim) -> dict:
    """name -> (qpos address, qvel address) of the task's free objects."""
    raw = sim.raw
    if sim.env_name == "bimanual_hanoi":
        return {n: (int(raw._disk_qpos_adr[n]), int(raw._disk_qvel_adr[n])) for n in raw._disk_names}
    if sim.env_name == "bimanual_block_stack6":
        return {n: (raw._block_qpos[n], raw._block_qvel[n]) for n in raw._block_names}
    if sim.env_name == "bimanual_microwave_cook":
        joint = raw._model.joint("hot_dog_free")
        return {"hot_dog": (int(joint.qposadr[0]), int(joint.dofadr[0]))}
    return {"peg": (int(raw._peg_qpos_adr), int(raw._peg_qvel_adr)),
            "tray": (int(raw._socket_qpos_adr), int(raw._socket_qvel_adr))}


def _scene(sim) -> dict:
    """True poses [x y z qw qx qy qz] of the task objects (and the hanoi base): harness side only."""
    d = sim.raw._data
    out = {n: np.asarray(d.qpos[q:q + 7], float).tolist() for n, (q, _) in _objects(sim).items()}
    if sim.env_name == "bimanual_hanoi":
        b = d.body("hanoi_base")
        out["hanoi_base"] = np.r_[b.xpos, b.xquat].astype(float).tolist()
    if sim.env_name == "bimanual_microwave_cook":
        out["door_angle"] = [float(d.joint("microjoint").qpos[0])]
    return out


def _compose(frame, rel):
    from scipy.spatial.transform import Rotation as R
    f, r = np.asarray(frame, float), np.asarray(rel, float)
    rf = R.from_quat(f[3:7], scalar_first=True)
    q = (rf * R.from_quat(r[3:7], scalar_first=True)).as_quat(scalar_first=True)
    return np.r_[f[:3] + rf.apply(r[:3]), q]


def _relative(frame, pose):
    from scipy.spatial.transform import Rotation as R
    f, p = np.asarray(frame, float), np.asarray(pose, float)
    rf = R.from_quat(f[3:7], scalar_first=True).inv()
    q = (rf * R.from_quat(p[3:7], scalar_first=True)).as_quat(scalar_first=True)
    return np.r_[rf.apply(p[:3] - f[:3]), q].tolist()


def _place(sim, session, objects: dict):
    """The operator's hand: the task objects at the given poses (hanoi: relative to the base as it now stands;
    assembly: in the world), then ``SETTLE_STEPS`` of holding still that do not count as episode steps."""
    import mujoco
    from .sim import hold_row
    raw, d = sim.raw, sim.raw._data
    base = _scene(sim).get("hanoi_base")
    for name, (q, v) in _objects(sim).items():
        if name in objects:
            pose = _compose(base, objects[name]) if base is not None else np.asarray(objects[name], float)
            d.qpos[q:q + 7] = pose
            d.qvel[v:v + 6] = 0.0
    if sim.env_name == "bimanual_microwave_cook" and "door_angle" in objects:
        d.joint("microjoint").qpos[0] = float(objects["door_angle"][0])
        d.joint("microjoint").qvel[0] = 0.0
    mujoco.mj_forward(raw._model, d)
    row = hold_row(sim.state())
    for _ in range(SETTLE_STEPS):
        session.env.step(row)


def _episode(ctx, rest, job) -> dict:
    """One episode (module docstring). ``job``: program, layout (already with the operator's noise), objects (a
    restored rest state) | None, steps0, start, stop, early, advisory, store_at, over, images, log."""
    from .bridge.rax_robot import RaxRobot
    from .deploy import DeployRobot
    from .practice import RestTest, _Sink, _Table, phase_rows
    from .runtime import Params, Program, run
    out = {"rows": [], "steps": 0, "observes": 0, "error": None, "truth": {}}
    ctx.start(layout=job["layout"])
    sim, session = ctx.sim, ctx.session
    if ctx.task in ("bimanual_assembly_random", "bimanual_microwave_cook", "bimanual_block_stack6"):
        rest = RestTest(sim)  # this task constructs a fresh native model per reset
    if job.get("objects"):
        _place(sim, session, job["objects"])
    if job.get("restore_boundary_joints"):
        from .joint_return import move
        out["restoration"] = move(sim,job["robot_joints"])
        out["restoration"]["rest"] = bool(rest(sim)["ok"])
    steps0 = int(job.get("steps0") or 0)
    session.step_id = sim.steps = ctx.backend.sim.step_id = steps0  # the episode clock goes on from the rest state
    if ctx.task == "bimanual_block_stack6":
        sim.raw.env_step = steps0
    session.first_done = None
    session.obs = session._agent_observation()
    out["truth"]["placed"] = _scene(sim)

    observer = None
    if job.get("observer"):
        from .observer import Recorder
        observer = Recorder(session, job["observer"]["folder"], job["observer"]["metadata"])
        session.observer = observer

    limit = obs_cap(getattr(sim, "step_cap", 1500))

    class Rax(RaxRobot):
        def observe(self):
            if self.calls["observe"] > limit:
                raise RuntimeError(f"observation limit: at most {limit} observe calls per episode")
            return RaxRobot.observe(self)

    rax = Rax(ctx, out_dir=None, echo=False)
    if job.get("images"):
        _save_images(rax, Path(job["images"]))
    err, robot, sink, res = None, None, None, None
    confirmation = None
    try:
        if out.get("restoration") and not (out["restoration"]["converged"] and out["restoration"]["rest"]):
            raise RuntimeError("physical boundary return failed convergence/rest check")
        prog = Program(job["program"])
        robot = DeployRobot(rax, prog)
        d3 = job.get("d3")
        if d3 and d3.get("segment"):
            from .d3 import segment_policy
            segment_policy(prog)
        if d3:
            from .d3 import JudgeSink
            sink = JudgeSink(_Table(prog.params), prog, sim, rest, rax, d3)
        else:
            sink = _Sink(_Table(prog.params))
        if job.get("confirmation"):
            from .autodrill import TargetConfirmation, operator_judgement
            cfg = job["confirmation"]
            def evaluate_target(entered, error):
                value = operator_judgement(ctx.task, sim, rest, cfg["target"], entered=entered,
                    error=error, task_success=bool(session.tap.last_info.get("succeed")))
                value["step"] = int(sim.steps)
                return value
            confirmation = TargetConfirmation(prog.phases, cfg, evaluate_target, observer)
            class ConfirmationSink(_Sink):
                def append(self, event):
                    super().append(event)
                    confirmation.phase_event(event)
            sink = ConfirmationSink(_Table(prog.params))
        if job.get("cache_boundaries"):
            from .joint_return import configuration
            from . import judge
            original_append=sink.append
            boundaries=out["truth"].setdefault("boundaries",[])
            def append_with_cache(event):
                original_append(event)
                if event.get("event")!="phase" or event.get("dispatched") is False:return
                idx=prog.phase_index[event["phase"]]+1
                if idx>=len(prog.phases) or not prog.phases[idx].get("rest") or not rest(sim)["ok"]:return
                scene=_scene(sim);base=scene.pop("hanoi_base",None)
                try:progress=judge.progress(ctx.task,judge.truth(sim,rest))
                except (ValueError,KeyError):progress=None
                boundaries.append(dict(phase=idx,steps=int(sim.steps),robot_joints=configuration(sim),
                    progress=progress,objects={k:(_relative(base,p) if base is not None else p) for k,p in scene.items()}))
            sink.append=append_with_cache
        sink.observer = confirmation or observer
        P = Params(sink.table, job.get("over"))
        n, start, stop = len(prog.phases), int(job.get("start") or 0), job.get("stop")
        if job.get("early"):
            cur, end = start, n if stop is None else int(stop)
            while cur < end and not robot.ended:
                res = run(prog, robot, P, start=cur, stop=stop, sink=sink, early_stop=True)
                first = res["first_failure"]
                if first is None or first not in (job.get("advisory") or ()):
                    break
                cur = prog.phase_index[first] + 1
        else:
            res = run(prog, robot, P, start=start, stop=stop, sink=sink,
                      advisory_checks=bool(job.get("operator_segment") or (d3 and d3.get("segment") and d3["task"] == "bimanual_block_stack6")))
    except Exception as e:  # a block raised (the guard's refusals too): the steps it ran were still simulated
        err = e
    events = {}
    for e in (sink or []):
        if isinstance(e, dict) and e.get("event") == "phase":
            events[e["phase"]] = e
    out["rows"] = [[name, bool(ok), int(steps), int(tries), events[name].get("evidence")]
                   for name, ok, steps, tries in (phase_rows(sink) if sink is not None else [])]
    out["reads"] = {k: sorted(v) for k, v in (sink.reads.items() if sink is not None else [])}
    out["reads_open"] = sorted(sink.table.read) if sink is not None and sink.table.read else []
    out["steps"] = int(sim.steps - steps0)
    out["observes"] = max(0, rax.calls["observe"] - 1)  # the first one is the harness's own
    out["ended"] = bool(rax.ended)
    out["success"] = bool(res["success"]) if res else False
    out["first_failure"] = res["first_failure"] if res else None
    if err is not None:
        out["error"] = f"{type(err).__name__}: {err}"
    if job.get("log") and sink is not None:
        out["log"] = list(sink)
    at = job.get("store_at")
    if at is not None and err is None and not rax.ended:
        test = rest(sim)
        out["rest"] = test
        if test["ok"]:
            scene = _scene(sim)
            base = scene.pop("hanoi_base", None)
            from .joint_return import configuration
            out["truth"]["robot_joints"] = configuration(sim)
            out["truth"]["objects"] = {k: (_relative(base, p) if base is not None else p) for k, p in scene.items()}
    if job.get("d3"):
        from .d3 import JudgeSink, bare_judge
        out["judge"] = sink.finish() if isinstance(sink, JudgeSink) else bare_judge(job["d3"], sim, rest)
    if job.get("operator_goal"):
        from .autodrill import operator_judgement
        executed = {row[0] for row in out["rows"]}
        entered = bool(robot is not None and any(ph["name"] in executed for ph in prog.phases[int(job.get("start") or 0):job.get("stop")]))
        out["operator_judgement"] = operator_judgement(ctx.task, sim, rest, job["operator_goal"],
            entered=entered, error=out["error"], task_success=bool(session.tap.last_info.get("succeed")))
    if confirmation is not None:
        out["target_confirmation"] = confirmation.finish(out["error"])
    out["truth"]["end"] = _scene(sim)
    out["truth"]["first_done"] = session.first_done
    if observer is not None:
        try:
            observer.finish({"error": out["error"], "steps":out["steps"],
                             "first_failure":out["first_failure"], "program_check_success":out["success"]}, list(sink or []))
        finally:
            session.observer = None
    return _clean_keep_truth(out)


def _clean_keep_truth(out):
    truth = out.pop("truth")
    clean = _clean(out)
    clean["truth"] = json.loads(json.dumps(truth, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
    return clean


def _save_images(rax, folder: Path):
    """The first observation of the episode as files the agent may read: RGB and depth (16-bit, millimetres) per
    camera, and the calibration."""
    from PIL import Image
    folder.mkdir(parents=True, exist_ok=True)
    meta, rgb, depth = rax.frame()
    for cam, img in rgb.items():
        Image.fromarray(img).save(folder / f"{cam}_rgb.png")
    for cam, dm in depth.items():
        mm = np.nan_to_num(dm * 1000.0, nan=0.0).clip(0, 65535).astype(np.uint16)
        Image.fromarray(mm).save(folder / f"{cam}_depth_mm.png")
    cal = {cam: {k: np.asarray(v).tolist() for k, v in c.items()} for cam, c in rax.calibration().items()}
    (folder / "calibration.json").write_text(json.dumps({"cameras": cal, "state": np.asarray(rax.state()).tolist(),
                                                        "depth": "uint16 millimetres, 0 = invalid"}, indent=1))


def _worker(task, workspace, jobs, results, parent_pid):
    from .guard import install
    install(workspace)
    try:
        from .bridge.ctx_shim import ShimContext
        from .practice import RestTest

        class RealContext(ShimContext):
            session_class = _real_session()

        ctx = RealContext(task, preview=False)
        from .bridge import ctx_shim
        told = ctx_shim.T.native_step_limit(task)
        if told != step_cap(task):  # the two copies of the task table (RAX checkout, harness) must agree
            raise RuntimeError(f"the RAX checkout {ctx_shim.RAX} gives {task} a step limit of {told}, the harness "
                               f"{step_cap(task)}: install the task variant there, or name its checkout (NEWSTRUCT_RAX)")
        ctx._new_sim(0)
        rest = RestTest(ctx.sim)
        results.put(("ready", None))
    except BaseException as e:
        results.put(("dead", f"{type(e).__name__}: {e}"))
        return
    while True:
        try:
            job = jobs.get(timeout=5)
        except queue.Empty:
            if os.getppid() != parent_pid:
                return
            continue
        if job is None:
            return
        try:
            results.put(("ok", _episode(ctx, rest, job)))
        except BaseException as e:
            import traceback
            results.put(("err", f"{type(e).__name__}: {e}\n" + "".join(traceback.format_exc(limit=-5))))
        finally:
            recorder = getattr(getattr(ctx, "session", None), "observer", None)
            if recorder is not None and not recorder.closed:
                try:
                    recorder.finish({"error":"worker interrupted before normal finalization"}, [])
                finally:
                    ctx.session.observer = None


# ---------------------------------------------------------------------------- the service side
class RealMode:
    """Real mode of one service (module docstring). The service holds the socket and the step budget."""
    restore_cost = 0  # the v1 restore cost has no meaning here: the operator's charges replace it

    def __init__(self, svc, commands="d1r", pos_sigma=POS_SIGMA, yaw_sigma=YAW_SIGMA, label_cost=LABEL_STEPS, seed=0,
                 open_end="share"):
        if commands not in COMMANDS:
            raise ValueError(f"--commands is one of {sorted(COMMANDS)}")
        self.svc, self.variant, self.allowed = svc, commands, COMMANDS[commands]
        self.autodrill = None
        if os.environ.get("NEWSTRUCT_AUTODRILL") == "1" and commands in ("d0r", "d1r", "d3"):
            from .autodrill import Autodrill
            self.autodrill = Autodrill(self)
            self.allowed = (*self.allowed, "autodrill")
        self.pos_sigma, self.yaw_sigma, self.label_cost = float(pos_sigma), float(yaw_sigma), int(label_cost)
        if svc.task in ("bimanual_assembly_random", "bimanual_microwave_cook", "bimanual_block_stack6"):
            # Original-task comparisons use the native reset distribution, with
            # no extra operator perturbation layered on the official draw.
            self.pos_sigma = self.yaw_sigma = 0.0
        from .sim import TASKS
        self.env_name = TASKS[svc.task][0]
        self.n_objects = N_OBJECTS[self.env_name]
        self.step_cap = step_cap(svc.task)
        self.rng = np.random.default_rng([int(seed), 77])
        self.layouts, self.states, self.n_state = {}, {}, 0
        self.boot = "".join(chr(97 + b % 26) for b in os.urandom(2))
        self.ledger = Ledger()
        self.lock = threading.RLock()
        self.proc = self.jobs = self.results = None
        self.episodes, self.scene, self.n_reset = 0, None, 0
        self.truth = svc.ledger.with_name(svc.ledger.name + ".truth.jsonl")
        self.open_end = open_end  # units of a rollout from a middle state to the end of the program (units.py)
        self.units_total = Fraction(0)  # cumulative units of the rollouts in the truth ledger (a restart continues it)
        if self.truth.exists():
            for line in self.truth.read_text().splitlines():
                try:
                    self.units_total += from_ledger(json.loads(line).get("units"))
                except ValueError:
                    continue
        from .autotune import Tuner
        self.tuner = Tuner(self)
        self.d3 = None
        if commands == "d3":  # Drill v3: judged segment practice (d3.py); needs a task with a progress definition
            from .d3 import D3
            self.d3 = D3(self)

    # ------------------------------------------------------------------ layouts and states (hidden)
    def layout(self, lid: str) -> dict:
        if lid not in self.layouts:
            try:
                seed, k = (int(x) for x in str(lid)[1:].split("-"))
                assert str(lid)[:1] == "L" and seed >= 0 and 0 <= k < 4096
            except Exception:
                raise KeyError(f"layouts are named by id, L<seed>-<k> (the k-th layout of seed <seed>); got {lid!r}")
            from .sim import Sim
            shim = types.SimpleNamespace(env_name=self.env_name, task=self.svc.task)
            rng = np.random.default_rng(seed + 1_000_003)  # the draws of batch --seed <seed>
            for i in range(k + 1):
                lay = Sim.draw_layout(shim, rng)
                self.layouts.setdefault(f"L{seed}-{i}", lay)
        return self.layouts[lid]

    def layout_ids(self, req) -> list:
        """The layouts a request names: ``layouts`` (ids), ``layout`` (an id), or ``draw`` layouts of ``seed``."""
        if req.get("layouts") or req.get("layout"):
            ids = req.get("layouts") or [req["layout"]]
            if type(ids) is not list or not all(type(x) is str for x in ids):
                raise ValueError("in real mode a layout is named by its id (a string such as L5-0), not by poses")
        else:
            n = int(req.get("draw") or req.get("draws") or 1)
            if not 1 <= n <= 256:
                raise ValueError("draw: 1..256 layouts")
            ids = [f"L{int(req.get('seed', 0))}-{k}" for k in range(n)]
        for lid in ids:
            self.layout(lid)
        return ids

    def _noisy(self, lay: dict) -> dict:
        """The layout as the operator sets it up: position and yaw noise, clipped to the task's layout range."""
        from .sim import wide
        if self.svc.task in ("bimanual_assembly_random", "bimanual_microwave_cook", "bimanual_block_stack6"):
            if set(lay) != {"seed"}:
                raise ValueError("official task practice requires a seed-only native reset")
            return dict(lay)
        if not (self.pos_sigma or self.yaw_sigma):
            return dict(lay)
        rng, out = self.rng, dict(lay)
        cut = lambda s, c: float(np.clip(rng.normal(0.0, s), -c, c)) if s else 0.0
        ranges = wide.RANGE if self.env_name == "bimanual_hanoi" else wide.ASSEMBLY_RANGE
        for _ in range(10):
            for k in ranges:
                noise = cut(self.yaw_sigma, YAW_CUT) if k.endswith("yaw_deg") else cut(self.pos_sigma, POS_CUT)
                out[k] = float(np.clip(lay[k] + noise, *ranges[k]))
            if self.env_name == "bimanual_hanoi" or wide.assembly_clearance(out) >= wide.ASSEMBLY_MIN_CLEARANCE:
                return out
        return dict(lay)

    def _put_state(self, lid, index, steps, objects, chain, created_by, robot_joints=None) -> str:
        self.n_state += 1
        sid = f"{self.boot}{self.n_state}"
        self.states[sid] = {"layout_id": lid, "phase_index": int(index), "steps": int(steps), "objects": objects,
                            "chain": chain, "created_by": created_by, "robot_joints": robot_joints}
        return sid

    def state(self, sid) -> dict:
        if sid not in self.states:
            raise KeyError(f"no stored state {sid!r} (states live in the service process; ledger lists them)")
        return self.states[sid]

    def initial(self, lid) -> str:
        """The id of the initial state of a layout (nothing runs for it: the operator's reset is part of each run)."""
        for sid, s in self.states.items():
            if s["layout_id"] == lid and s["phase_index"] == 0:
                return sid
        return self._put_state(lid, 0, 0, None, [], {"cmd": "initial"})

    # ------------------------------------------------------------------ the worker
    def _start(self):
        ws = str(self.svc.ws) + os.sep
        import sys
        sys.path[:] = [e for e in sys.path if not os.path.realpath(e or ".").startswith(ws)]
        ctx = mp.get_context("spawn")
        self.jobs, self.results = ctx.Queue(), ctx.Queue()
        self.proc = ctx.Process(target=_worker, args=(self.svc.task, str(self.svc.ws), self.jobs, self.results,
                                                      os.getpid()), daemon=True)
        self.proc.start()
        status, value = self._get(600)
        if status != "ready":
            raise RuntimeError(f"real-mode worker did not start: {value}")
        self.episodes = 0

    def _get(self, timeout):
        end = time.time() + timeout
        while time.time() < end:
            try:
                return self.results.get(timeout=5)
            except queue.Empty:
                if not self.proc.is_alive():
                    return "dead", f"worker exited (code {self.proc.exitcode})"
        return "dead", "worker timed out"

    def _stop(self):
        if self.proc is not None:
            try:
                self.jobs.put(None)
            except Exception:
                pass
            self.proc.join(timeout=5)
            if self.proc.is_alive():
                self.proc.terminate()
            self.proc = None

    def episode(self, root, state: dict, start, stop, *, early, over=None, store_at=None, label=False, advisory=(),
                images=None, log=False, why="run", d3=None, operator_goal=None, operator_segment=False, confirmation=None, restore_boundary_joints=False) -> dict:
        """One charged episode from ``state`` (the operator restores it first). Returns the worker's result with
        ``charge`` {motion, operator, observe, label}, ``label`` when asked, and ``truth`` (never to be replied)."""
        with self.lock:
            n = n_phases(root)  # before anything runs: the units of this rollout (units.py)
            units = rollout_units(start, stop, n, self.open_end)
            if self.proc is None or not self.proc.is_alive() or self.episodes >= RESPAWN:
                self._stop()
                self._start()
            if restore_boundary_joints and start>0 and not state.get("robot_joints"):
                raise ValueError("boundary has no recorded robot joints")
            lay = self._noisy(self.layout(state["layout_id"]))
            job = {"program": str(root), "layout": lay, "objects": state["objects"], "steps0": state["steps"],
                   "start": start, "stop": stop, "early": early, "over": over, "store_at": store_at,
                   "advisory": list(advisory), "images": images, "log": log, **({"d3": d3} if d3 else {}),
                   **({"operator_goal": operator_goal, "operator_segment": operator_segment} if operator_goal else {}),
                   **({"confirmation": confirmation} if confirmation else {})}
            if restore_boundary_joints and start>0:
                job.update(restore_boundary_joints=True,robot_joints=state["robot_joints"])
            if os.environ.get("NEWSTRUCT_AUTODRILL")=="1" and start==0 and stop is None and not d3:
                job["cache_boundaries"]=True
            if os.environ.get("NEWSTRUCT_OBSERVER") == "1":
                import uuid
                from .observer import snapshot_program
                observer_root = self.svc.ledger.parent / "observer"
                code_hash = snapshot_program(root, observer_root / "programs")
                job["observer"] = {"folder": str(observer_root / "rollouts" / uuid.uuid4().hex[:12]),
                                   "metadata": {"task":self.svc.task, "why":why, "layout":state["layout_id"],
                                                "start_phase":start, "stop_phase":stop, "params":over,
                                                "code_hash":code_hash, "units":num(units)}}
            self.jobs.put(job)
            status, res = self._get(3600)
            self.episodes += 1
            if status != "ok":
                self._stop()
                raise RuntimeError(f"real-mode episode failed: {res}")
            truth = res.pop("truth")
            placed, before = truth["placed"], self.scene
            moved = self.n_objects if before is None else sum(self._moved(before[n], placed[n])
                                                               for n in placed if n != "hanoi_base")
            self.scene = truth["end"]
            self.n_reset += 1
            done = truth.get("first_done")
            official = bool(done and done.get("success"))
            judged = bool((d3 and d3.get("judged")) or operator_goal or confirmation)  # d3: the operator's judgement of the end state, priced as a label
            charge = {"motion": int(res["steps"])+int(res.get("restoration",{}).get("steps",0)), "operator": RESET_STEPS + OBJECT_STEPS * int(moved),
                      "observe": OBSERVE_STEPS * int(res["observes"]),
                      "label": self.label_cost * (int(bool(label or judged)) + int(bool(label and confirmation)))+self.label_cost*len(truth.get("boundaries",[]))}
            res.update(charge=charge, charged=sum(charge.values()), moved=int(moved), units=units, n_phases=n)
            self.units_total += units
            if label:
                res["label"] = official
            with self.truth.open("a") as f:
                f.write(json.dumps({"t": time.time(), "why": why, "layout_id": state["layout_id"],
                                    "nominal": self.layout(state["layout_id"]), "set_up": lay, "placed": placed,
                                    "end": truth["end"], "first_done": done, "official": official,
                                    "labelled": bool(label), "moved": int(moved), "charge": charge,
                                    "program": str(root), "start": start, "stop": stop, "units": num(units),
                                    "n_phases": n, "units_used": num(self.units_total),
                                    "restoration":res.get("restoration"), "cached_boundaries":len(truth.get("boundaries",[])),
                                    **({"operator_judgement":res.get("operator_judgement")} if operator_goal else {}),
                                    **({"target_confirmation":res.get("target_confirmation")} if confirmation else {}),
                                    **({"judge": {k: (res.get("judge") or {}).get(k) for k in
                                                  ("end", "end_progress", "progress_max", "fail_phase")},
                                        "judged": judged} if d3 else {})}) + "\n")
            res["_robot_joints"] = truth.get("robot_joints")
            if truth.get("boundaries"):
                from .autodrill import fingerprint
                version=fingerprint(root)
                for b in truth["boundaries"]:
                    self._put_state(state["layout_id"],b["phase"],b["steps"],b["objects"],[],
                        dict(cmd="whole-rest-cache",program_hash=version,rest=True,progress=b["progress"]),b["robot_joints"])
            res["_objects"] = truth.get("objects")
            return res

    @staticmethod
    def _moved(a, b) -> bool:
        a, b = np.asarray(a, float), np.asarray(b, float)
        if a.shape == b.shape == (1,):  # microwave hinge angle, not a free-body quaternion
            return bool(abs(float(a[0] - b[0])) > math.radians(MOVED_DEG))
        ang = 2 * math.degrees(math.acos(min(1.0, abs(float(np.dot(a[3:7], b[3:7]))))))
        return bool(np.linalg.norm(a[:3] - b[:3]) > MOVED_POS or ang > MOVED_DEG)

    def bound_episode(self, steps0=0, label=False) -> int:
        """Upper bound of what one episode from a state at ``steps0`` can be charged."""
        return (self.step_cap - int(steps0) + RESET_STEPS + OBJECT_STEPS * self.n_objects + OBSERVE_STEPS * obs_cap(self.step_cap)
                + (self.label_cost if label else 0))

    # ------------------------------------------------------------------ requests: bound, then run
    def bounds(self, req) -> tuple:
        """(upper bound in control steps, upper bound in rollout units) of a request; both validate it as ``bound``."""
        steps = self.bound(req)
        return steps, self._unit_bound(req)

    def _unit_bound(self, req) -> Fraction:
        """The upper bound of a request in rollout units (units.py): a whole run 1, a rollout of phases [start, stop) of
        a program of N phases (stop - start) / N; tune: its allowance (fixed by ``bound``)."""
        cmd = req.get("cmd")
        if cmd in ("ping", "info", "ledger", "digest"):
            return Fraction(0)
        if cmd in ("practice", "autodrill"):
            return Fraction(req["_limit_units"])
        if cmd in ("run", "batch", "deploy"):
            progs = req.get("programs") or [req["program"]]
            variants = req.get("variants") or [req.get("params") or {}]
            return Fraction(len(progs) * len(variants) * len(self.layout_ids(req)))
        if cmd == "tune":
            return Fraction(req["_limit_units"])
        view = View(self.svc.path(req["program"]), self.svc._rel(req["program"]))
        n = len(view.phases)
        if cmd == "stage":
            index = view.boundary(req.get("upto"))
            return rollout_units(0, index, n) if index else Fraction(0)
        state = self.state(req.get("state"))  # trial
        stop, _ = Practice._through(None, view, state["phase_index"], req.get("through"))
        runs = len(Practice._variants(None, view, req)) * max(1, int(req.get("repeat", 1)))
        return runs * rollout_units(state["phase_index"], stop, n, self.open_end)

    def bound(self, req) -> int:
        cmd = req.get("cmd")
        if cmd not in self.allowed:
            known = sorted({c for v in COMMANDS.values() for c in v})
            if cmd in known or cmd in ("solve", "sens", "library"):
                hint = ("; `digest` gives the judged counts and the stored states (the ledger's counts come from your own "
                        "checks)" if self.d3 is not None and cmd == "ledger" else "")
                raise PermissionError(f"{cmd} is not available in this session (commands: {', '.join(self.allowed)}){hint}")
            raise ValueError(f"unknown cmd {cmd!r}")
        if cmd == "autodrill":
            return self.autodrill.bound(req)
        if cmd in ("ping", "info"):
            return 0
        if cmd == "ledger":
            View(self.svc.path(req["program"]), self.svc._rel(req["program"]))
            return 0
        if self.d3 is not None and cmd in ("stage", "trial", "practice", "digest"):
            return self.d3.bound(req)
        if req.get("library"):
            raise ValueError("a residual library is not available in real mode")
        label = bool(req.get("label"))
        if cmd in ("run", "batch", "deploy"):
            progs = req.get("programs") or [req["program"]]
            variants = req.get("variants") or [req.get("params") or {}]
            for p in progs:
                table = self.svc._check_program(p)
                unknown = sorted({n for v in variants for n in v} - set(table))
                if unknown:
                    raise KeyError(f"params not in {p}/params.json: {unknown}")
            n = len(progs) * len(variants) * len(self.layout_ids(req))
            if n > 400:
                raise ValueError(f"{cmd}: at most 400 episodes per request (got {n})")
            return n * self.bound_episode(0, label)
        self.svc._check_program(req["program"])
        view = View(self.svc.path(req["program"]), self.svc._rel(req["program"]))
        if cmd == "stage":
            view.boundary(req.get("upto"))
            self.layout_ids(req)
            return self.bound_episode(0)
        if cmd == "trial":
            state = self.state(req.get("state"))
            if state["phase_index"] >= len(view.phases):
                raise ValueError(f"state {req.get('state')!r} starts after the last phase of {view.rel}")
            Practice._through(None, view, state["phase_index"], req.get("through"))
            runs = len(Practice._variants(None, view, req)) * max(1, int(req.get("repeat", 1)))
            if runs > 200:
                raise ValueError(f"trial: at most 200 runs per request (got {runs})")
            return runs * self.bound_episode(state["steps"])
        # tune
        if self.svc.units is not None and req.get("allowance_units") is None:
            raise ValueError("tune: allowance_units = the allowance of this call in rollout units (a positive "
                             "number); never more than is left of the budget")
        if self.svc.units is None and req.get("allowance_units") is not None:
            raise ValueError("tune: allowance_units is for a session with a unit budget; give steps")
        o = self.tuner.options(view, req)
        if o["mode"] == "whole":
            raise ValueError("tune: mode 'whole' is not available in real mode")
        self.svc.path(req.get("out") or "output/tune.json", must_exist=False)
        self.layout_ids({"layouts": req.get("layouts"), "draw": req.get("draw") or 16, "seed": req.get("seed", 0)})
        if self.svc.units is not None:  # unit budget: the allowance is in units; steps may be given as a second limit
            allowance = min(parse_units(req["allowance_units"]), max(self.svc.units.left(), Fraction(0)))
            req["_limit_units"] = str(allowance)
            need = int(req["steps"]) if req.get("steps") is not None else UNLIMITED_STEPS
        else:
            need = int(req["steps"])
        if self.svc.steps is not None:
            left = self.svc.steps.state()["remaining_steps"]
            if left is not None:
                need = max(0, min(need, left))
        req["_limit"] = need
        return need

    def command(self, req) -> dict:
        cmd = req.get("cmd")
        if cmd == "ping":
            return {"ok": True, "task": self.svc.task, "practice": True, "real_mode": True,
                    "commands": list(self.allowed), "rollouts": 0}
        if cmd == "info":
            return self._info()
        if cmd == "ledger":
            return self._ledger(req)
        if cmd == "digest":
            with self.lock:
                return self.d3.digest_command(req)
        with self.lock:
            use = {"steps": 0, "restores": 0, "resets": 0, "label_steps": 0, "operator_steps": 0, "observe_steps": 0,
                   "units": Fraction(0)}
            try:
                reply = {"run": self._run, "batch": self._batch, "deploy": self._batch,
                         "stage": self.d3.stage if self.d3 else self._stage,
                         "trial": self.d3.trial if self.d3 else self._trial,
                         "practice": self.d3.practice if self.d3 else None, "tune": self._tune,
                         "autodrill": self.autodrill.run if self.autodrill else None}[cmd](req, use)
            except BaseException as e:
                e.ns_use = use  # what ran before the failure is still charged
                raise
            reply["_use"] = use
            return reply

    def _charge(self, use, res):
        c = res["charge"]
        use["steps"] += c["motion"]
        use["operator_steps"] += c["operator"]
        use["observe_steps"] += c["observe"]
        use["label_steps"] += c["label"]
        use["resets"] += 1
        use["units"] = use.get("units", Fraction(0)) + res["units"]

    def _info(self) -> dict:
        info = self._info_steps()
        if self.svc.units is not None:
            info["budget_rule"] = ("whole-episode rollout units: a whole run (run, an episode of batch or deploy, a "
                                   "labelled run-through) is 1 unit; a rollout of a part of the program (stage, trial, a "
                                   "tune sample) is (stop - start) / N units, start and stop the phase indices it runs, N "
                                   "the number of phases of your spec.json; resets, operator time, observations and "
                                   "labels are not budgeted, they are recorded (charge) in control steps")
            info["unit_budget"] = self.svc.units.state()
        if self.d3 is not None:
            info["judgement"] = ("a rollout of a segment (stage, trial, practice) runs to the end of the segment and is "
                                 "judged by the operator from the end state: ok = progress (how many of the task's moves "
                                 "are done) >= target and the scene at rest; your checks are returned as evidence. "
                                 "after_move: k on each rest boundary of spec.json says how many moves are done there")
            info["moves"] = self.d3.moves
            if self.svc.task == "bimanual_block_stack6":
                info["judgement"] = ("Segment rollouts run to their end with own checks as evidence. "
                                     "Declare after_layers: k at each rest boundary. The operator counts consecutive "
                                     "correctly ordered bottom layers in the target area; ok requires reaching the "
                                     "target, all objects static, hands clear, and a completed error-free segment. "
                                     "Whole/native/formal runs retain normal gates.")
                info["layers"] = info.pop("moves")
                info["budget_rule"] = info["budget_rule"].replace("tune sample", "practice trial")
                info["layouts"] = ("Named by id L<seed>-<k>; registered narrow seeded layouts, "
                                   "no extra placement noise on reset or restore.")
                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"
        return info

    def _info_steps(self) -> dict:
        return {"task": self.svc.task, "real_mode": True, "commands": list(self.allowed), "step_cap": self.step_cap,
                "world": "your own ground.locate(robot) on the cameras; the service gives no object poses",
                "layouts": "named by id L<seed>-<k> (the k-th layout of seed <seed>); --seed s --draw n = L<s>-0 .. "
                           "L<s>-<n-1>; the operator sets a layout up with about 1 cm / 5 deg of error each time",
                "state": "46-d proprio: R pos 3, R quat wxyz 4, L pos 3, L quat 4, R hand 16, L hand 16",
                "row": "44-d: R xyz 3, R rotvec 3, R hand 16, L xyz 3, L rotvec 3, L hand 16 (one 0.02 s step)",
                "charges": {"motion": "1 per control step", "operator": f"{RESET_STEPS} + {OBJECT_STEPS} per object "
                            "moved, at every scene reset or restore", "observe": f"{OBSERVE_STEPS} per observe call "
                            f"(at most {obs_cap(self.step_cap)} per episode)", "label": f"{self.label_cost} per labelled whole run"},
                "episode_end": f"after {self.step_cap} steps, or when your program returns; nothing else ends an "
                               "episode",
                "rollouts": 0}

    # ------------------------------------------------------------------ whole episodes
    def _whole(self, root, rel, view, lid, over, label, images, log, use, why) -> dict:
        res = self.episode(root, self.states[self.initial(lid)], 0, None, early=False, over=over, label=label,
                           images=images, log=log, why=why, d3=self.d3.whole_spec(root, rel) if self.d3 else None)
        self._charge(use, res)
        self._record(view, res, 0, None, over)
        phases = [{"name": n, "ok": ok, "evidence": ev, "steps": st, **({"tries": tr} if tr > 1 else {})}
                  for n, ok, st, tr, ev in res["rows"]]
        row = {"layout": lid, "phases": phases, "first_failure": res["first_failure"], "success": res["success"],
               "steps": res["steps"], "observations": res["observes"], "charge": res["charge"],
               "charged_steps": res["charged"], "time_limit": res["ended"]}
        if self.svc.units is not None:
            row["units"] = num(res["units"])
        if label:
            row["label"] = res["label"]
        if self.d3 is not None:  # progress of the whole run (the funnel); the states it passed go to the pool
            row.update(self.d3.whole(root, rel, view, lid, over, res, label, use))
        if res.get("error"):
            row["error"] = res["error"]
        if images:
            row["images"] = Path(images).relative_to(self.svc.ws).as_posix()
        if log:
            row["log"] = res.get("log")
        return row

    def _record(self, view, res, start, stop, over):
        """The practice ledger: one outcome per phase that ran (the phase a time limit or an error cut: a fail)."""
        rows = res["rows"]
        for n, ok, st, _, _ in rows:
            self.ledger.record(view, n, ok, st, set(res["reads"].get(n, ())), over)
        expected = view.phases[start:stop]
        if len(rows) < len(expected) and (res["ended"] or res.get("error")) and not (rows and not rows[-1][1]):
            left = res["steps"] - sum(r[2] for r in rows)
            self.ledger.record(view, expected[len(rows)]["name"], False, left, set(res.get("reads_open") or ()), over)

    def _image_dir(self, req, lid, k):
        if not (req.get("images") or req.get("cmd") == "deploy"):
            return None
        return str(self.svc.path(f"output/obs/{lid}_{self.n_reset + 1:05d}", must_exist=False))

    def _run(self, req, use) -> dict:
        root, rel = self.svc.path(req["program"]), self.svc._rel(req["program"])
        view = View(root, rel)
        lid = self.layout_ids(req)[0]
        row = self._whole(root, rel, view, lid, req.get("params") or None, bool(req.get("label")),
                          self._image_dir(req, lid, 0), req.get("log", True), use, "run")
        return {"program": rel, **row, "rollouts": 1}

    def _batch(self, req, use) -> dict:
        progs = req.get("programs") or [req["program"]]
        variants = req.get("variants") or [req.get("params") or {}]
        ids = self.layout_ids(req)
        res, groups = [], []
        for p in progs:
            root, rel = self.svc.path(p), self.svc._rel(p)
            view = View(root, rel)
            for v in variants:
                g = {"program": rel, "params": v, "n": 0, "success": 0, "first_failure": {}, "errors": 0,
                     "charged_steps": 0, **({"labels": 0} if req.get("label") else {}),
                     **({"progress": {}} if self.d3 else {})}
                for k, lid in enumerate(ids):
                    row = self._whole(root, rel, view, lid, v or None, bool(req.get("label")),
                                      self._image_dir(req, lid, k), bool(req.get("log")), use, req["cmd"])
                    res.append({"program": rel, "params": v, "layout_index": k, **row})
                    g["n"] += 1
                    g["success"] += bool(row["success"])
                    g["charged_steps"] += row["charged_steps"]
                    g["errors"] += "error" in row
                    if req.get("label"):
                        g["labels"] += bool(row["label"])
                    if self.d3:
                        key = str(row["progress"])
                        g["progress"][key] = g["progress"].get(key, 0) + 1
                    if row["first_failure"]:
                        g["first_failure"][row["first_failure"]] = g["first_failure"].get(row["first_failure"], 0) + 1
                groups.append(g)
        reply = {"groups": groups, "rollouts": len(res),
                 "note": "success = your program's own final check; labels = the operator's judgement (only with --label)"}
        if req.get("out"):
            out = self.svc.path(req["out"], must_exist=False)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(res, default=str))
            reply["out"] = req["out"]
        else:
            keys = ("layout", "first_failure", "success", "label", "steps", "charged_steps", "error", "images")
            keys += ("progress", "progress_end") if self.d3 else ()
            reply["episodes"] = [{k: r.get(k) for k in keys if k in r} for r in res]
        return reply

    # ------------------------------------------------------------------ segments
    def _segment(self, root, view, sid, start, stop, over, use, *, store, advisory=(), log=False, why="trial") -> dict:
        """Phases [start, stop) from state ``sid`` with early stop; the end state is stored at a rest boundary."""
        state = self.state(sid)
        at = stop if store and stop is not None and stop < len(view.phases) and view.phases[stop].get("rest") is True \
            else None
        res = self.episode(root, state, start, stop, early=True, over=over, store_at=at, advisory=advisory, log=log,
                           why=why)
        self._charge(use, res)
        use["restores"] += 1
        use["resets"] -= 1
        self._record(view, res, start, stop, over)
        rows = res["rows"]
        expected = view.phases[start:stop]
        failed = next((n for n, ok, *_ in rows if not ok and n not in advisory), None)
        ok = failed is None and len(rows) == len(expected) and not res.get("error")
        first = failed if failed is not None else (None if ok else expected[min(len(rows), len(expected) - 1)]["name"])
        row = {"ok": ok, "first_failure": first,
               "phases": [{"name": n, "ok": k, "evidence": ev, "steps": st, **({"tries": tr} if tr > 1 else {})}
                          for n, k, st, tr, ev in rows],
               "steps": res["steps"], "observations": res["observes"], "charge": res["charge"],
               "charged_steps": res["charged"]}
        if self.svc.units is not None:
            row["units"] = num(res["units"])
        if res["ended"]:
            row["time_limit"] = True
        if res.get("error"):
            row["error"] = res["error"]
        if stop is None and ok:
            row["success"] = res["success"]
        if log:
            row["log"] = res.get("log")
        row["_reads"] = res["reads"]
        if at is not None and ok:
            rest = res.get("rest") or {"ok": False, "reason": "the episode had ended"}
            if rest["ok"]:
                chain = list(state["chain"]) + [(n, view.code[view.index[n]],
                                                 {p: view.value(p, over) for p in res["reads"].get(n, ())})
                                                for n, *_ in rows]
                row.update(state=self._put_state(state["layout_id"], at, state["steps"] + res["steps"],
                                                 res["_objects"], chain, {"cmd": why, "from": sid,
                                                                          "params": over or None}), stored=True)
            else:
                # the reason names what was moving or touched: the operator would see that too
                row.update(stored=False, reason="not at rest: " + str(rest["reason"]))
        return row

    def _stage(self, req, use) -> dict:
        root, rel = self.svc.path(req["program"]), self.svc._rel(req["program"])
        view = View(root, rel)
        index = view.boundary(req.get("upto"))
        lid = self.layout_ids(req)[0]
        sid = self.initial(lid)
        reply = {"program": rel, "phase": view.phases[index]["name"], "layout": lid, "rollouts": 0}
        if index == 0:
            return {**reply, "steps": 0, "phases": [], "stored": True, "state": sid, "charged": 0}
        row = self._segment(root, view, sid, 0, index, None, use, store=True, log=bool(req.get("log")), why="stage")
        row.pop("_reads", None)
        reply.update(steps=row["steps"], rollouts=1, charge=row["charge"],
                     **({"units": row["units"]} if "units" in row else {}),
                     phases=[{k: v for k, v in p.items() if k != "evidence" or not p["ok"]} for p in row["phases"]])
        if "log" in row:
            reply["log"] = row["log"]
        if row.get("stored"):
            return {**reply, "stored": True, "state": row["state"]}
        return {**reply, "stored": False, "first_failure": row["first_failure"],
                "reason": row.get("reason") or (row.get("error") or f"the check of phase {row['first_failure']!r} failed")}

    def _trial(self, req, use) -> dict:
        root, rel = self.svc.path(req["program"]), self.svc._rel(req["program"])
        view = View(root, rel)
        sid = req.get("state")
        state = self.state(sid)
        start = state["phase_index"]
        stop, label = Practice._through(None, view, start, req.get("through"))
        overs = Practice._variants(None, view, req)
        repeat = max(1, int(req.get("repeat", 1)))
        rows = []
        for vi, over in enumerate(overs):
            for r in range(repeat):
                row = self._segment(root, view, sid, start, stop, over or None, use,
                                    store=req.get("store", True) and r == 0, log=bool(req.get("log")))
                row.pop("_reads", None)
                rows.append({**({"variant": vi, "params": over} if req.get("variants") else {}),
                             **({"repeat": r} if repeat > 1 else {}), **row})
        return {"program": rel, "state": sid, "phase": view.phases[start]["name"], "through": label,
                "stale": Practice.stale(None, view, state), "layout": state["layout_id"], "trials": rows,
                "passed": sum(bool(r["ok"]) for r in rows), "steps": sum(r["steps"] for r in rows),
                "rollouts": len(rows)}

    def _ledger(self, req) -> dict:
        root, rel = self.svc.path(req["program"]), self.svc._rel(req["program"])
        view = View(root, rel)
        reply = self.ledger.report(view, 0)
        reply["states"] = [{"state": sid, "phase_index": s["phase_index"],
                            "phase": view.phases[s["phase_index"]]["name"] if s["phase_index"] < len(view.phases) else None,
                            "layout": s["layout_id"], "steps": s["steps"], "stale": Practice.stale(None, view, s),
                            "created_by": s["created_by"]} for sid, s in self.states.items()]
        tuned = self.tuner.summary(root, rel)
        if tuned:
            reply["tune"] = tuned
        reply["rollouts"] = 0
        return reply

    def _tune(self, req, use) -> dict:
        root, rel = self.svc.path(req["program"]), self.svc._rel(req["program"])
        ids = self.layout_ids({"layouts": req.get("layouts"), "draw": req.get("draw") or 16, "seed": req.get("seed", 0)})
        lays = [{"id": lid} for lid in ids]  # the pool as tune sees it: ids only
        out = req.get("out") or "output/tune.json"
        limit = int(req.pop("_limit"))
        units = req.pop("_limit_units", None)
        units = None if units is None else Fraction(units)
        req = {**req, "label_cost": self.label_cost}
        reply = self.tuner.command(None, root, rel, req, limit, lays, self.svc.path(out, must_exist=False),
                                   cls=lambda *a: RealCall(self, *a, unit_limit=units), use=use)
        reply["out"] = out
        return reply


# ---------------------------------------------------------------------------- tune in real mode
def _real_call_class():
    from .autolabel import LabelCall
    from .autotune import _Out

    class RealCall(LabelCall):
        """``tune`` with labels and segment / phase units (autolabel.py), its runs made by the real-mode worker:
        own perception, the operator's restores and charges, the label from the operator."""

        def __init__(self, real, *args, unit_limit=None):
            self.real, self.unit_limit, self.short_units = real, unit_limit, None
            super().__init__(*args)
            for k in ("operator_steps", "observe_steps"):
                self.use.setdefault(k, 0)
            self.use.setdefault("units", Fraction(0))  # the budget of a unit-budget session (units.py)

        def _admit(self, need, units=Fraction(0)):
            """A run starts only if its step bound fits in what is left of the step allowance and (unit budget) its
            units in what is left of the allowance in units."""
            self.short_units = None
            if need > self.left():
                raise _Out(need)
            if self.unit_limit is not None and self.use["units"] + units > self.unit_limit:
                self.short_units = units
                raise _Out(need)

        def short_note(self) -> str:
            if self.unit_limit is None or self.short_units is None:
                return super().short_note()
            return (f"stopped with {num(self.unit_limit - self.use['units'])} units of the allowance left: the next "
                    f"rollout takes {num(self.short_units)}")

        def report(self, stopped):
            reply, detail = super().report(stopped)
            if self.unit_limit is not None:
                reply["allowance_units"] = num(self.unit_limit)
                reply["spent_units"] = num(self.use["units"])
                if self.limit >= UNLIMITED_STEPS:
                    reply["allowance_steps"] = None  # no step allowance was given
            return reply, detail

        def charged(self) -> int:
            u = self.use
            return u["steps"] + u["label_steps"] + u["operator_steps"] + u["observe_steps"]

        def _acct(self, one, kind="trial") -> int:
            cost = one["steps"] + one["label_steps"] + one["operator_steps"] + one["observe_steps"]
            for k in one:
                self.use[k] += one[k]
            self.ran += 1
            if self.cur is not None:
                now = self.now[self.cur]
                now["steps"] += cost
                now["trials"] += 1
                if kind in ("staging", "label"):
                    now[f"{kind}_steps"] += cost
            return cost

        def _one(self, res, label=False):
            c = res["charge"]
            return {"steps": c["motion"], "restores": 0 if label else 1, "resets": 1 if label else 0,
                    "label_steps": c["label"], "operator_steps": c["operator"], "observe_steps": c["observe"],
                    "units": res["units"]}

        def _have(self, sid) -> bool:
            return sid is not None and sid in self.real.states

        def _drop(self, sid):
            s = self.real.states.get(sid)
            if s is not None and s["phase_index"] > 0:
                del self.real.states[sid]

        def initial(self, lay) -> str:
            return self.real.initial(lay["id"])

        def run_segment(self, si, sid, over=None, kind="trial") -> dict:
            a, b, _ = self.segs[si]
            view, real = self.view, self.real
            state = real.state(sid)
            self._admit(real.bound_episode(state["steps"]), rollout_units(a, b, len(view.phases), real.open_end))
            one = {"steps": 0, "restores": 0, "resets": 0, "label_steps": 0, "operator_steps": 0, "observe_steps": 0}
            row = real._segment(self.root, view, sid, a, b, over, one, store=True, advisory=self.st["advisory"],
                                why="tune")
            one["resets"] = 0
            cost = self._acct(one, kind)
            s = self.sg(si)
            s["cost_sum"] += cost
            s["cost_n"] += 1
            rows = [(p["name"], bool(p["ok"]), int(p["steps"])) for p in row["phases"]]
            for name, names in row.pop("_reads").items():
                self.st["reads"].setdefault(name, set()).update(names)
            broke = None
            if len(rows) < b - a and (row.get("time_limit") or row.get("error")) and not (rows and not rows[-1][1]):
                broke = len(rows)  # the time limit or an error cut this phase: a fail whatever its check
                rows.append((view.phases[a + len(rows)]["name"], False, 0))
            R = {"from": sid, "rows": rows, "steps": row["steps"], "early_end": False, "end": row.get("state"),
                 "broke": broke}
            R["stop"] = next((a + k for k in range(len(rows)) if self.verdict(R, si, a + k) is False), None)
            R["ok"] = R["stop"] is None and len(rows) == b - a and not row.get("error")
            if row.get("error"):
                R["error"] = row["error"]
            return R

        def _label_run(self, lay, over):
            real = self.real
            self._admit(real.bound_episode(0, True), Fraction(1))
            res = real.episode(self.root, real.states[real.initial(lay["id"])], 0, None, early=False, over=over,
                               label=True, why="tune label")
            real._record(self.view, res, 0, None, over)
            for name, names in res["reads"].items():
                self.st["reads"].setdefault(name, set()).update(names)
            cost = self._acct(self._one(res, True), "label")
            return bool(res["label"]), {n: bool(ok) for n, ok, *_ in res["rows"]}, cost

    return RealCall


def RealCall(real, *args, **kw):
    return _real_call_class()(real, *args, **kw)
