"""OPERATOR ONLY -- never give this file, its output or the truth it reads to the learning agent (the skill builder
must not copy it; see OPERATOR.md).

Measures the error of the demo-brief estimates against simulator truth, and holds the operator's task knowledge:

- ``TABLE``: the per-task object table (which hand moves which object, yaw symmetry, yaw offset, target) that the
  shipped tools no longer carry; ``CLI``: what an agent can plausibly pass from the task text (object names and
  targets, no symmetries / offsets); ``generic``: nothing (the shipped default).
- ``board_fit``: the hanoi board from the post estimates (posts collinear and equally spaced) -- task knowledge.
- ``EST_ERR``: the estimators' measured errors; ``calibrated_brief`` widens the priors by them (the former default).

The truth comes from replaying each expert demo in the official DexJoCo environment from its recorded initial state
(the privileged columns state[0, 46:]: initial object poses / board position, table height) and reading the true
object poses at every step. The estimates are computed by the agent-side code from state[0:46] only, on the recorded
proprio (``rec``, the real use) and, with ``--replayed``, on the replay's own proprio (``rep``, the estimator alone;
the replay follows the recording to ~2 mm at the flange, ~3 mm at the fingertips on average).

Reference points: disk centre; peg long axis (error across the axis; ``along`` = position along it from the peg's
insertion end); tray: hole axis at the tray bottom (the hand grips the hole block's wall, so the tray grasp "error"
is mostly where the hand grips). Held tracks are compared with the object point that was under the grasp point at
the grasp step. Yaw errors are taken modulo the object's true symmetry.

    PYTHONPATH=harness-src/imprint "$NEWSTRUCT_RAX/runtime/envs/dexjoco/bin/python" \
        -m newstruct.brief.validate [--task hanoi|assembly|all] [--replayed] [--verbose]
    ... -m newstruct.brief.validate --calibrated-brief hanoi --out brief_operator.json   # truth-widened priors
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np

from . import events, priors, relative
from .demo import FINGERS, SIDES, from_arrays, load, wrap

DEMOS = Path(
    __import__("os").environ.get("D11_DEMOS")
    or __import__("os").environ.get("DRILL_DEXJOCO_DEMOS")
    or (Path.home() / "rax/runtime-dexjoco/reference-demos/dexjoco")
)
TASK_DIRS = {"hanoi": "bimanual_hanoi_random", "assembly": "bimanual_assembly_random"}
ENV = {"hanoi": "bimanual_hanoi", "assembly": "bimanual_assembly"}
PEG_AXIS_LOCAL = np.array([0.0, 0.0, 1.0])   # peg body z = long axis (collision cylinder along local z)
# operator task knowledge
TRUTH_OBJECT = {"hanoi": {"right": "medium_disk", "left": "small_disk"}, "assembly": {"right": "peg", "left": "tray"}}
TRUE_SYMMETRY = {"medium_disk": 90, "small_disk": 90, "tray": 90, "peg": 180}
TABLE = {
    "hanoi": dict(hand_objects=TRUTH_OBJECT["hanoi"], symmetry={"medium_disk": 90, "small_disk": 90}),
    "assembly": dict(hand_objects=TRUTH_OBJECT["assembly"], symmetry={"tray": 90, "peg": 180},
                     yaw_offset={"peg": 90}, targets={"peg": "tray"}),
}
CLI = {
    "hanoi": dict(hand_objects=TRUTH_OBJECT["hanoi"], targets={"small_disk": "medium_disk"}),
    "assembly": dict(hand_objects=TRUTH_OBJECT["assembly"], targets={"peg": "tray"}),
}
CONFIGS = ("generic", "cli", "table")
# estimator error (1 sigma), mean |error| of the table configuration on the recorded proprio (OPERATOR.md)
EST_ERR = {"grasp_point": 0.02, "release_point": 0.02, "track": 0.015, "relation": 0.017,
           "yaw": {"medium_disk": 20.0, "small_disk": 25.0, "tray": 8.0, "peg": 10.0}, "board": 0.015,
           "board_yaw": 3.0}


def specs_for(task: str, config: str) -> dict:
    return relative.object_specs(**({"generic": {}, "cli": CLI[task], "table": TABLE[task]}[config]))


def est_err(kind, unit, name) -> float:
    """The truth-measured width of a prior read from an estimate of ``kind`` (operator calibration)."""
    if kind is None:
        return 0.0
    if kind.startswith("yaw:"):
        return EST_ERR["yaw"].get(kind[4:], 20.0) if unit == "deg" else 0.0
    return EST_ERR.get(kind, 0.0)


def board_fit(est: dict) -> dict | None:
    """Hanoi board from the post estimates of the table configuration: A = B0 - v (small disk at grasp), B = B0
    (medium disk at grasp), C = B0 + v (both disks at release); posts collinear and equally spaced."""
    objs, pts = est["objects"], []
    if "small_disk" in objs:
        pts.append((-1, objs["small_disk"]["grasp"]["pos"]))
    if "medium_disk" in objs:
        pts.append((0, objs["medium_disk"]["grasp"]["pos"]))
    for o in ("medium_disk", "small_disk"):
        if o in objs and "release" in objs[o]:
            pts.append((1, objs[o]["release"]["pos"]))
    if len({k for k, _ in pts}) < 2:
        return None
    A = np.array([[1.0, 0.0, k, 0.0] for k, _ in pts] + [[0.0, 1.0, 0.0, k] for k, _ in pts])
    b = np.array([p[0] for _, p in pts] + [p[1] for _, p in pts])
    sol = np.linalg.lstsq(A, b, rcond=None)[0]
    b0, v = sol[:2], sol[2:]
    z = float(np.mean([p[2] for k, p in pts if k <= 0]))
    posts = {label: np.r_[b0 + k * v, z] for k, label in ((-1, "A"), (0, "B"), (1, "C"))}
    yaw = float(wrap(np.arctan2(v[1], v[0]) + np.pi / 2))   # 0 when A -> C points along -y (official layout)
    return dict(posts=posts, yaw=yaw, yaw_deg=round(float(np.degrees(yaw)), 1), spacing=round(float(np.linalg.norm(v)), 4))


def calibrated_brief(task: str, paths: list) -> dict:
    """The former default brief: the task table, priors widened by EST_ERR, the hanoi board (operator only)."""
    brief = priors.build(paths, specs_for(task, "table"), label=task, extra_err=est_err)
    if task == "hanoi":
        boards = []
        for p in paths:
            d = load(p)
            boards.append(board_fit(relative.estimate(d, events.detect(d), specs_for(task, "table"))))
        brief["operator"] = dict(board=priors._r(boards), note="truth-widened priors (EST_ERR) and task tables")
    return brief


def replay_truth(task: str, demo_dir: Path) -> dict:
    """Replay the demo's commanded actions in the official env from its recorded initial state; per step the true
    object poses (name -> (T,7) pos + quat wxyz), hanoi post tops (T,3,3), the true fingertip points (side ->
    (T,4,3), canonical order) and the replayed proprio (T,46)."""
    import mujoco
    from dexjoco.tasks import CONFIG_MAPPING
    from dexjoco.tasks.state_restorers import _STATE_RESTORERS, _split_state_by_proprio
    from newstruct.sim import Sim

    with np.load(demo_dir / "trajectory.npz") as z:
        full0 = np.asarray(z["state"][0], float).ravel()   # privileged initial state (operator only)
        action = np.asarray(z["action"], float)
    sim = Sim(f"bimanual_{task}_random")
    sim.reset()
    raw, env_name = sim.raw, ENV[task]
    config = CONFIG_MAPPING[env_name]()
    parts = _split_state_by_proprio(full0, config.proprio_keys, raw._compute_observation()["state"])
    _STATE_RESTORERS[env_name](raw, parts)
    mujoco.mj_forward(raw._model, raw._data)
    m, d = raw._model, raw._data
    names = (raw._disk_names + ["hanoi_base"]) if task == "hanoi" else \
        ["industreal_round_peg_8mm", "industreal_tray_insert_round_peg_8mm"]
    tip_geoms = {}
    for side in SIDES:
        tip_geoms[side] = []
        for f in FINGERS:
            b = m.body(f"{f}_tip_{side}").id
            tip_geoms[side].append([g for g in range(m.ngeom) if m.geom_bodyid[g] == b
                                    and m.geom_type[g] == mujoco.mjtGeom.mjGEOM_CAPSULE][0])
    out = {n: [] for n in names}
    out.update(posts=[], tips={s: [] for s in SIDES}, proprio=[], success_step=None)
    for i, row in enumerate(action):
        obs, _, done, _, info = raw.step({"right": row[:23], "left": row[23:46]})
        for n in names:
            out[n].append(np.r_[d.body(n).xpos, d.body(n).xquat])
        if task == "hanoi":
            p = raw._get_post_world_positions()
            out["posts"].append(np.array([p["A"], p["B"], p["C"]]))
        for side in SIDES:
            out["tips"][side].append(d.geom_xpos[tip_geoms[side]].copy())
        st = obs["state"]
        out["proprio"].append(np.r_[np.ravel(st["tcp_pose"]), np.ravel(st["gripper_pose"])])
        if info.get("succeed") and out["success_step"] is None:
            out["success_step"] = i + 1
        if done:
            break
    for k in names + ["posts", "proprio"]:
        out[k] = np.asarray(out[k])
    out["tips"] = {s: np.asarray(v) for s, v in out["tips"].items()}
    if task == "assembly":
        out["peg"], out["tray"] = out.pop("industreal_round_peg_8mm"), out.pop("industreal_tray_insert_round_peg_8mm")
    else:
        out["medium_disk"], out["small_disk"] = out.pop("hanoi_disk_medium"), out.pop("hanoi_disk_small")
        out["large_disk"], out["base"] = out.pop("hanoi_disk_large"), out.pop("hanoi_base")
    return out


def _quat_R(q):
    from scipy.spatial.transform import Rotation
    return Rotation.from_quat(np.asarray(q), scalar_first=True).as_matrix()


def true_frame(task: str, obj: str, truth: dict, t: int) -> tuple[np.ndarray, float, np.ndarray]:
    """True reference point, reference yaw (rad) and the object's rotation at step t, with the same conventions
    as relative.OBJECTS: disks: centre, yaw of a face normal (mod 90); tray: hole axis at the tray bottom, yaw of
    a wall normal (mod 90); peg: body origin (the end that goes down into the hole), yaw of the long axis (mod 180)."""
    pose = truth[obj][min(t, len(truth[obj]) - 1)]
    R = _quat_R(pose[3:])
    if obj == "peg":
        axis = R @ PEG_AXIS_LOCAL
        return pose[:3], float(np.arctan2(axis[1], axis[0])), R
    return pose[:3], float(np.arctan2(R[1, 0], R[0, 0])), R


def _err(est, true, axis=None) -> dict:
    """Position error (mm) split in xy / z; for a line object (axis given) only the part across the axis, with
    the along-axis offset reported apart."""
    e = np.asarray(est, float) - np.asarray(true, float)
    along = None
    if axis is not None:
        along = float(e @ axis)
        e = e - along * axis
    return dict(dxy=1000 * float(np.linalg.norm(e[:2])), dz=1000 * float(e[2]), d3=1000 * float(np.linalg.norm(e)),
                along=None if along is None else 1000 * along)


def _material_point(task, obj, truth, t0, p0):
    """The object point that was at p0 at step t0, as a function of the step (true object motion)."""
    q0 = truth[obj][t0]
    local = _quat_R(q0[3:]).T @ (np.asarray(p0) - q0[:3])
    return lambda t: truth[obj][t][:3] + _quat_R(truth[obj][t][3:]) @ local


def errors(task: str, demo, truth: dict, label: str, config: str) -> list[dict]:
    """Error rows of the estimator in one configuration run on ``demo`` (recorded or replayed proprio)."""
    specs = specs_for(task, config)
    est = relative.estimate(demo, events.detect(demo), specs)
    n = len(truth["proprio"])
    rows, name = [], f"{re.sub(r'^.*?_demo_', '', demo.name)[:19]}/{label}"
    add = lambda moment, err, dyaw=None: rows.append(dict(demo=name, mode=label, config=config, moment=moment,
                                                          dyaw=dyaw, **err))
    none = dict(dxy=None, dz=None, d3=None, along=None)
    for oname, o in est["objects"].items():
        obj = TRUTH_OBJECT[task][o["hand"]]   # the true object this hand moved (operator knowledge)
        period = np.radians(TRUE_SYMMETRY[obj])
        for moment in ("grasp", "release"):
            if moment not in o:
                continue
            m = o[moment]
            tp, tyaw, R = true_frame(task, obj, truth, min(m["step"], n - 1))
            axis = R @ PEG_AXIS_LOCAL if obj == "peg" else None
            if axis is not None and moment == "release":   # standing in the hole: axis angle, no yaw
                add(f"{obj}.release", _err(m["pos"], tp, axis))
                if "axis" in m:
                    add(f"{obj}.release.axis_angle", none,
                        float(np.degrees(np.arccos(min(1.0, abs(float(m["axis"] @ axis)))))))
                continue
            add(f"{obj}.{moment}", _err(m["pos"], tp, axis), float(np.degrees(wrap(m["yaw"] - tyaw, period))))
        tr = o["track"]
        mp = _material_point(task, obj, truth, min(tr["steps"][0], n - 1), tr["pos"][0])
        for key, how in (("pos", "tips"), ("rigid_pos", "rigid")):
            e = [np.linalg.norm(p - mp(min(t, n - 1))) for t, p in zip(tr["steps"], tr[key])]
            add(f"{obj}.held({how}, rms)", dict(none, d3=1000 * float(np.sqrt(np.mean(np.square(e))))))
    if task == "hanoi" and config == "table":
        board = board_fit(est)
        if board is not None:
            posts = truth["posts"][0]
            for k, post in enumerate("ABC"):
                add(f"board.post_{post}(xy)", _err(np.r_[board["posts"][post][:2], 0], np.r_[posts[k][:2], 0]))
            v = posts[2] - posts[1]
            add("board.yaw", none, float(np.degrees(wrap(board["yaw"] - (np.arctan2(v[1], v[0]) + np.pi / 2)))))
    # a placed-relative-to-another-object target: the relation at release, as a world vector (yaw errors apart)
    for oname, spec in specs.items():
        tgt = spec["target"]
        if tgt in ("release", "none") or oname not in est["objects"] or tgt not in est["objects"]:
            continue
        o, other = est["objects"][oname], est["objects"][tgt]
        if "release" not in o:
            continue
        t = min(o["release"]["step"], n - 1)
        origin, _ = relative.target_frame(oname, est, t)
        ta, tb = TRUTH_OBJECT[task][o["hand"]], TRUTH_OBJECT[task][other["hand"]]
        ma = _material_point(task, ta, truth, min(o["track"]["steps"][0], n - 1), o["track"]["pos"][0])
        tt = other["track"]
        mb = _material_point(task, tb, truth, min(tt["steps"][0], n - 1), tt["pos"][0])
        add(f"{ta}_rel_{tb}(release)", _err(o["release"]["pos"] - origin, ma(t) - mb(min(t, len(truth[tb]) - 1))))
        if tb in ("tray",):
            _, tyaw, _ = true_frame(task, tb, truth, t)
            add(f"{tb}.yaw_at_{ta}_release", none,
                float(np.degrees(wrap(relative.target_frame(oname, est, t)[1] - tyaw, np.radians(TRUE_SYMMETRY[tb])))))
    return rows


def validate_demo(task: str, demo_dir: Path, replayed: bool = False, verbose: bool = False) -> list[dict]:
    """Every configuration on the recorded proprio (and on the replay's own proprio), against the replay truth."""
    demo = load(demo_dir)
    truth = replay_truth(task, demo_dir)
    n = len(truth["proprio"])
    rep = from_arrays(demo.name, demo_dir, truth["proprio"], demo.action[:n])
    if verbose:
        flange = np.abs(truth["proprio"][:, :3] - demo.state[:n, :3]).max(1)
        tips = max(np.linalg.norm(truth["tips"][s] - demo.arms[s].tips[:n], axis=-1).mean() for s in SIDES)
        fk = max(np.abs(truth["tips"][s] - rep.arms[s].tips).max() for s in SIDES)
        print(f"{demo.name}: replay vs recording: flange mean {1000 * flange.mean():.1f} / max {1000 * flange.max():.1f}"
              f" mm, fingertips mean {1000 * tips:.1f} mm; FK of replayed joints vs sim fingertips max {1000 * fk:.2f} mm;"
              f" replay success step {truth['success_step']}")
    rows = []
    for config in CONFIGS:
        rows += errors(task, demo, truth, "rec", config)
        if replayed:
            rows += errors(task, rep, truth, "rep", config)
    return rows


def report(rows: list[dict], per_demo: bool = False) -> None:
    fmt = lambda v, w=7, p=1: f"{v:{w}.{p}f}" if v is not None else " " * (w - 1) + "-"
    if per_demo:
        print(f"{'demo/mode':26s} {'config':8s} {'moment':28s} {'dxy mm':>7s} {'dz mm':>7s} {'|d| mm':>7s} "
              f"{'dyaw':>7s} {'along':>7s}")
        for r in rows:
            print(f"{r['demo']:26s} {r['config']:8s} {r['moment']:28s} {fmt(r['dxy'])} {fmt(r['dz'])} {fmt(r['d3'])} "
                  f"{fmt(r['dyaw'])} {fmt(r['along'])}")
    for mode in dict.fromkeys(r["mode"] for r in rows):
        print(f"\nsummary, estimator on the {'recorded' if mode == 'rec' else 'replayed'} proprio "
              f"(mean |error| / max |error| over demos; columns: generic | cli | table):")
        sel_mode = [r for r in rows if r["mode"] == mode]
        for moment in dict.fromkeys(r["moment"] for r in sel_mode):
            cells = []
            for config in CONFIGS:
                sel = [r for r in sel_mode if r["moment"] == moment and r["config"] == config]
                parts = []
                for k, unit in (("dxy", "xy"), ("dz", "z"), ("d3", "3d"), ("dyaw", "deg")):
                    v = [abs(r[k]) for r in sel if r[k] is not None]
                    if v:
                        parts.append(f"{unit} {np.mean(v):.1f}/{np.max(v):.1f}")
                cells.append(", ".join(parts) if sel else "n/a")
            print(f"  {moment:28s} " + "  |  ".join(f"{c:30s}" for c in cells))


def prior_widths(task: str) -> str:
    """How much the shipped (default-widening) priors are narrower than the truth-widened ones (table specs)."""
    paths = expert_dirs(task)
    plain = priors.build(paths, specs_for(task, "table"), label=task)["priors"]
    wide = priors.build(paths, specs_for(task, "table"), label=task, extra_err=est_err)["priors"]
    ratios = [plain[k]["std"] / wide[k]["std"] for k in plain if wide[k].get("extra_err")]
    return (f"{task}: {len(ratios)} of {len(plain)} priors had a truth-measured width; shipped std / truth-widened std:"
            f" median {np.median(ratios):.2f}, min {np.min(ratios):.2f}, max {np.max(ratios):.2f}")


def expert_dirs(task: str) -> list[Path]:
    return sorted(p for p in (DEMOS / TASK_DIRS[task] / "experts").iterdir() if (p / "trajectory.npz").exists())


def main():
    ap = argparse.ArgumentParser(description="operator-only validation of the demo brief against simulator truth")
    ap.add_argument("--task", default="all", choices=["hanoi", "assembly", "all"])
    ap.add_argument("--replayed", action="store_true", help="also run the estimator on the replay's own proprio")
    ap.add_argument("--verbose", action="store_true", help="per-demo rows")
    ap.add_argument("--calibrated-brief", choices=["hanoi", "assembly"], help="write the truth-widened brief")
    ap.add_argument("--out", help="output JSON of --calibrated-brief")
    a = ap.parse_args()
    if a.calibrated_brief:
        brief = calibrated_brief(a.calibrated_brief, expert_dirs(a.calibrated_brief))
        Path(a.out).write_text(json.dumps(brief, indent=1))
        print(f"wrote {a.out}")
        return
    for task in (["hanoi", "assembly"] if a.task == "all" else [a.task]):
        print(f"=== {task}")
        rows = []
        for d in expert_dirs(task):
            rows += validate_demo(task, d, a.replayed, verbose=True)
        report(rows, a.verbose)
        print(prior_widths(task))


if __name__ == "__main__":
    main()
