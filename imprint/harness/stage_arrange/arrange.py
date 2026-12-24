"""Operator-only: the scene of a layout as it stands after the task's first k sub-goals, set by hand.

Copied into the private practice-harness copy as ``newstruct/arrange.py`` by patch_arrange.py; never part of a learner
bundle or workspace. A stored state made by ``stage --after k`` carries ``{"after": k, "variation": j}`` instead of
object poses; at every rollout from it the worker resets the layout, calls ``objects`` and hands the result to the
operator's hand (``realmode._place``): free bodies, the door angle and the stage record, then the usual settling steps.
No robot motion; both arms start at home, as after every restore.

What an operator at the table would do, per task:

``bimanual_cook_pack`` (sub-goals: 1 door open, 2 hot dog inside, 3 door closed, 4 START pressed, 5 boxed food in the
basket, 6 basket lifted):
- k >= 1 and k < 3: the door open at 57 to 72 degrees (the threshold is 45; learners' programs left 66 to 69, the
  operator reference 57);
- k >= 2: the hot dog lying inside the microwave, around the place learners' programs and the reference left it
  (x -0.16 .. -0.04, y 0.14 .. 0.23 in the world; 6 cm above its height on the table, so that it drops onto the plate),
  its yaw turned by up to 30 degrees;
- k >= 3: the door closed;
- k >= 4: the stage record says START was pressed (nothing in the scene shows it);
- k = 5: the boxed food standing in the basket, as it stands on the table, within 1 cm of the basket's middle.
The basket is never moved (its height at reset is the reference of sub-goal 6).

``bimanual_hanoi7_wide`` (7 moves of the full three-disk problem): after k = 1..6 moves the disks stand on the posts as
in the canonical state after k moves, each within 2 mm of its post's axis, turned about it by any angle.

The variation is drawn from a generator seeded by the task, the layout's own reset draws, k and the variation number:
the same (layout, k, variation) gives the same scene every time.
"""
import zlib

import numpy as np


def _rng(*key):
    return np.random.default_rng(zlib.crc32(repr(key).encode()))


def _yawed(quat_wxyz, yaw):
    c, s = np.cos(yaw / 2), np.sin(yaw / 2)
    w, x, y, z = (float(v) for v in quat_wxyz)
    q = np.array([c * w - s * z, c * x - s * y, c * y + s * x, c * z + s * w])  # (yaw about world z) * q
    return (q / np.linalg.norm(q)).tolist()


def _cook_pack(sim, after, variation):
    from .realmode import _scene
    scene = _scene(sim)  # the layout as the reset left it
    key = [round(float(v), 4) for v in (*scene["hot_dog"][:3], *scene["basket"][:2], *scene["boxed_food"][:2])]
    rng = _rng("bimanual_cook_pack", key, int(after), int(variation))
    out = {"pack_progress": [float(after)], "handle_angle": [0.0]}
    out["door_angle"] = [-float(rng.uniform(1.0, 1.25))] if 1 <= after < 3 else [0.0]
    if after >= 2:
        dog = scene["hot_dog"]
        out["hot_dog"] = [float(rng.uniform(-0.16, -0.04)), float(rng.uniform(0.14, 0.23)), float(dog[2]) + 0.06,
                          *_yawed(dog[3:7], float(rng.uniform(-np.pi / 6, np.pi / 6)))]
    if after >= 5:
        box, basket = scene["boxed_food"], scene["basket"]
        out["boxed_food"] = [float(basket[0]) - 0.002 + float(rng.uniform(-0.01, 0.01)),
                             float(basket[1]) - 0.012 + float(rng.uniform(-0.01, 0.01)),
                             float(basket[2]) - 0.026, *[float(v) for v in box[3:7]]]
    return out


def _hanoi(task):
    def make(sim, after, variation):
        """The towers of the canonical state after ``after`` moves (judge.plan), every disk set down on its post
        within 2 mm of the axis (the official assignment tolerance is larger), 2 mm above where it will lie, turned
        about the post by any angle. Poses relative to the base, as ``realmode._place`` composes them."""
        from . import judge
        from .realmode import _relative, _scene
        raw = sim.raw
        scene = _scene(sim)
        base = scene["hanoi_base"]
        posts, top = raw._get_post_world_positions(), float(raw._base_top_world_z())
        towers = judge.plan(task)[1][after]
        rng = _rng(task, [round(float(v), 4) for v in base], int(after), int(variation))
        long = {n.rsplit("_", 1)[-1]: n for n in raw._disk_names}
        out = {}
        for post, disks in towers.items():
            height = top
            for short in disks:
                name = long[short]
                half = float(raw._disk_half_height[name])
                off = rng.uniform(-0.002, 0.002, 2)
                world = [float(posts[post][0] + off[0]), float(posts[post][1] + off[1]), height + half + 0.002,
                         *_yawed(scene[name][3:7], float(rng.uniform(-np.pi, np.pi)))]
                out[name] = _relative(base, world)
                height += 2.0 * half
        return out
    return make


TOP = {"bimanual_cook_pack": 5, "bimanual_hanoi7_wide": 6}
MAKERS = {"bimanual_cook_pack": _cook_pack, "bimanual_hanoi7_wide": _hanoi("bimanual_hanoi7_wide")}  # TOP: the largest k the operator can arrange (its line is read as JSON by the skill builder)


def supports(task):
    return task in MAKERS


def largest(task):
    return TOP[task]


def steady(sim, session, addresses, rounds=24, steps=5):
    """The operator's hand keeps the objects still until they lie: every few steps the free bodies' velocities are
    taken out (a hot dog set down on the microwave floor otherwise rocks for many seconds). Not episode steps."""
    from .sim import hold_row
    d = sim.raw._data
    row = hold_row(sim.state())
    for _ in range(rounds):
        for _ in range(steps):
            session.env.step(row)
        for _, v in addresses.values():
            d.qvel[v:v + 6] = 0.0


def objects(task, sim, spec):
    """The object poses (as ``realmode._place`` takes them) of the scene after ``spec['after']`` sub-goals."""
    maker, top = MAKERS[task], TOP[task]
    after = int(spec["after"])
    if not 1 <= after <= top:
        raise ValueError(f"the operator can arrange the scene after 1..{top} sub-goals of {task} (got {after})")
    return maker(sim, after, int(spec.get("variation") or 0))
