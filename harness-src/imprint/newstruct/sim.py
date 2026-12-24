"""Inner-loop simulator of the new structure (DESIGN.md, step 5).

The official DexJoCo environment built exactly as a RAX episode builds it (services/dexjoco/session.py: global seed,
DexJoCoOpenPIEnv, IMPRINT wide-layout wrapper), driven with the same 44-d rows a RAX controller sends
([r_xyz, r_rotvec, r_hand16, l_xyz, l_rotvec, l_hand16], one per 0.02 s control step). On top of that, what only the
inner loop may use:

- explicit layouts (``reset(layout=...)``) drawn by the learner itself, never the formal ones;
- the true object poses (``objects()``), for the inner loop's own checks and CEM; a deployed controller never sees them;
- state snapshots (``snapshot()`` / ``restore()``) so a phase can be re-run from the same state;
- a fast mode (``images=False``, the default): blank camera images, no real-time sleep and (``fast_controller=True``,
  the default) newstruct.fastosc's bit-identical copy of the official operational-space controller, ~2x cheaper.
  These apply to this env only: its ``step`` is the official one (same code object) resolving ``time`` and ``opspace``
  in its own copy of the env module's globals, so an images=True env in the same process stays official and the fast
  env never sleeps. Physics, the official success check and the step cap (1500; a longer-episode task variant's own,
  ``Sim.step_cap`` from newstruct.caps) are untouched
  (``python -m newstruct.sim --check`` compares both modes; ``python -m newstruct.check_accel`` checks the fast
  controller and the worker pool bit for bit; ACCEL.md has the numbers).

Runs under the DexJoCo runtime python (mujoco 3.4):
    PYTHONPATH=harness-src/imprint "$NEWSTRUCT_RAX/runtime/envs/dexjoco/bin/python" -m newstruct.sim --check
"""
from __future__ import annotations

import copy
import importlib
import json
import os
import random
import threading
import time as _time
import types
import zlib
from pathlib import Path

import numpy as np

from .caps import WIDE, step_cap, wide  # noqa: F401  (the per-task step cap; ``wide`` = the wide-layout module)

# The RAX checkout whose DexJoCo configs are read here and whose services bridge/ctx_shim.py imports. NEWSTRUCT_RAX
# names another one (a task variant must be installed in the checkout the harness reads).
RAX = Path(os.environ.get("NEWSTRUCT_RAX") or os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco"))
# task -> (official env name, env module)
TASKS = {
    "bimanual_block_stack6": ("bimanual_block_stack6", "services.dexjoco.block_stack_env"),
    "bimanual_hanoi_wide": ("bimanual_hanoi", "panda_bimanual_hanoi_env"),
    "bimanual_hanoi3_wide": ("bimanual_hanoi", "panda_bimanual_hanoi_env"),
    "bimanual_hanoi4_wide": ("bimanual_hanoi", "panda_bimanual_hanoi_env"),
    "bimanual_hanoi7_wide": ("bimanual_hanoi", "panda_bimanual_hanoi_env"),
    "bimanual_hanoi_random": ("bimanual_hanoi", "panda_bimanual_hanoi_env"),
    "bimanual_assembly_wide": ("bimanual_assembly", "panda_bimanual_assembly_env"),
    "bimanual_assembly_random": ("bimanual_assembly", "panda_bimanual_assembly_env"),
    "bimanual_microwave_cook": ("bimanual_microwave_cook", "panda_bimanual_microwave_cook_env"),
}
CONTROL_DT = 0.02
STEP_CAP = 1500  # the official cap; a task's own: step_cap(task), Sim.step_cap


class _BlankRenderer:
    """Stand-in for MujocoRenderer in fast mode: black images, no OpenGL. Rendering draws no random numbers."""

    def __init__(self, model, data, *args, **kwargs):
        self.model = model

    def render(self, render_mode=None, camera_id=None, *args, **kwargs):
        vis = self.model.vis.global_
        return np.zeros((int(vis.offheight), int(vis.offwidth), 3), dtype=np.uint8)

    def close(self):
        pass


_NO_SLEEP = types.SimpleNamespace(time=_time.time, monotonic=_time.monotonic, perf_counter=_time.perf_counter,
                                  sleep=lambda s: None)
_BUILD_LOCK = threading.Lock()


def _fast_step(raw, envmod, fast_controller: bool):
    """The official ``step`` of ``raw``'s class (same code object) bound to ``raw`` alone, resolving its globals in a
    copy of the env module's namespace where ``time.sleep`` does nothing and, with ``fast_controller``, ``opspace`` is
    newstruct.fastosc's bit-identical controller. The env module and every other env (images=True) are untouched."""
    official = type(raw).step
    glb = dict(vars(envmod))
    glb["time"] = _NO_SLEEP
    if fast_controller:
        from .fastosc import opspace
        glb["opspace"] = opspace
    fn = types.FunctionType(official.__code__, glb, official.__name__, official.__defaults__, official.__closure__)
    fn.__kwdefaults__ = official.__kwdefaults__
    return types.MethodType(fn, raw)


def episode_seed(layout: dict) -> int:
    """The global-RNG seed of an episode: ``layout['seed']`` when given, else a stable hash of the layout values."""
    if layout.get("seed") is not None:
        return int(layout["seed"]) % 2 ** 32
    key = json.dumps({k: round(float(v), 9) for k, v in sorted(layout.items())}, sort_keys=True)
    return zlib.crc32(key.encode())


class Sim:
    """One official environment of ``task``; ``reset`` starts a new episode on a given (or drawn) layout."""

    def __init__(self, task: str, seed: int = 0, images: bool = False, fast_controller: bool = True):
        if task not in TASKS:
            raise ValueError(f"unknown task {task}; known: {sorted(TASKS)}")
        self.task, self.images, self.seed = task, images, seed
        self.step_cap = step_cap(task)
        self.env_name, module = TASKS[task]
        if task == "bimanual_block_stack6":
            import sys
            if str(RAX) not in sys.path:sys.path.insert(0,str(RAX))
            from services.dexjoco.block_stack import register_env
            register_env()
        self._envmod = importlib.import_module(module if module.startswith("services.") else f"dexjoco.sim.envs.{module}")
        from dexjoco_openpi_client.dexjoco_openpi_env import DexJoCoOpenPIEnv
        from dexjoco_openpi_client.eval_dexjoco_openpi import _set_seed
        import yaml

        regime = "rand_obj" if task in ("bimanual_microwave_cook", "bimanual_block_stack6") else "rand_full"
        if task == "bimanual_block_stack6":
            from services.dexjoco.block_stack import config
            cfg=config()
        else:
            cfg = yaml.safe_load((RAX / f"DexJoCo/configs/{regime}/{self.env_name}.yaml").read_text())
        # Fast mode: the env creates its renderer in __init__, so the blank renderer is put on the env module only
        # while this env is built (under a lock: an images=True env may be built in another thread), then restored.
        with _BUILD_LOCK:
            renderer = self._envmod.MujocoRenderer
            if not images:
                self._envmod.MujocoRenderer = _BlankRenderer
            try:
                _set_seed(seed)
                self.env = DexJoCoOpenPIEnv(env_name=self.env_name, camera_mapping=cfg["camera_mapping"], seed=seed,
                                            rand_full=regime == "rand_full", randomize_dynamics=False, dual_arm=True,
                                            prompt=cfg["prompt"], render_mode="rgb_array")
                self.env.start()
            finally:
                self._envmod.MujocoRenderer = renderer
        if not images:
            # no real-time sleep (and the fast controller) for this env's step only
            self.env.env.unwrapped.step = _fast_step(self.env.env.unwrapped, self._envmod, fast_controller)
            # The wrapper resizes every camera image each step; the inner loop only needs the state.
            prompt = self.env.prompt if hasattr(self.env, "prompt") else cfg["prompt"]
            self.env._process_obs = lambda obs: {"state": obs["state"][:46], "prompt": prompt}
            self.env._update_raw_obs = lambda obs: None
        self.raw = self.env.env.unwrapped
        wide.install(self.raw, task)
        # An explicit layout is applied inside the raw reset, as the wide wrapper applies its draw, so the wrappers
        # above process the observation exactly as for an official reset.
        self._pending = None
        inner = self.raw.reset

        def reset(*args, **kwargs):
            obs, info = inner(*args, **kwargs)
            if self._pending is None:
                return obs, info
            lay, self._pending = self._pending, None
            if self.env_name == "bimanual_hanoi":
                self.raw._model.body_quat[self.raw._base_body_id] = [1.0, 0.0, 0.0, 0.0]
                wide.apply_layout(self.raw, float(lay["x"]), float(lay["y"]), np.deg2rad(lay["yaw_deg"]))
            else:
                wide.apply_assembly(self.raw, {k: float(lay[k]) for k in wide.ASSEMBLY_ORDER})
            self.raw._imprint_layout = dict(lay)
            return self.raw._compute_observation(), info

        self.raw.reset = reset
        self.steps = 0
        self.episodes = 0  # resets so far (tells whether an episode began on this Sim since a given moment)
        self.layout = None

    def reseed(self):
        """Put the global RNGs (numpy's and ``random``'s) back where ``Sim(task, seed)`` leaves them, so what follows
        draws what it would in a freshly built Sim (a reset with an explicit layout seeds numpy's RNG itself;
        ``reset(None)``, the ``random`` module and program code still draw from the global streams)."""
        from dexjoco_openpi_client.eval_dexjoco_openpi import _set_seed
        _set_seed(self.seed)

    # ------------------------------------------------------------------ episodes
    def reset(self, layout: dict | None = None):
        """New episode. ``layout``: hanoi {x, y, yaw_deg}; assembly {peg_x, peg_y, peg_yaw_deg, tray_x, tray_y,
        tray_yaw_deg}; optional ``seed``. None keeps the layout the reset drew (official or wide draw from the global
        RNG). The env's other per-episode draws (table height, masses, colours) come from the global numpy RNG and its
        visual randomisation (lighting, scene camera, table texture) from Python's ``random``; both are seeded from
        ``episode_seed(layout)`` first: the same layout dict always gives the same episode, and two layouts with
        different seeds look different (Python's ``random`` no longer stays at the Sim's construction seed)."""
        # A seed-only official-assembly descriptor requests the environment's own
        # reset draw. There are no pose values to overwrite after the reset.
        official_draw = self.task in ("bimanual_assembly_random", "bimanual_microwave_cook", "bimanual_block_stack6") and layout is not None and set(layout) == {"seed"}
        if self.task in ("bimanual_microwave_cook", "bimanual_block_stack6") and layout is not None and not official_draw:
            raise ValueError("task practice requires a seed-only native reset")
        self._pending = dict(layout) if layout is not None and not official_draw else None
        if layout is not None:
            np.random.seed(episode_seed(layout))
            random.seed(episode_seed(layout))
        self.episodes += 1
        if self.task == "bimanual_block_stack6" and official_draw:
            self.raw._stack_rng = np.random.default_rng(int(layout["seed"]))
        self.env.reset()
        self.layout = dict(getattr(self.raw, "_imprint_layout", {}) or {})
        self.steps = 0
        return self.state()

    def draw_layout(self, rng: np.random.Generator, wide_range: bool = True) -> dict:
        """A layout from the task's wide (or official) range, from the caller's own RNG."""
        if getattr(self, "task", None) in ("bimanual_assembly_random", "bimanual_microwave_cook", "bimanual_block_stack6"):
            # Sample episode identities, not substitute object poses. Real-mode
            # starts a fresh native environment for this seed, retaining all
            # official correlations between pose, table height and appearance.
            # Keep practice disjoint from official formal seeds and the native
            # exploration seed range of this comparison by construction.
            return {"seed": int(rng.integers(1_000_000, 2 ** 31))}
        if self.env_name == "bimanual_hanoi":
            r = wide.RANGE if wide_range else {"x": (-0.25, -0.20), "y": (0.0, 0.0), "yaw_deg": (0.0, 0.0)}
            return {**{k: float(rng.uniform(*r[k])) for k in ("x", "y", "yaw_deg")}, "seed": int(rng.integers(2 ** 31))}
        r = wide.ASSEMBLY_RANGE if wide_range else {
            "peg_x": (-0.30, -0.25), "peg_y": (-0.25, -0.20), "peg_yaw_deg": (-10.0, 10.0),
            "tray_x": (-0.30, -0.20), "tray_y": (0.15, 0.25), "tray_yaw_deg": (-20.0, 20.0)}
        for _ in range(wide.ASSEMBLY_MAX_DRAWS):
            v = {k: float(rng.uniform(*r[k])) for k in wide.ASSEMBLY_ORDER}
            if wide.assembly_clearance(v) >= wide.ASSEMBLY_MIN_CLEARANCE:
                break
        return {**v, "seed": int(rng.integers(2 ** 31))}

    # ------------------------------------------------------------------ io
    def state(self) -> np.ndarray:
        """46-d proprio as a RAX observation's ``state``: [R pos 3, R quat wxyz 4, L pos 3, L quat 4, R hand 16,
        L hand 16]."""
        return np.asarray(self.env.obs["state"], dtype=np.float64).copy()

    def step(self, row) -> dict:
        """One 44-d row (one control step). Returns {done, success, steps}."""
        self.env.step(np.asarray(row, dtype=np.float64))
        self.steps += 1
        return {"done": bool(self.env.is_done), "success": bool(self.env.is_success), "steps": self.steps}

    def run(self, rows) -> dict:
        out = {"done": False, "success": False, "steps": self.steps}
        for row in rows:
            out = self.step(row)
            if out["done"]:
                break
        return out

    def objects(self) -> dict:
        """True object poses (inner loop only): name -> [x, y, z, qw, qx, qy, qz]; hanoi adds post positions."""
        d = self.raw._data
        pose = lambda b: np.r_[d.body(b).xpos, d.body(b).xquat].astype(float)
        if self.env_name == "bimanual_hanoi":
            out = {name: pose(name) for name in self.raw._disk_names}
            out["hanoi_base"] = pose("hanoi_base")
            out["posts"] = {k: np.asarray(v, float) for k, v in self.raw._get_post_world_positions().items()}
            return out
        if self.env_name == "bimanual_block_stack6":
            return {n: pose(n) for n in self.raw._block_names}
        if self.env_name == "bimanual_microwave_cook":
            return {"hot_dog": pose("hot_dog"), "door_angle": float(d.joint("microjoint").qpos[0])}
        return {"peg": pose("industreal_round_peg_8mm"), "tray": pose("industreal_tray_insert_round_peg_8mm")}

    def camera_images(self) -> dict:
        """Camera images (only meaningful with images=True)."""
        return {k: np.asarray(v) for k, v in self.env.get_raw_images().items()}

    # ------------------------------------------------------------------ snapshots
    _SKIP = {"_model", "_data", "_viewer", "_renderer", "renderer", "mujoco_renderer", "np_random", "_np_random",
             "spec", "observation_space", "action_space"}

    def snapshot(self):
        """Everything a continuation depends on: a full copy of mjData (including the derived fields left by the
        last step, which the next step's operational-space controller reads), the env's own counters and the
        wrapper's flags."""
        data = copy.copy(self.raw._data)
        attrs = {}
        for k, v in self.raw.__dict__.items():
            if k in self._SKIP or callable(v):
                continue
            if isinstance(v, (bool, int, float, str, type(None), np.ndarray, np.generic, list, dict, tuple)):
                attrs[k] = copy.deepcopy(v)
        wrap = {k: copy.deepcopy(getattr(self.env, k)) for k in ("_done", "_success", "obs") if hasattr(self.env, k)}
        return {"data": data, "attrs": attrs, "wrap": wrap, "steps": self.steps, "layout": copy.deepcopy(self.layout)}

    def restore(self, snap):
        """Continue from ``snap``: the env gets a fresh copy of the saved mjData (MuJoCo's python bindings copy
        mjData whole, not in place), and every object that held the old mjData is pointed at the new one."""
        old, new = self.raw._data, copy.copy(snap["data"])
        self.raw._data = new
        for holder in [self.raw] + [v for v in self.raw.__dict__.values() if hasattr(v, "__dict__")]:
            for k, v in vars(holder).items():
                if v is old:
                    setattr(holder, k, new)
        for k, v in snap["attrs"].items():
            setattr(self.raw, k, copy.deepcopy(v))
        for k, v in snap["wrap"].items():
            setattr(self.env, k, copy.deepcopy(v))
        self.steps, self.layout = snap["steps"], copy.deepcopy(snap["layout"])


def hold_row(state: np.ndarray) -> np.ndarray:
    """44-d row that commands the measured flange poses and hand joints of ``state`` (a 'stay')."""
    from scipy.spatial.transform import Rotation
    s = np.asarray(state, float)
    rv = lambda q: Rotation.from_quat(q, scalar_first=True).as_rotvec()
    return np.concatenate([s[0:3], rv(s[3:7]), s[14:30], s[7:10], rv(s[10:14]), s[30:46]])


def _check(task: str) -> None:
    """Snapshot determinism and fast-mode equality on a short scripted motion."""
    rng = np.random.default_rng(1)
    sim = Sim(task)
    lay = sim.draw_layout(rng)
    s0 = sim.reset(lay)
    base = hold_row(s0)
    rows = []
    for t in range(120):  # move the right flange down and back, open/close the right hand a little
        r = base.copy()
        r[2] -= 0.08 * np.sin(np.pi * t / 120)
        r[6:22] += 0.2 * np.sin(np.pi * t / 60)
        rows.append(r)
    t0 = _time.time()
    sim.run(rows[:40])
    snap = sim.snapshot()
    sim.run(rows[40:])
    a = sim.state()
    dt = _time.time() - t0
    sim.restore(snap)
    sim.run(rows[40:])
    b = sim.state()
    print(f"{task}: layout {np.round(list(lay.values()), 3)}; 120 steps in {dt:.2f} s fast; "
          f"snapshot replay max |diff| {np.max(np.abs(a - b)):.3e}")
    real = Sim(task, images=True)
    real.reset(lay)
    t0 = _time.time()
    real.run(rows)
    print(f"  official mode (images, real-time) {_time.time() - t0:.2f} s; fast vs official max |diff| "
          f"{np.max(np.abs(real.state() - a)):.3e}")


if __name__ == "__main__":
    import sys
    if "--check" in sys.argv:
        for task in ("bimanual_hanoi_wide", "bimanual_assembly_wide"):
            _check(task)
