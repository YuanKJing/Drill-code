"""Load one demonstration with the allowed fields only, and the hand kinematics the brief needs (DESIGN.md, step 1).

Inputs rule. A demo's ``trajectory.npz`` holds ``state`` (T,1,D): columns 0:46 are the robot's proprioception
(0:3 right flange pos, 3:7 right flange quat wxyz, 7:10 left pos, 10:14 left quat, 14:30 right Allegro joints,
30:46 left Allegro joints); columns 46: are PRIVILEGED simulator object/scene state. ``load`` slices state[..., :46]
on read and never keeps the rest; it also never opens ``replay.zarr``. Allowed: state[0:46], ``action`` (46-d
absolute commands: per arm flange target pos + quat wxyz + 16 hand targets, right then left), ``action_rotvec``
(44-d, the same with rotation vectors), ``timestamp``, the videos, and the robot's own MuJoCo model, used here for
the Allegro forward kinematics (flange pose x hand-joint FK; no arm joints needed).

Joint order differs between the hands (right: ff mf rf th; left: rf mf ff th). Everything per hand below uses one
canonical finger order, ``FINGERS = (ff, mf, rf, th)``, with 4 joints per finger (j0 abduction / thumb rotation,
j1..j3 flexion).

Time: one row is one control step; the simulator runs 0.02 s per step (``CONTROL_DT``). The recorded timestamps are
the teleoperator's 30 Hz clock and are kept only for reference.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

CONTROL_DT = 0.02
# The robot model for the hand FK: the full DexJoCo model (operator side), or, where the sources are not readable (the
# agent's sandbox), the hands-only kinematics shipped next to this file (harness/newstruct/build_hand_model.py; the
# same FK to 1e-15 m).
ROBOT_XML = Path(
    __import__("os").environ.get("LONG_DEXJOCO_SRC")
    or __import__("os").environ.get("DRILL_DEXJOCO_SRC")
    or (Path.home() / "rax/DexJoCo")
) / "dexjoco/dexjoco/sim/envs/xmls/panda_allegro_bimanual.xml"
if (Path(__file__).with_name("hand_kinematics.xml")).is_file():
    ROBOT_XML = Path(__file__).with_name("hand_kinematics.xml")
FINGERS = ("ff", "mf", "rf", "th")
SIDES = ("right", "left")
# state / action column layout (proprio only)
STATE_POS = {"right": slice(0, 3), "left": slice(7, 10)}
STATE_QUAT = {"right": slice(3, 7), "left": slice(10, 14)}
STATE_HAND = {"right": slice(14, 30), "left": slice(30, 46)}
ACTION_POS = {"right": slice(0, 3), "left": slice(23, 26)}
ACTION_QUAT = {"right": slice(3, 7), "left": slice(26, 30)}
ACTION_HAND = {"right": slice(7, 23), "left": slice(30, 46)}
# recorded finger order per hand -> canonical (ff, mf, rf, th)
RECORDED_ORDER = {"right": ("ff", "mf", "rf", "th"), "left": ("rf", "mf", "ff", "th")}


def to_canonical(side: str, q: np.ndarray) -> np.ndarray:
    """(..., 16) joints in the hand's recorded order -> (..., 4, 4) in canonical finger order."""
    q = np.asarray(q, float).reshape(*np.shape(q)[:-1], 4, 4)
    order = [RECORDED_ORDER[side].index(f) for f in FINGERS]
    return q[..., order, :]


def to_recorded(side: str, q: np.ndarray) -> np.ndarray:
    """(..., 4, 4) canonical -> (..., 16) in the hand's recorded (state / action) order."""
    q = np.asarray(q, float)
    order = [FINGERS.index(f) for f in RECORDED_ORDER[side]]
    return q[..., order, :].reshape(*q.shape[:-2], 16)


class HandFK:
    """Allegro forward kinematics from the robot model alone: fingertip and palm points in the flange frame
    (site ``attachment_site_<side>``, the frame of state[0:7] / state[7:14]) as a function of the 16 hand joints."""

    def __init__(self, xml: Path = ROBOT_XML):
        import mujoco
        self._mj = mujoco
        self.model = mujoco.MjModel.from_xml_path(str(xml))
        self.data = mujoco.MjData(self.model)
        m = self.model
        self.site, self.qadr, self.tip_geom, self.palm = {}, {}, {}, {}
        for side in SIDES:
            self.site[side] = m.site(f"attachment_site_{side}").id
            joints = [f"{f}j{i}_{side}" for f in RECORDED_ORDER[side] for i in range(4)]
            self.qadr[side] = np.array([m.jnt_qposadr[m.joint(j).id] for j in joints])
            # the collision capsule of each fingertip body (the fingertip "point")
            self.tip_geom[side] = []
            for f in FINGERS:
                body = m.body(f"{f}_tip_{side}").id
                caps = [g for g in range(m.ngeom) if m.geom_bodyid[g] == body
                        and m.geom_type[g] == mujoco.mjtGeom.mjGEOM_CAPSULE]
                self.tip_geom[side].append(caps[0])
            self.palm[side] = m.body(f"allegro_palm_{side}").id

    def points(self, side: str, q_hand: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """q_hand (T,16) recorded order -> tips (T,4,3) canonical order and palm (T,3), both in the flange frame."""
        m, d = self.model, self.data
        q_hand = np.atleast_2d(np.asarray(q_hand, float))
        tips = np.zeros((len(q_hand), 4, 3))
        palm = np.zeros((len(q_hand), 3))
        for t, q in enumerate(q_hand):
            d.qpos[self.qadr[side]] = q
            self._mj.mj_kinematics(m, d)
            p0, R0 = d.site_xpos[self.site[side]], d.site_xmat[self.site[side]].reshape(3, 3)
            tips[t] = (d.geom_xpos[self.tip_geom[side]] - p0) @ R0
            palm[t] = (d.xpos[self.palm[side]] - p0) @ R0
        return tips, palm


_FK = None


def hand_fk() -> HandFK:
    global _FK
    if _FK is None:
        _FK = HandFK()
    return _FK


@dataclass
class Arm:
    """One arm + hand over the demo. World frame = MuJoCo world (z up, metres)."""
    side: str
    pos: np.ndarray        # (T,3) measured flange position
    R: np.ndarray          # (T,3,3) measured flange rotation
    cmd_pos: np.ndarray    # (T,3) commanded flange position (action)
    cmd_R: np.ndarray      # (T,3,3) commanded flange rotation
    q: np.ndarray          # (T,4,4) measured hand joints, canonical (ff, mf, rf, th) x (j0..j3)
    q_cmd: np.ndarray      # (T,4,4) commanded hand joints, canonical
    tips_local: np.ndarray  # (T,4,3) fingertip points in the flange frame (FK of measured joints)
    palm_local: np.ndarray  # (T,3) palm body origin in the flange frame
    tips: np.ndarray = field(init=False)  # (T,4,3) fingertip points in world
    palm: np.ndarray = field(init=False)  # (T,3)

    def __post_init__(self):
        self.tips = np.einsum("tij,tfj->tfi", self.R, self.tips_local) + self.pos[:, None, :]
        self.palm = np.einsum("tij,tj->ti", self.R, self.palm_local) + self.pos

    def pose(self, t: int) -> np.ndarray:
        """4x4 flange pose at step t."""
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = self.R[t], self.pos[t]
        return T


@dataclass
class Demo:
    name: str
    path: Path
    state: np.ndarray          # (T,46) proprio only
    action: np.ndarray         # (T,46)
    action_rotvec: np.ndarray  # (T,44)
    timestamp: np.ndarray      # (T,) operator clock (30 Hz), reference only
    arms: dict                 # side -> Arm

    @property
    def T(self) -> int:
        return len(self.state)


def load(path) -> Demo:
    """Load a demo directory (or its trajectory.npz) with the allowed fields only."""
    path = Path(path)
    npz = path / "trajectory.npz" if path.is_dir() else path
    with np.load(npz) as z:
        state = np.asarray(z["state"], float).reshape(len(z["state"]), -1)[:, :46].copy()  # proprio only
        action = np.asarray(z["action"], float)
        action_rotvec = np.asarray(z["action_rotvec"], float)
        timestamp = np.asarray(z["timestamp"], float)
    name = path.name if path.is_dir() else path.parent.name
    return from_arrays(name, path if path.is_dir() else path.parent, state, action, action_rotvec, timestamp)


def from_arrays(name: str, path, state, action, action_rotvec=None, timestamp=None) -> Demo:
    """A Demo from proprio (T,46) and commands (T,46) already in memory (e.g. a rollout of the agent's own)."""
    state = np.asarray(state, float)
    action = np.asarray(action, float)[:len(state)]
    assert state.shape[1] == 46, "proprio only: state[..., 0:46]"
    if action_rotvec is None:
        rv = lambda q: Rotation.from_quat(q, scalar_first=True).as_rotvec()
        action_rotvec = np.concatenate([action[:, 0:3], rv(action[:, 3:7]), action[:, 7:23], action[:, 23:26],
                                        rv(action[:, 26:30]), action[:, 30:46]], axis=1)
    if timestamp is None:
        timestamp = np.arange(len(state)) * CONTROL_DT
    fk = hand_fk()
    arms = {}
    for side in SIDES:
        quat = state[:, STATE_QUAT[side]]
        cquat = action[:, ACTION_QUAT[side]]
        q_rec = state[:, STATE_HAND[side]]
        tips_local, palm_local = fk.points(side, q_rec)
        arms[side] = Arm(side=side, pos=state[:, STATE_POS[side]].copy(),
                         R=Rotation.from_quat(quat, scalar_first=True).as_matrix(),
                         cmd_pos=action[:, ACTION_POS[side]].copy(),
                         cmd_R=Rotation.from_quat(cquat, scalar_first=True).as_matrix(),
                         q=to_canonical(side, q_rec), q_cmd=to_canonical(side, action[:, ACTION_HAND[side]]),
                         tips_local=tips_local, palm_local=palm_local)
    return Demo(name=name, path=Path(path), state=state, action=action, action_rotvec=np.asarray(action_rotvec)[:len(state)],
                timestamp=np.asarray(timestamp)[:len(state)], arms=arms)


def yaw_of(v: np.ndarray) -> float:
    """Heading (rad) of a vector's horizontal projection."""
    return float(np.arctan2(v[..., 1], v[..., 0]))


def wrap(a, period: float = 2 * np.pi):
    """Wrap an angle to [-period/2, period/2)."""
    return (np.asarray(a) + period / 2) % period - period / 2
