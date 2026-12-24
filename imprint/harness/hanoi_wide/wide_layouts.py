"""IMPRINT task variant bimanual_hanoi_wide: the official bimanual_hanoi rand_full task with the board placed over a
wider range of positions and yaw angles (installed into a RAX checkout as services/dexjoco/wide_layouts.py by
imprint/harness/hanoi_wide/apply_hanoi_wide.sh).

After every reset of the official environment the board is moved to a position and yaw drawn from the global numpy
RNG (seeded by the official evaluation's _set_seed, so formal layouts stay fixed), the disks of the official start
state are re-stacked on its posts, and the observation is recomputed. Success and failure checks are the official
ones: they read the posts' world positions. The privileged state tail keeps its official layout (board position,
table height); the yaw is not in it.

IMPRINT task variant bimanual_assembly_wide (added 2026-11-11, installed by imprint/harness/assembly_wide/
apply_assembly_wide.sh): the official bimanual_assembly rand_full task with the peg and the tray placed over wider
ranges of positions and yaw angles. After every official reset, peg (x, y, yaw) and tray (x, y, yaw) are drawn from
the global numpy RNG, redrawn (same stream, at most 100 times) while the lying peg's footprint comes closer than
3 cm to the tray's base square; the table height of the official draw is kept. Both free bodies are re-posed at rest,
the privileged tail's initial poses are updated, and the observation is recomputed. Success is the official check.
IMPRINT re-evaluation variants bimanual_assembly_random_60s and bimanual_assembly_wide_60s (added 2026-11-12 for
prereg/2026-11-12_ywang_rapid_assembly_handoff60.md, operator-side re-evaluation only): bimanual_assembly_random and
bimanual_assembly_wide with the env's episode cap raised from 1500 to 3000 control steps. The official step() sets
terminated at env_step >= 1500; the wrapped step keeps its own count and hands the official step an env_step that
reaches 1500 only at the 3000th step. Everything the controller sees is unchanged, including the harness's
episode_step_limit (1500, from the official task table): the first 1500 steps are those of the source task.

IMPRINT task variants bimanual_hanoi3_wide and bimanual_hanoi4_wide (added 2026-11-21, installed by
imprint/harness/hanoi_long/apply_hanoi_long.sh): bimanual_hanoi_wide with one of the official environment's own
longer start arrangements (``_HANOI_RESET_STATES`` of the env module: 3 moves = medium and small on B, large on C;
4 moves = large on A, medium and small on B) instead of the hard-coded 2-move one, and the episode cap raised so that
the moves can be made one disk at a time (``EPISODE_CAP``). The arrangement draws no random number, so the board
layouts of every seed are those of bimanual_hanoi_wide. Success and failure are the official checks (all three disks
on C; an illegal stack or a disk on the table ends the episode). Unlike the ``_60s`` variants the longer cap is the
task's own limit and is told to the controller: ``step_limit`` (the tasks.task_info hook) gives it to the harness, and
``task_config`` (the tasks.official_config hook) replaces the official prompt, which says "final two moves".

IMPRINT task variant bimanual_hanoi7_wide (added 2026-11-27, installed by the same apply_hanoi_long.sh): the full
three-disk Tower of Hanoi, 7 moves. The env module has no such arrangement, so the start comes from ``HANOI_START``
here (large, medium, small on A, large at the bottom; placed by the official reset's own stacking code, which puts the
disks of a post on top of each other in list order). Everything else as the two tasks above: no random number drawn
(same seeds, same board layouts), the official success and failure checks, its own cap told to the controller.
"""
import numpy as np

# variant task -> (official env name, official config regime)
WIDE_TASKS = {"bimanual_hanoi_wide": ("bimanual_hanoi", "rand_full"),
              "bimanual_hanoi3_wide": ("bimanual_hanoi", "rand_full"),
              "bimanual_hanoi4_wide": ("bimanual_hanoi", "rand_full"),
              "bimanual_hanoi7_wide": ("bimanual_hanoi", "rand_full"),
              "bimanual_assembly_wide": ("bimanual_assembly", "rand_full"),
              "bimanual_assembly_random_60s": ("bimanual_assembly", "rand_full"),
              "bimanual_assembly_wide_60s": ("bimanual_assembly", "rand_full")}
# variants whose layouts are re-drawn after every reset; the others keep the official draw
WIDE_DRAW = {"bimanual_hanoi_wide", "bimanual_hanoi3_wide", "bimanual_hanoi4_wide", "bimanual_hanoi7_wide",
             "bimanual_assembly_wide", "bimanual_assembly_wide_60s"}
# variants with a longer env episode cap (control steps); the official cap is 1500 for both dual-arm tasks
EPISODE_CAP = {"bimanual_assembly_random_60s": 3000, "bimanual_assembly_wide_60s": 3000,
               "bimanual_hanoi3_wide": 3000, "bimanual_hanoi4_wide": 4200, "bimanual_hanoi7_wide": 7350}
OFFICIAL_CAP = 1500
# longer Hanoi: task -> number of moves of its start arrangement (a key of HANOI_START below, else of the env module's
# _HANOI_RESET_STATES)
HANOI_MOVES = {"bimanual_hanoi3_wide": 3, "bimanual_hanoi4_wide": 4, "bimanual_hanoi7_wide": 7}
# start arrangements the env module does not have: moves -> {post: [disks, bottom to top]}
HANOI_START = {7: {"A": ["hanoi_disk_large", "hanoi_disk_medium", "hanoi_disk_small"], "B": [], "C": []}}
# variants whose longer cap is the task's own step limit, told to the controller (the _60s variants keep 1500 there)
TOLD_CAP = set(HANOI_MOVES)
_HANOI_RULES = ("Move one disk at a time, only the top disk of a peg, and never place a larger disk on a smaller "
                "one.")
PROMPT = {
    "bimanual_hanoi3_wide": (
        "Finish the three-level Tower of Hanoi in three moves: the large disk is already on the right peg, and the "
        "medium disk with the small disk on top of it is on the middle peg. Move the small disk to the left peg, the "
        "medium disk to the right peg, then the small disk to the right peg. " + _HANOI_RULES),
    "bimanual_hanoi4_wide": (
        "Finish the three-level Tower of Hanoi in four moves: the large disk is on the left peg, and the medium disk "
        "with the small disk on top of it is on the middle peg. Move the large disk to the right peg, the small disk "
        "to the left peg, the medium disk to the right peg, then the small disk to the right peg. " + _HANOI_RULES),
    "bimanual_hanoi7_wide": (
        "Solve the three-level Tower of Hanoi in seven moves: all three disks are on the left peg, the large disk at "
        "the bottom, the medium disk on it and the small disk on top. Move the small disk to the right peg, the "
        "medium disk to the middle peg, the small disk to the middle peg, the large disk to the right peg, the small "
        "disk to the left peg, the medium disk to the right peg, then the small disk to the right peg. "
        + _HANOI_RULES),
}


def step_limit(task, official=OFFICIAL_CAP):
    """The env step cap the harness tells the controller for ``task`` (tasks.task_info hook): the longer cap of a
    ``TOLD_CAP`` variant, else the official task's own."""
    return EPISODE_CAP[task] if task in TOLD_CAP else official


def task_config(task, config):
    """The official evaluation config with the variant's own prompt (tasks.official_config hook); the same object
    for every other task."""
    return {**config, "prompt": PROMPT[task]} if task in PROMPT else config


def hanoi_start(raw, moves):
    """Make the official reset use the ``moves``-move start arrangement: ``HANOI_START``'s, else the env's own (it
    draws no random number)."""
    import sys
    towers = HANOI_START.get(moves) or dict(sys.modules[type(raw).__module__]._HANOI_RESET_STATES)[moves]
    raw._sample_reset_tower_state = lambda: (moves, {post: list(disks) for post, disks in towers.items()})
# Official range: x in [-0.25, -0.20], y = 0, yaw = 0.
RANGE = {"x": (-0.32, -0.14), "y": (-0.15, 0.15), "yaw_deg": (-60.0, 60.0)}


def _quat_mul(a, b):
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return np.array([w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2])


def apply_layout(raw, x, y, yaw):
    """Move the board to (x, y) with yaw (rad) and re-stack the current towers on its posts."""
    import mujoco
    model, data = raw._model, raw._data
    towers = raw._reconstruct_tower_state()["towers"]
    z = float(model.body_pos[raw._base_body_id][2])
    model.body_pos[raw._base_body_id] = [x, y, z]
    qz = np.array([np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)])
    model.body_quat[raw._base_body_id] = qz
    raw.base_ori_pos = np.array([x, y, z])
    mujoco.mj_forward(model, data)
    top = raw._base_top_world_z()
    posts = raw._get_post_world_positions()
    for post, disks in towers.items():
        height = top
        for disk in disks:
            pos = np.r_[posts[post][:2], height + raw._disk_half_height[disk]]
            quat = _quat_mul(qz, np.asarray(raw._disk_init_quat[disk], float))
            raw._set_free_joint_pose(raw._disk_qpos_adr[disk], raw._disk_qvel_adr[disk], pos, quat)
            height += 2 * raw._disk_half_height[disk]
    mujoco.mj_forward(model, data)


# Official ranges: peg x [-0.30, -0.25], y [-0.25, -0.20], yaw +-10 deg; tray x [-0.30, -0.20], y [0.15, 0.25],
# yaw +-20 deg (the tray's collision shape is 4-fold symmetric, so +-45 deg covers every orientation).
ASSEMBLY_RANGE = {"peg_x": (-0.40, -0.16), "peg_y": (-0.36, -0.08), "peg_yaw_deg": (-60.0, 60.0),
                  "tray_x": (-0.40, -0.10), "tray_y": (0.06, 0.36), "tray_yaw_deg": (-45.0, 45.0)}
ASSEMBLY_ORDER = ("peg_x", "peg_y", "peg_yaw_deg", "tray_x", "tray_y", "tray_yaw_deg")
ASSEMBLY_MIN_CLEARANCE = 0.03
ASSEMBLY_MAX_DRAWS = 100
# Lying peg footprint: its axis points 20 deg from +x toward +y at yaw 0; collision geoms span 0.0135..0.2385 m along
# it from the body origin with a 0.025 m half-width. Tray base: 0.09 m half side.
PEG_AXIS_DEG = 20.0
PEG_SPAN = (0.0135, 0.2385)
PEG_HALF_WIDTH = 0.025
TRAY_HALF = 0.09


def assembly_clearance(v):
    """Planar gap between the lying peg's footprint and the tray's base square (negative: overlap)."""
    h = np.radians(PEG_AXIS_DEG + v["peg_yaw_deg"])
    u = np.array([np.cos(h), np.sin(h)])
    peg = np.array([v["peg_x"], v["peg_y"]])
    c = np.radians(-v["tray_yaw_deg"])
    rot = np.array([[np.cos(c), -np.sin(c)], [np.sin(c), np.cos(c)]])
    t = np.linspace(0.0, 1.0, 101)[:, None]
    pts = (peg + (PEG_SPAN[0] + t * (PEG_SPAN[1] - PEG_SPAN[0])) * u - np.array([v["tray_x"], v["tray_y"]])) @ rot.T
    q = np.abs(pts) - TRAY_HALF
    inside = np.minimum(np.max(q, axis=1), 0.0)
    return float(np.min(np.linalg.norm(np.maximum(q, 0.0), axis=1) + inside)) - PEG_HALF_WIDTH


def draw_assembly(rng=np.random):
    """Wide peg/tray draws from the global numpy RNG (or any object with ``uniform``), with redraws."""
    for _ in range(ASSEMBLY_MAX_DRAWS):
        v = {k: float(rng.uniform(*ASSEMBLY_RANGE[k])) for k in ASSEMBLY_ORDER}
        if assembly_clearance(v) >= ASSEMBLY_MIN_CLEARANCE:
            return v
    return v


def apply_assembly(raw, v):
    """Re-pose the peg and the tray of an official assembly env (after its reset) to the drawn layout."""
    import mujoco
    dh = float(raw.delta_h)
    for obj, qadr, vadr, z0, q0 in (("peg", raw._peg_qpos_adr, raw._peg_qvel_adr, raw._peg_body_z0, raw._peg_init_quat),
                                    ("tray", raw._socket_qpos_adr, raw._socket_qvel_adr, raw._socket_body_z0,
                                     raw._socket_init_quat)):
        yaw = np.deg2rad(v[f"{obj}_yaw_deg"])
        quat = _quat_mul(np.array([np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)]), np.asarray(q0, float))
        pos = np.array([v[f"{obj}_x"], v[f"{obj}_y"], z0 + dh], dtype=np.float64)
        raw._set_free_joint_pose(qadr, vadr, pos, quat)
        if obj == "peg":
            raw._peg_ori_pose = np.concatenate([pos, quat])
        else:
            raw._socket_ori_pose = np.concatenate([pos, quat])
    mujoco.mj_forward(raw._model, raw._data)


def install_cap(raw, cap):
    """Make the official step() terminate at control step ``cap`` instead of OFFICIAL_CAP (success still ends it)."""
    official_reset, official_step = raw.reset, raw.step
    raw._imprint_steps = 0  # on the env, not in a closure: a snapshot of the env's attributes (newstruct Sim) has it

    def reset(*args, **kwargs):
        raw._imprint_steps = 0
        return official_reset(*args, **kwargs)

    def step(*args, **kwargs):
        # official: env_step += 1; terminated if env_step >= OFFICIAL_CAP. Reach OFFICIAL_CAP at step `cap` only.
        raw.env_step = max(0, raw._imprint_steps - (cap - OFFICIAL_CAP))
        raw._imprint_steps += 1
        return official_step(*args, **kwargs)

    raw.reset, raw.step = reset, step


def install(raw, task):
    """Wrap the raw environment's reset for a wide-layout task (and its step for a longer-cap variant); no-op for
    every other task."""
    if task not in WIDE_TASKS or getattr(raw, "_imprint_wide", False):
        return
    if task in EPISODE_CAP:
        install_cap(raw, EPISODE_CAP[task])
    if task in HANOI_MOVES:
        hanoi_start(raw, HANOI_MOVES[task])
    if task not in WIDE_DRAW:
        raw._imprint_wide = True
        return
    official_reset = raw.reset
    if WIDE_TASKS[task][0] == "bimanual_assembly":
        def reset(*args, **kwargs):
            obs, info = official_reset(*args, **kwargs)
            v = draw_assembly()
            apply_assembly(raw, v)
            raw._imprint_layout = dict(v, table_dh=float(raw.delta_h))
            return raw._compute_observation(), info

        raw.reset = reset
        raw._imprint_wide = True
        return

    def reset(*args, **kwargs):
        # the official reset moves the board but never rotates it: undo the previous layout's yaw first
        raw._model.body_quat[raw._base_body_id] = [1.0, 0.0, 0.0, 0.0]
        obs, info = official_reset(*args, **kwargs)
        x = float(np.random.uniform(*RANGE["x"]))
        y = float(np.random.uniform(*RANGE["y"]))
        yaw = float(np.deg2rad(np.random.uniform(*RANGE["yaw_deg"])))
        apply_layout(raw, x, y, yaw)
        raw._imprint_layout = {"x": x, "y": y, "yaw_deg": float(np.degrees(yaw))}
        return raw._compute_observation(), info

    raw.reset = reset
    raw._imprint_wide = True
