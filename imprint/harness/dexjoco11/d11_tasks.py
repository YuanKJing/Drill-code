"""Operator-only: the table of OFFICIAL DexJoCo tasks (regime rand_obj) the private practice-harness copy serves.

Copied by retarget.py into the private copy as ``newstruct/d11_tasks.py`` (next to ``d11.py``, the generic code every
rewritten call site delegates to). Never part of a learner bundle or workspace; the only texts of this file a learner
reads are ``Spec.goals``, ``Spec.rest_words``, ``Spec.failure_words`` and ``Spec.scenes``: plain words, no simulator
numbers of a layout, and nothing about the official success or failure test beyond what RAX's own TASK.md of the
task says (its instruction; "the episode ends ... on success, or on a failure condition").

A further task is ONE ENTRY of ``SPECS`` plus ONE FUNCTION ``flags(raw)``:

    SPECS["<official name>"] = Spec(
        task="<official name>",            # = the official env name; the regime is always rand_obj
        module="<env module in dexjoco.sim.envs>",
        cap=<agent-visible step limit: the env's own cap minus RAX's pre-roll>,
        goals=("<sub-goal 1 in plain words>", ..., "<the last sub-goal = the official success>"),
        flags=<function(raw) -> one bool per sub-goal EXCEPT the last: does it hold now>,
        free={"<name>": ("<body>", "<free joint>")},                     # stored / restored / rest-tested bodies
        hinges={"<scene key>": ("<joint>", "<word for the rest test>")}, # scalar joints stored / restored / rest-tested
        touch_joints={"<word>": "<joint>"},  # a hand on any body below this joint's body is "not at rest"
        touch_geoms={"<word>": "<geom>"},    # a hand on this geom is "not at rest"
        env_latched=("<raw attribute>", ...),# the env's own latched quantities a stored scene must carry
        failure=<function(info, raw) -> reason | None>,   # the official failure end (ends the practice episode too)
        subtree=("<free body name>", ...), store=<function(raw)>, load=<function(raw, value)>, preroll=<steps>,
        arrange=<function(sim, after, variation) -> objects>, top=<largest k the operator can arrange>, scenes="...")

Rules every ``flags`` function keeps (survey item 12): it only READS ``raw._data`` / ``raw._model`` and calls only env
helpers without side effects. It never calls ``_compute_success*`` (several increment counters; assembly's
``_compute_success()`` raises). The LAST sub-goal of every task is the official success exactly as the env's own
``step()`` reported it (``info["succeed"]``), read by ``d11.advance`` after each step; ``flags`` does not judge it.

``dual_arm`` / ``palms`` are per task so that the six single-arm tasks need no change here (their other needs are
listed in README.md, "What the next tasks need").
"""
from __future__ import annotations

import zlib

try:
    import numpy as np
except ImportError:  # retarget.py and prepare_root.py read the table with a plain python3 (names, caps, texts)
    np = None


class Spec:
    def __init__(self, *, task, module, cap, goals, flags, free, hinges=None, touch_joints=None, touch_geoms=None,
                 env_latched=(), failure=None, rest_limits=None, arrange=None, top=0, scenes="", rest_words="",
                 failure_words="", dual_arm=True, palms=None, subtree=(), store=None, load=None, preroll=0,
                 rest_note="", stable=False, base_camera=None):
        self.task, self.env_name, self.module, self.cap = task, task, module, int(cap)
        # second batch (optional; a task that does not set them behaves as before):
        # subtree: free bodies whose child bodies (a handle, temples, buttons) are part of the object for "touched";
        # store / load: latched state that is not a plain env attribute (store(raw) -> JSON value; load(raw, value)
        #   puts it back, after the plain ``env_latched`` attributes, and may call the env's own visual setters);
        # preroll: steps RAX runs after every reset before the agent acts (they count toward the env's own cap;
        #   ``cap`` is the agent-visible limit); rest_note: one learner-visible sentence about rest boundaries.
        self.subtree, self.store, self.load, self.preroll, self.rest_note = tuple(subtree), store, load, int(preroll), rest_note
        # stable: the judge's conditions of sub-goals 1..k must still hold in the operator's arranged scene after k (test 4)
        self.stable = bool(stable)
        # the task's base (scene) camera in RAX's rand_obj config: ego for the dual-arm tasks, front or ego_right for one arm
        self.base_camera = base_camera or ("ego" if dual_arm else "front")
        self.goals, self.n_goals, self.flags = tuple(goals), len(goals), flags
        self.free, self.hinges = dict(free), dict(hinges or {})
        self.touch_joints, self.touch_geoms = dict(touch_joints or {}), dict(touch_geoms or {})
        self.env_latched, self.failure, self.rest_limits = tuple(env_latched), failure, rest_limits
        self.arrange, self.top, self.scenes = arrange, int(top), scenes
        self.rest_words, self.failure_words = rest_words, failure_words
        self.dual_arm = bool(dual_arm)
        self.palms = dict(palms or ({"right": "allegro_palm_right", "left": "allegro_palm_left"} if dual_arm
                                    else {"right": "allegro_palm"}))
        assert self.n_goals >= 1 and (arrange is None) == (self.top == 0) and 0 <= self.top < self.n_goals, task
        assert bool(failure) == bool(failure_words), task


def _rng(*key):
    return np.random.default_rng(zlib.crc32(repr(key).encode()))


def _yawed(quat_wxyz, yaw):
    c, s = np.cos(yaw / 2), np.sin(yaw / 2)
    w, x, y, z = (float(v) for v in quat_wxyz)
    q = np.array([c * w - s * z, c * x - s * y, c * y + s * x, c * z + s * w])  # (yaw about world z) * q
    return (q / np.linalg.norm(q)).tolist()


# ---------------------------------------------------------------------------- bimanual_microwave_cook
# Sub-goals 1-4 = stages 1-4 of the custom cook-and-pack task (harness/cook_pack/task.py, env.py), same thresholds.
DOOR_OPEN = 0.785     # sub-goal 1: hinge angle <= -DOOR_OPEN (45 degrees; the hinge runs 0 .. -1.6 rad)
DOOR_CLOSED = 1e-2    # |hinge angle| below this, rad: the official value (official env, _compute_success)
INSIDE_MARGIN = 0.01  # m around the interior box int_p0..int_pz: the official value (hot_dog_inside_microwave)


def _microwave_flags(raw):
    angle = float(raw._data.joint("microjoint").qpos[0])
    inside = bool(raw.hot_dog_inside_microwave(margin=INSIDE_MARGIN))   # reads a sensor and site positions only
    return (angle <= -DOOR_OPEN, inside, inside and abs(angle) < DOOR_CLOSED)


def _microwave_rest_limits(raw, name):
    """A hot dog lying on the microwave floor never gets below the usual limits in this simulator: it jitters in place
    at 0.01-0.03 m/s and up to 1.3 rad/s with no net displacement (stage_arrange/patch_arrange.py ``REST``, probe of
    2026-12-13). Inside the microwave the limits are 0.05 m/s and 3 rad/s, as there."""
    if name == "hot_dog" and bool(raw.hot_dog_inside_microwave(margin=INSIDE_MARGIN)):
        return 0.05, 3.0
    return None


def _microwave_arrange(sim, after, variation):
    """The cook-and-pack maker's microwave part (stage_arrange/arrange.py ``_cook_pack``), same ranges and the same
    order of draws: 1 <= k < 3 the door open at 57 to 72 degrees; k >= 2 the hot dog lying inside (x -0.16 .. -0.04,
    y 0.14 .. 0.23 in the world, 6 cm above its height on the table so that it drops onto the plate, yaw turned by up
    to 30 degrees); k >= 3 the door closed. The official scene's microwave stands where the custom task's does."""
    from . import d11
    scene = d11.scene(sim)  # the layout as the reset left it
    dog = scene["hot_dog"]
    rng = _rng("bimanual_microwave_cook", [round(float(v), 4) for v in dog[:3]], int(after), int(variation))
    out = {"d11_state": {"progress": int(after)}}
    out["door_angle"] = [-float(rng.uniform(1.0, 1.25))] if 1 <= after < 3 else [0.0]
    if after >= 2:
        out["hot_dog"] = [float(rng.uniform(-0.16, -0.04)), float(rng.uniform(0.14, 0.23)), float(dog[2]) + 0.06,
                          *_yawed(dog[3:7], float(rng.uniform(-np.pi / 6, np.pi / 6)))]
    return out


# ---------------------------------------------------------------------------- bimanual_hanoi
HANOI_START_AS = "bimanual_hanoi_wide"  # judge.START entry with the official start: small on A, medium on B, large on C


def _hanoi_progress(raw):
    """The harness's own hanoi judgement (judge.truth / judge.progress of the wide tasks, same calls): the env's
    assignment of disks to posts, the largest xy / height error of the stacked disks against the env's tolerances,
    and the canonical state the towers equal. None at no canonical state. Reads only."""
    from . import judge
    st = raw._reconstruct_tower_state()
    xy = z = 0.0
    for post, disks in st["towers"].items():
        a, b = raw._tower_geometry_errors(disks, post, st["disk_positions"], st["post_positions"], st["base_top_z"])
        xy, z = max(xy, a), max(z, b)
    if xy > float(raw._post_assignment_tol) or z > float(raw._placement_height_tol):
        return None, st
    towers = {p: [d.rsplit("_", 1)[-1] for d in v] for p, v in st["towers"].items()}
    states = judge.plan(HANOI_START_AS)[1]
    for k in range(len(states) - 1, -1, -1):
        if towers == states[k]:
            return k, st
    return None, st


def _hanoi_flags(raw):
    """Sub-goal 1: the towers are those after the first canonical move or later (medium on the large disk on C, within
    the official tolerances), every disk still by the env's own threshold, and no hand on the medium disk."""
    k, st = _hanoi_progress(raw)
    if k is None or k < 1 or not all(bool(v) for v in st["disk_static"].values()):
        return (False,)
    return (not raw._d11.hands_on(raw, "hanoi_disk_medium"),)


def _hanoi_failure(info, raw=None):
    return (str(info.get("illegal_reason") or "illegal_state")) if info.get("illegal_state") else None


def _hanoi_arrange(sim, after, variation):
    """The towers of the canonical state after ``after`` moves, made as an operator would make them from the layout's
    reset: ONLY the disks that those moves moved are set down (for the official task and k = 1: the medium disk, on the
    large one on C), each within 2 mm of its post's axis, 2 mm above where it will lie, turned about the post by any
    angle (stage_arrange/arrange.py ``_hanoi``, same numbers). Every other disk stays exactly where the official reset
    put it, with the reset's orientation: the disks are square frames, the official reset never turns them, and a
    real first move leaves them untouched (the three experts leave the small and the large disk within 0.2 mm and
    0.0 degrees, and turn the medium one by 4 to 94 degrees). World poses (the official board does not turn)."""
    from . import d11, judge
    raw = sim.raw
    scene = d11.scene(sim)
    posts, top = raw._get_post_world_positions(), float(raw._base_top_world_z())
    base = np.asarray(raw._data.body("hanoi_base").xpos, float)
    states = judge.plan(HANOI_START_AS)[1]
    towers, start = states[int(after)], states[0]
    rng = _rng("bimanual_hanoi", [round(float(v), 4) for v in base], int(after), int(variation))
    long = {n.rsplit("_", 1)[-1]: n for n in raw._disk_names}
    out = {"d11_state": {"progress": int(after)}}
    for post, disks in towers.items():
        height = top
        for index, short in enumerate(disks):
            name = long[short]
            half = float(raw._disk_half_height[name])
            if start[post][index:index + 1] != [short]:   # this disk was moved by the first ``after`` moves
                off = rng.uniform(-0.002, 0.002, 2)
                out[name] = [float(posts[post][0] + off[0]), float(posts[post][1] + off[1]), height + half + 0.002,
                             *_yawed(scene[name][3:7], float(rng.uniform(-np.pi, np.pi)))]
            height += 2.0 * half
    assert len(out) > 1, "no disk to move"
    return out


# ---------------------------------------------------------------------------- bimanual_unlock_ipad
# The env latches the unlock sequence itself: ``_unlock_index`` counts the correct digits pressed so far (a rising
# edge of a fingertip contact with a button geom), a wrong digit sets ``_unlock_failed`` (the official failure end).
# Sub-goals 1 and 2 = that count (a plain read); sub-goal 3 = the official success (screen unlocked for 10 steps,
# after the env's own unlock animation of 12 + 18 steps).
IPAD_LATCHED = ("_unlock_index", "_unlock_failed", "_buttons_hidden", "_screen_unlocked", "_unlock_pending",
                "_unlock_delay_count", "_unlock_transition_step", "_success_trigger_count")
IPAD_BUTTONS = tuple(f"btn{d}_cyl" for d in range(10))


def _ipad_flags(raw):
    done = int(raw._unlock_index)
    return (done >= 1, done >= 2)


def _ipad_failure(info, raw=None):
    return "wrong_digit" if raw is not None and bool(raw._unlock_failed) else None


def _ipad_store(raw):
    return {"pressed_last": sorted(int(g) for g in raw._pressed_last),
            "unlock_final_pressed": sorted(int(g) for g in raw._unlock_final_pressed)}


def _ipad_arrange(sim, after, variation):
    """After k correct digits nothing in the scene has changed when no hand holds the iPad: it stands on its stand as
    the reset put it (a scripted fingertip press on the standing iPad leaves it within 4 mm and 2 degrees and at
    rest: test 4c). The operator sets the env's own count of entered digits; every variation is the same scene."""
    return {"d11_state": {"progress": int(after), "env": {"_unlock_index": int(after)}}}


def _ipad_load(raw, value):
    """The two sets, then the visuals that belong to the restored record (the env's own setters: materials and
    colours of the model only)."""
    raw._pressed_last = set(int(g) for g in value["pressed_last"])
    raw._unlock_final_pressed = set(int(g) for g in value["unlock_final_pressed"])
    raw._set_button_materials(set(raw._unlock_final_pressed) if raw._unlock_pending else set())
    if raw._screen_unlocked:
        raw._set_screen_unlocked()
        raw._hide_buttons()
    elif not raw._unlock_pending:
        raw._set_screen_locked()
        raw._show_buttons()
        raw._buttons_hidden = False


# ---------------------------------------------------------------------------- pick_bucket
def _bucket_inside(raw):
    """The official inside test (panda_pick_bucket_env._compute_success, first half): the box's position sensor inside
    the axis-aligned box around the bucket's eight reference sites. Reads only."""
    cache = raw._d11.cache
    if "sites" not in cache:
        cache["sites"] = [int(raw._model.site(f"bucket_ref_{i}").id) for i in range(8)]
    d = raw._data
    box = np.array(d.sensor("boxed_food_0_pos").data, dtype=float)
    corners = np.array(d.site_xpos[cache["sites"]], dtype=float)
    return bool(np.all(box >= corners.min(axis=0)) and np.all(box <= corners.max(axis=0)))


def _bucket_flags(raw):
    return (_bucket_inside(raw) and not raw._d11.hands_on(raw, "boxed_food"),)


def _bucket_store(raw):
    return {"bucket_bottom_z0": np.asarray(raw._bucket_bottom_z0, float).tolist()}   # the lift's reference, set at reset


def _bucket_load(raw, value):
    raw._bucket_bottom_z0 = np.asarray(value["bucket_bottom_z0"], dtype=float)


def _bucket_arrange(sim, after, variation):
    """The boxed food standing in the bucket as it stands on the table (its reset orientation), within 1 cm of the
    middle of the bucket's reference box, set down from 1 cm above the floor of that box (the cook-and-pack maker's
    scene for its stage 5, made from this scene's own sites). The bucket is not moved: its height at reset is the
    reference of the lift."""
    from . import d11
    raw = sim.raw
    m, d = raw._model, raw._data
    scene = d11.scene(sim)
    box = scene["boxed_food"]
    rng = _rng("pick_bucket", [round(float(v), 4) for v in (*box[:3], *scene["bucket"][:2])], int(after), int(variation))
    sites = np.array(d.site_xpos[[int(m.site(f"bucket_ref_{i}").id) for i in range(8)]], dtype=float)
    body = int(m.body("boxed_food_0").id)
    lowest = min(float(d.geom_xpos[g][2] - np.abs(d.geom_xmat[g].reshape(3, 3)[2] * m.geom_size[g]).sum())
                 for g in range(m.ngeom) if int(m.geom_bodyid[g]) == body and m.geom_contype[g])
    stand = float(box[2]) - lowest                      # the box centre's height over what it stands on
    middle = sites.mean(axis=0)
    return {"d11_state": {"progress": int(after)},
            "boxed_food": [float(middle[0] + rng.uniform(-0.01, 0.01)), float(middle[1] + rng.uniform(-0.01, 0.01)),
                           float(sites[:, 2].min()) + stand + 0.01, *[float(v) for v in box[3:7]]]}


# ---------------------------------------------------------------------------- click_mouse
def _mouse_store(raw):
    return {"display_blue": bool(raw._display_blue)}


def _mouse_load(raw, value):
    """The monitor's colour goes with the flag (the env's own two setters: one material colour of the model)."""
    if value["display_blue"]:
        raw._set_display_blue()
    else:
        raw._restore_display_color()


def _mouse_rest_limits(raw, name):
    """Mouse and monitor never get below the usual limits in this simulator while nothing touches them: on 40 reset
    layouts (after RAX's pre-roll) the mouse jitters in place at up to 0.019 m/s and 1.03 rad/s (58 % of the steps
    over 0.01 m/s / 0.2 rad/s; 0.2 mm of displacement in 280 steps), the monitor at up to 0.021 m/s and 0.12 rad/s
    (26 % of the steps; 3 mm in 280 steps) (probe of 2026-12-15). As for the hot dog on the microwave floor the
    operator says they lie there: limits 0.04 m/s for both, 2 rad/s for the mouse, 0.3 rad/s for the monitor."""
    return {"mouse": (0.04, 2.0), "monitor": (0.04, 0.3)}.get(name)


def _mouse_arrange(sim, after, variation):
    """The mouse lying on the mouse pad: within 5 cm of the pad's middle (the experts leave it 1 to 12 cm from it; the
    pad's radius is 15 cm), at its own height, turned by up to 15 degrees from its reset heading."""
    from . import d11
    raw = sim.raw
    scene = d11.scene(sim)
    mouse = scene["mouse"]
    pad = np.asarray(raw._data.geom_xpos[raw._mousepad_geom_id], float)
    rng = _rng("click_mouse", [round(float(v), 4) for v in mouse[:3]], int(after), int(variation))
    return {"d11_state": {"progress": int(after)},
            "mouse": [float(pad[0] + rng.uniform(-0.05, 0.05)), float(pad[1] + rng.uniform(-0.05, 0.05)), float(mouse[2]) + 0.002,
                      *_yawed(mouse[3:7], float(rng.uniform(-np.pi / 12, np.pi / 12)))]}


# ---------------------------------------------------------------------------- fold_glasses
GLASSES_FOLDED = 1.1   # rad: the official threshold of both temple hinges (panda_fold_glasses_env._compute_success)


def _glasses_flags(raw):
    """Sub-goal 1: BOTH temple hinges past the official threshold. One folded temple is not a sub-goal: with one
    temple folded the glasses do not come to rest in this simulator (they creep at 0.008-0.018 m/s and 0.18-0.36
    rad/s, about 7 mm in 12 s; probe of 2026-12-15), so no rest boundary can stand between the two temples; with both
    folded they lie perfectly still."""
    d = raw._data
    return (all(float(d.joint(j).qpos[0]) > GLASSES_FOLDED for j in ("glass_joint_0", "glass_joint_1")),)


def _glasses_rest_limits(raw, name):
    """The glasses lying on the table untouched never get below the usual limits in this simulator: on 40 reset
    layouts they jitter in place at up to 0.015 m/s and 0.27 rad/s (7 % of the steps over 0.01 m/s / 0.2 rad/s) with
    0.04 mm of displacement in 280 steps (probe of 2026-12-15). As for the hot dog on the microwave floor
    (stage_arrange ``REST``) the operator says they lie there: limits 0.03 m/s and 0.6 rad/s for the glasses."""
    return (0.03, 0.6) if name == "glasses" else None


def _glasses_arrange(sim, after, variation):
    """Both temples folded by hand (hinges at 1.33-1.37 and 1.25-1.28 rad; the experts leave 1.24-1.38 and 1.29; the
    joints end at 1.38 and 1.29), the glasses left where the reset put them: they settle on their folded temples
    under the operator's steadying hand, a few centimetres from the reset place."""
    from . import d11
    scene = d11.scene(sim)
    rng = _rng("fold_glasses", [round(float(v), 4) for v in scene["glasses"][:3]], int(after), int(variation))
    return {"d11_state": {"progress": int(after)},
            "temple_0": [float(rng.uniform(1.33, 1.37))], "temple_1": [float(rng.uniform(1.25, 1.28))]}


# ---------------------------------------------------------------------------- water_plant
def _plant_inside(raw):
    """The official region test (panda_water_plant_env._compute_success): the nozzle site within 20 cm (radius and
    half height) of the plant body. Reads only."""
    d = raw._data
    dx, dy, dz = np.asarray(d.site_xpos[int(raw._model.site("ref_point").id)], float) - np.asarray(d.body("plant").xpos, float)
    return bool(dx * dx + dy * dy <= 0.2 * 0.2 and -0.2 <= dz <= 0.2)


def _plant_failure(info, raw=None):
    """The official failure end: the trigger pulled while the nozzle is outside the region (the env's own two
    quantities after the step; ``info`` does not carry it)."""
    return "trigger_pulled_outside" if raw is not None and bool(raw._trigger_pulled) and not _plant_inside(raw) else None


# ---------------------------------------------------------------------------- hammer_nail
HAMMER_LIFT = 0.05   # m above where the reset laid the hammer: the operator's own milestone


def _nail_store(raw):
    return {"nail_depth": float(raw._nail_depth), "nail_mocap_pos": np.asarray(raw._data.mocap_pos[raw._nail_mocap_id], float).tolist()}


def _nail_load(raw, value):
    """The nail is a mocap body the env lowers as it counts hits: depth and position go together."""
    raw._nail_depth = float(value["nail_depth"])
    raw._data.mocap_pos[raw._nail_mocap_id] = np.asarray(value["nail_mocap_pos"], float)
    raw._data.mocap_quat[raw._nail_mocap_id] = raw._nail_init_quat


# ---------------------------------------------------------------------------- pinch_tongs
def _tongs_flags(raw):
    """Lifted as the official test reads it (the tongs' position sensor at or above the env's lift height), then the
    env's own count of open-close motions (a plain read)."""
    lifted = float(raw._data.sensor("tongs_pos").data[2]) >= float(raw._lift_z)
    count = int(raw._pinch_count)
    return (lifted, count >= 1, count >= 2)


# ---------------------------------------------------------------------------- the table
SPECS = {
    "bimanual_microwave_cook": Spec(
        task="bimanual_microwave_cook", module="panda_bimanual_microwave_cook_env", cap=1100,
        goals=("the microwave door is open by at least 45 degrees",
               "the food is inside the microwave",
               "the door is closed with the food inside",
               "the start button is pressed with the food inside and the door closed (the task's success)"),
        flags=_microwave_flags,
        free={"hot_dog": ("hot_dog", "hot_dog_free")},
        hinges={"door_angle": ("microjoint", "door")},
        touch_joints={"door": "microjoint"}, touch_geoms={"button": "start_button"},
        rest_limits=_microwave_rest_limits, rest_words="the door and the start button included",
        arrange=_microwave_arrange, top=3,
        scenes="After sub-goals 1 and 2 the door stands open at 57 to 72 degrees, afterwards it is closed; from "
               "sub-goal 2 on the food lies somewhere on the microwave floor."),
    "bimanual_hanoi": Spec(
        task="bimanual_hanoi", module="panda_bimanual_hanoi_env", cap=1500,
        goals=("the medium disk lies on the large disk on the right peg, let go of",
               "the small disk lies on top of it: all three disks stacked on the right peg (the task's success)"),
        flags=_hanoi_flags,
        free={n: (n, n + "_joint") for n in ("hanoi_disk_large", "hanoi_disk_medium", "hanoi_disk_small")},
        env_latched=("_success_trigger_count", "_illegal_trigger_count", "_illegal_trigger_reason"),
        failure=_hanoi_failure,
        # RAX's TASK.md (task_rules public) says only that an episode ends "on a failure condition": no more is said here
        failure_words="a failure condition of the task (TASK.md)",
        arrange=_hanoi_arrange, top=1,
        scenes="After sub-goal 1 the medium disk lies on the large disk on the right peg, centred on the peg and turned "
               "about it by any angle; the other two disks are where the reset of the layout put them."),
    "bimanual_assembly": Spec(
        task="bimanual_assembly", module="panda_bimanual_assembly_env", cap=1500,
        goals=("the peg is inserted into the tray's hole (the task's success)",),
        flags=lambda raw: (),
        free={"peg": ("industreal_round_peg_8mm", "industreal_round_peg_8mm_joint"),
              "tray": ("industreal_tray_insert_round_peg_8mm", "industreal_tray_insert_round_peg_8mm_joint")},
        env_latched=("_success_counter", "_success_started")),
    "bimanual_unlock_ipad": Spec(
        task="bimanual_unlock_ipad", module="panda_bimanual_unlock_ipad_env", cap=1200,
        goals=("the first digit of the password is entered",
               "the second digit is entered",
               "the third digit is entered and the device is unlocked (the task's success)"),
        flags=_ipad_flags,
        free={"ipad": ("ipad_body", "ipad_freejoint")}, subtree=("ipad",),
        env_latched=IPAD_LATCHED, store=_ipad_store, load=_ipad_load,
        failure=_ipad_failure, failure_words="a failure condition of the task (TASK.md)",
        arrange=_ipad_arrange, top=2,
        scenes="After sub-goals 1 and 2 the iPad stands on its stand as at the start of an episode, with no hand "
               "holding it; the digits entered so far count."),
    "bimanual_photograph": Spec(
        task="bimanual_photograph", module="panda_bimanual_photograph_env", cap=1000,
        goals=("the photograph is taken as the instruction asks (the task's success)",),
        flags=lambda raw: (),
        free={"camera": ("link_19", "camera_root")}, subtree=("camera",),
        env_latched=("_latest_shutter_pressed",)),
    # ---- single arm: one Panda with one (right) Allegro hand; 23-value state, 22-value rows (single_arm.py)
    "pick_bucket": Spec(
        task="pick_bucket", module="panda_pick_bucket_env", cap=1200, dual_arm=False,
        goals=("the boxed food is inside the bucket and the hand has let go of it",
               "the bucket is lifted with the boxed food inside (the task's success)"),
        flags=_bucket_flags,
        free={"boxed_food": ("boxed_food_0", "boxed_food_0_freejoint"), "bucket": ("bucket", "bucket_root")},
        hinges={"handle_angle": ("bucket_joint_0", "bucket handle")}, touch_joints={"bucket handle": "bucket_joint_0"},
        store=_bucket_store, load=_bucket_load, rest_words="the bucket and its handle included",
        arrange=_bucket_arrange, top=1, stable=True,
        scenes="After sub-goal 1 the boxed food stands in the bucket, near its middle; the bucket is where the reset "
               "of the layout put it."),
    "click_mouse": Spec(
        task="click_mouse", module="panda_click_mouse_env", cap=1170, preroll=30, dual_arm=False, base_camera="ego_right",
        goals=("the mouse lies on the mouse pad",
               "the left mouse button is clicked with the mouse on the pad (the task's success)"),
        flags=lambda raw: (bool(raw._mouse_in_mousepad()),),   # reads positions only
        free={"mouse": ("link_3", "mouse_root"), "monitor": ("display_link_1", "display_root")}, subtree=("mouse", "monitor"),
        hinges={"left_button": ("mouse_joint_0", "left mouse button"), "right_button": ("mouse_joint_1", "right mouse button")},
        env_latched=("_mouse_joint0_init", "_success_trigger_count"), store=_mouse_store, load=_mouse_load,
        rest_words="the mouse buttons and the monitor included", rest_limits=_mouse_rest_limits,
        arrange=_mouse_arrange, top=1, stable=True,
        scenes="After sub-goal 1 the mouse lies on the mouse pad, within 5 cm of its middle and turned by up to 15 "
               "degrees."),
    "fold_glasses": Spec(
        task="fold_glasses", module="panda_fold_glasses_env", cap=1200, dual_arm=False,
        goals=("both temples of the glasses are folded",
               "the folded glasses lie in the case (the task's success)"),
        flags=_glasses_flags,
        free={"glasses": ("glass", "glass_root")}, subtree=("glasses",),
        hinges={"temple_0": ("glass_joint_0", "a temple"), "temple_1": ("glass_joint_1", "a temple")},
        env_latched=("_success_trigger_count",), rest_words="the temples of the glasses included", rest_limits=_glasses_rest_limits,
        arrange=_glasses_arrange, top=1, stable=True,
        scenes="After sub-goal 1 the glasses lie on the table close to where the reset of the layout put them, both "
               "temples folded."),
    "water_plant": Spec(
        task="water_plant", module="panda_water_plant_env", cap=1000, dual_arm=False,
        goals=("the watering can's nozzle is at the plant",
               "water is applied to the plant (the task's success)"),
        flags=lambda raw: (_plant_inside(raw),),
        free={"watering_can": ("link_2", "spray_root")}, subtree=("watering_can",),
        hinges={"trigger_angle": ("joint_0", "trigger")},
        env_latched=("_trigger_pulled", "_success_counter", "_cone_alpha_counter"),
        failure=_plant_failure, failure_words="a failure condition of the task (TASK.md)"),
    "hammer_nail": Spec(
        task="hammer_nail", module="panda_hammer_nail_env", cap=1000, dual_arm=False,
        goals=("the hammer is lifted at least 5 cm off the table",
               "the nail is driven into the board (the task's success)"),
        flags=lambda raw: (float(raw._data.body("hammer_body").xpos[2]) - float(raw.hammer_ori_pose[2]) >= HAMMER_LIFT,),
        free={"hammer": ("hammer_body", "hammer_joint")}, store=_nail_store, load=_nail_load),
    "pinch_tongs": Spec(
        task="pinch_tongs", module="panda_pinch_tongs_env", cap=1000, dual_arm=False,
        goals=("the tongs are picked up and held well clear of the table",
               "one open-close motion is done",
               "two open-close motions are done",
               "three open-close motions are done with the tongs still held up (the task's success)"),
        flags=_tongs_flags,
        free={"tongs": ("link_1", "tongs_root")}, subtree=("tongs",), hinges={"tongs_angle": ("joint_0", "tongs")},
        env_latched=("_pinch_count", "_pinch_in_progress", "_success_counter", "_success_started")),
}
NAMES = tuple(SPECS)
TOP = {t: s.top for t, s in SPECS.items() if s.top}


def goal_list(task):
    """The learner-visible list of a task's sub-goals: "(1) ...; (2) ...". """
    return "; ".join(f"({i}) {g}" for i, g in enumerate(SPECS[task].goals, 1))
