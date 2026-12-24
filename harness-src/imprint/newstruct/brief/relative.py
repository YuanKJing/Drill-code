"""Object poses at key moments without object state, and the hands' motion in object frames (DESIGN.md, step 1).

Everything here comes from the hand: flange poses (state[0:46]), fingertip points (Allegro FK of the measured
joints) and the events of events.py. No object state, no simulator. Nothing here knows a task: which hand moves which
object, the objects' yaw symmetry and where each object goes are the caller's (``object_specs``); with nothing given,
each grasping hand gets one generic object ``<side>_object``.

- Rest pose of a grasped object (``grasp``): at the grasp step (``grasp_step``: lift-off, or the end of the finger
  closing if the lift began first) the object still rests where it was and sits between the fingertips. Position =
  *grasp point*: midpoint of the thumb tip and the mean of the fingertips in contact (where the fingers are, not
  necessarily the object's centre). Yaw = heading of the squeeze axis (thumb -> fingers) plus the object's
  ``yaw_offset_deg``, wrapped to its ``symmetry_deg`` (360 = no symmetry). A resting object keeps this pose until
  it is grasped.
- While held (``track``): an object can turn in the grip, but the grasp point stays between the fingertips. ``pos``
  is the fingertip grasp point at every step (the default); ``rigid_pos`` / ``rigid_R`` carry the rest pose with the
  flange (the only source of a held object's orientation; it ignores any turning in the grip).
- Release pose (``release``): the grasp point at the release onset; yaw (and, for ``symmetry_deg`` 180, the axis)
  carried by the flange.
- Frame of an object at step t (``object_frame``): its rest frame before its grasp step, the tracked frame (grasp
  point, flange-carried yaw) while held, its release frame afterwards.
- Target of an object (``target``): ``release`` (default) = the object's own release frame, i.e. the carry and the
  place described relative to where the object was let go; ``<other object>`` = that object's frame at each step
  (it moves with the other hand while that hand holds it); ``none``.
- Trajectories (``trajectories``): per hand, the flange in its object's rest frame up to the grasp step, then the
  grasp point in the target frame up to the release, every TRAJ_STRIDE steps.

Object frames: origin at the grasp point, z up (world), x along the yaw above. Positions in metres, angles in
radians unless a key ends in _deg.
"""
from __future__ import annotations

import numpy as np

from .demo import FINGERS, SIDES, Demo, wrap

TRAJ_STRIDE = 5


def object_specs(hand_objects: dict | None = None, symmetry: dict | None = None, yaw_offset: dict | None = None,
                 targets: dict | None = None) -> dict:
    """{name: {hand, symmetry_deg, yaw_offset_deg, target}} from what the caller knows (task text, images):
    ``hand_objects`` {side: name}; per name ``symmetry`` (deg, default 360), ``yaw_offset`` (deg from the squeeze
    heading to the object's x axis, default 0) and ``target`` ('release', 'none' or another object's name).
    Hands not named get ``<side>_object``."""
    hand_objects = dict(hand_objects or {})
    specs = {}
    for side in SIDES:
        name = hand_objects.get(side) or f"{side}_object"
        specs[name] = dict(hand=side, symmetry_deg=float((symmetry or {}).get(name, 360.0)),
                           yaw_offset_deg=float((yaw_offset or {}).get(name, 0.0)),
                           target=(targets or {}).get(name, "release"))
    for what, table in (("symmetry", symmetry), ("yaw offset", yaw_offset), ("target", targets)):
        unknown = set(table or {}) - set(specs)
        if unknown:
            raise ValueError(f"{what} for {sorted(unknown)}: not an object ({sorted(specs)}); name the objects first")
    for name, spec in specs.items():
        if spec["target"] not in ("release", "none") and spec["target"] not in specs:
            raise ValueError(f"target of {name}: {spec['target']} is not 'release', 'none' or an object "
                             f"({sorted(specs)})")
    return specs


def contact_fingers(hold: dict) -> list[int]:
    """Indices (canonical order) of the non-thumb fingers in contact for most of the hold (at least ff)."""
    idx = [i for i, f in enumerate(FINGERS[:3]) if hold["contact_fraction"][f] > 0.5]
    return idx or [0]


def grasp_step(arm, m: dict, hold: dict) -> int:
    """The step at which the object is still at rest with the fingers closed on it: lift-off if the grip was
    established before it; otherwise (the fingers were still closing as the lift began) the hold start, but no
    later than the flange's first 1 cm of rise."""
    lo = m["liftoff"]
    if hold["start"] <= lo:
        return lo
    z = arm.pos[:, 2]
    up = z[lo:] > z[lo] + 0.01
    return int(min(hold["start"], lo + int(np.argmax(up)) if up.any() else hold["start"]))


def grasp_point(arm, t: int, fingers: list[int]) -> tuple[np.ndarray, np.ndarray]:
    """Grasp point (midpoint of thumb tip and the contacting fingertips' mean) and squeeze vector at step t."""
    th, fg = arm.tips[t, 3], arm.tips[t, fingers].mean(0)
    return (th + fg) / 2, fg - th


def yaw_matrix(yaw: float) -> np.ndarray:
    c, s = np.cos(yaw), np.sin(yaw)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def to_frame(origin: np.ndarray, yaw: float, p: np.ndarray) -> np.ndarray:
    """World point(s) p in the frame (origin, yaw about world z)."""
    return (np.asarray(p) - origin) @ yaw_matrix(yaw)


def flange_in_frame(arm, t: int, origin: np.ndarray, yaw: float, period: float) -> dict:
    """Flange pose at step t in a z-up frame: position, yaw of the flange x axis relative to the frame (wrapped to
    ``period``), tilt of the palm normal (flange z) from straight down, and the palm-normal direction in the frame."""
    R = arm.R[t]
    rel = yaw_matrix(yaw).T @ R
    return dict(pos=to_frame(origin, yaw, arm.pos[t]).round(4).tolist(),
                yaw_deg=round(float(np.degrees(wrap(np.arctan2(rel[1, 0], rel[0, 0]), period))), 1),
                tilt_deg=round(float(np.degrees(np.arccos(np.clip(-R[2, 2], -1, 1)))), 1),
                palm_normal=rel[:, 2].round(3).tolist())


def _object_estimate(demo: Demo, h: dict, spec: dict) -> dict | None:
    if not h["grasped"]:
        return None
    arm = demo.arms[spec["hand"]]
    m, g = h["moments"], h["grasp_hold"]
    period = np.radians(spec["symmetry_deg"])
    fingers = contact_fingers(g)
    tg = grasp_step(arm, m, g)
    p, sq = grasp_point(arm, tg, fingers)
    yaw = float(wrap(np.arctan2(sq[1], sq[0]) + np.radians(spec["yaw_offset_deg"]), period))
    tips_in = to_frame(p, yaw, arm.tips[tg])
    grasp = dict(step=tg, pos=p, yaw=yaw, yaw_deg=round(float(np.degrees(yaw)), 1),
                 squeeze_tilt_deg=round(float(np.degrees(np.arcsin(np.clip(sq[2] / np.linalg.norm(sq), -1, 1)))), 1),
                 aperture=round(float(np.linalg.norm(sq)), 4), fingers=[FINGERS[i] for i in fingers],
                 flange=flange_in_frame(arm, tg, p, yaw, period),
                 fingertips_in_obj={f: tips_in[i].round(4).tolist() for i, f in enumerate(FINGERS)})
    # held interval: grasp step -> release onset (or the end)
    end = m.get("release_onset", demo.T - 1)
    steps = np.arange(tg, end + 1)
    tips_track = np.array([grasp_point(arm, t, fingers)[0] for t in steps])
    obj0 = np.eye(4)
    obj0[:3, :3], obj0[:3, 3] = yaw_matrix(yaw), p
    in_hand = np.linalg.inv(arm.pose(tg)) @ obj0
    rigid = np.array([arm.pose(t) @ in_hand for t in steps])
    out = dict(hand=spec["hand"], grasp=grasp, contact_onset=m.get("contact_onset"),
               track=dict(steps=steps, pos=tips_track, rigid_pos=rigid[:, :3, 3], rigid_R=rigid[:, :3, :3]))
    if "release_onset" in m:
        Rr = rigid[-1, :3, :3]
        ryaw = float(wrap(np.arctan2(Rr[1, 0], Rr[0, 0]), period))
        out["release"] = dict(step=end, pos=tips_track[-1], yaw=ryaw, yaw_deg=round(float(np.degrees(ryaw)), 1),
                              kind=h["release_kind"], height_above_grasp=round(float(tips_track[-1][2] - p[2]), 4),
                              flange=flange_in_frame(arm, end, tips_track[-1], ryaw, period))
        if spec["symmetry_deg"] == 180:   # a line object: its axis (object x) carried by the flange
            axis = Rr[:, 0]
            out["release"].update(axis=axis, axis_tilt_deg=round(float(np.degrees(np.arccos(abs(axis[2])))), 1))
    return out


def object_frame(o: dict, t: int, period: float = 2 * np.pi):
    """(origin, yaw) of an estimated object at step t: rest frame, tracked frame while held, release frame after."""
    g, tr = o["grasp"], o["track"]
    if t <= g["step"]:
        return g["pos"], g["yaw"]
    if "release" in o and t >= o["release"]["step"]:
        return o["release"]["pos"], o["release"]["yaw"]
    i = int(np.clip(np.searchsorted(tr["steps"], t), 0, len(tr["steps"]) - 1))
    R = tr["rigid_R"][i]
    return tr["pos"][i], float(wrap(np.arctan2(R[1, 0], R[0, 0]), period))


def target_frame(name: str, est: dict, t: int):
    """(origin, yaw) at step t of the frame object ``name`` is placed into, or None."""
    spec = est["specs"][name]
    o = est["objects"].get(name)
    if o is None or spec["target"] == "none":
        return None
    if spec["target"] == "release":
        if "release" not in o:
            return None
        return o["release"]["pos"], o["grasp"]["yaw"]
    other = est["objects"].get(spec["target"])
    if other is None:
        return None
    return object_frame(other, t, np.radians(est["specs"][spec["target"]]["symmetry_deg"]))


def estimate(demo: Demo, ev: dict, specs: dict | None = None) -> dict:
    """Object estimates and object-relative trajectories of one demo (see module doc); ``specs`` from
    ``object_specs`` (default: generic, one object per hand)."""
    specs = specs or object_specs()
    objs = {name: _object_estimate(demo, ev["hands"][spec["hand"]], spec) for name, spec in specs.items()}
    out = dict(specs=specs, objects={k: v for k, v in objs.items() if v is not None})
    out["trajectories"] = trajectories(demo, ev, out)
    return out


def trajectories(demo: Demo, ev: dict, est: dict) -> dict:
    """Per hand: [step, x, y, z, flange yaw rel (deg)] of the flange in its object's rest frame from the approach
    start to the grasp step, and [step, x, y, z] of the grasp point in the target frame from there to release."""
    out = {}
    for name, o in est["objects"].items():
        spec = est["specs"][name]
        arm, m = demo.arms[o["hand"]], ev["hands"][o["hand"]]["moments"]
        g = o["grasp"]
        period = np.radians(spec["symmetry_deg"])
        pre = []
        for t in range(m.get("approach_start", 0), g["step"] + 1, TRAJ_STRIDE):
            f = flange_in_frame(arm, t, g["pos"], g["yaw"], period)
            pre.append([t] + f["pos"] + [f["yaw_deg"]])
        rec = dict(object=name, approach_in_object=pre)
        if target_frame(name, est, g["step"]) is not None:
            tr = o["track"]
            carry = []
            for t, p in zip(tr["steps"][::TRAJ_STRIDE], tr["pos"][::TRAJ_STRIDE]):
                origin, yaw = target_frame(name, est, int(t))
                carry.append([int(t)] + to_frame(origin, yaw, p).round(4).tolist())
            rec.update(target=spec["target"], carry_in_target=carry)
        out[o["hand"]] = rec
    return out
