"""Motion helpers shared by every program: poses, the commanded state of both arms, and 44-d rows.

A RAX dual-arm row is [r_xyz 3, r_rotvec 3, r_hand 16, l_xyz 3, l_rotvec 3, l_hand 16], one per 0.02 s control step;
the environment's operational-space controller pulls each flange toward its commanded pose. A program keeps a
commanded state ``Cmd`` (what it last asked for, per arm) and moves by interpolating it; an arm that is not moved keeps
its command (and its hand keeps its grip), which is what lets two arms act in parallel or one hold while the other
works.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

ARMS = ("R", "L")


@dataclass
class Pose:
    pos: np.ndarray
    rot: Rotation

    @staticmethod
    def from_pq(p, q_wxyz) -> "Pose":
        return Pose(np.asarray(p, float), Rotation.from_quat(np.asarray(q_wxyz, float), scalar_first=True))

    @staticmethod
    def from_array(a) -> "Pose":
        """[x, y, z, qw, qx, qy, qz]."""
        a = np.asarray(a, float)
        return Pose.from_pq(a[:3], a[3:7])

    def __mul__(self, other: "Pose") -> "Pose":
        return Pose(self.pos + self.rot.apply(other.pos), self.rot * other.rot)

    def inv(self) -> "Pose":
        ri = self.rot.inv()
        return Pose(-ri.apply(self.pos), ri)

    def yaw(self) -> float:
        """Heading of the frame's x axis in the world xy plane (rad)."""
        x = self.rot.apply([1.0, 0.0, 0.0])
        return float(np.arctan2(x[1], x[0]))


def parse_state(state) -> dict:
    """46-d proprio -> {'R': Pose, 'L': Pose, 'Rh': 16, 'Lh': 16} (measured)."""
    s = np.asarray(state, float)
    return {"R": Pose.from_pq(s[0:3], s[3:7]), "L": Pose.from_pq(s[7:10], s[10:14]),
            "Rh": s[14:30].copy(), "Lh": s[30:46].copy()}


@dataclass
class Cmd:
    """Commanded flange poses and hand targets of both arms."""
    R: Pose
    L: Pose
    Rh: np.ndarray
    Lh: np.ndarray
    _rv: dict = field(default_factory=dict)  # last rotvec per arm, for continuity

    @staticmethod
    def from_state(state) -> "Cmd":
        s = parse_state(state)
        return Cmd(s["R"], s["L"], s["Rh"], s["Lh"])

    def copy(self) -> "Cmd":
        return Cmd(Pose(self.R.pos.copy(), self.R.rot), Pose(self.L.pos.copy(), self.L.rot),
                   self.Rh.copy(), self.Lh.copy(), dict(self._rv))

    def _rotvec(self, arm: str, rot: Rotation) -> np.ndarray:
        rv = rot.as_rotvec()
        ref = self._rv.get(arm)
        ang = np.linalg.norm(rv)
        if ref is not None and ang > 1e-9:  # pick the equivalent rotvec closest to the previous one
            alt = rv / ang * (ang - 2 * np.pi)
            if np.linalg.norm(alt - ref) < np.linalg.norm(rv - ref):
                rv = alt
        self._rv[arm] = rv
        return rv

    def row(self) -> np.ndarray:
        return np.concatenate([self.R.pos, self._rotvec("R", self.R.rot), self.Rh,
                               self.L.pos, self._rotvec("L", self.L.rot), self.Lh])


def smooth(t: np.ndarray) -> np.ndarray:
    """Minimum-jerk time scaling on [0, 1]."""
    return 10 * t ** 3 - 15 * t ** 4 + 6 * t ** 5


def plan(cmd: Cmd, n: int, R: Pose | None = None, L: Pose | None = None, Rh=None, Lh=None) -> list[np.ndarray]:
    """Rows that take ``cmd`` to the given targets over ``n`` control steps (minimum jerk); ``cmd`` is updated to the
    targets. Arms/hands not given keep their command."""
    n = max(1, int(n))
    start = cmd.copy()
    tgt = {"R": R or start.R, "L": L or start.L,
           "Rh": start.Rh if Rh is None else np.asarray(Rh, float), "Lh": start.Lh if Lh is None else np.asarray(Lh, float)}
    s = smooth(np.arange(1, n + 1) / n)
    slerp = {a: Slerp([0, 1], Rotation.concatenate([getattr(start, a).rot, tgt[a].rot])) for a in ARMS}
    rows = []
    for u in s:
        cmd.R = Pose(start.R.pos + u * (tgt["R"].pos - start.R.pos), slerp["R"](u))
        cmd.L = Pose(start.L.pos + u * (tgt["L"].pos - start.L.pos), slerp["L"](u))
        cmd.Rh = start.Rh + u * (tgt["Rh"] - start.Rh)
        cmd.Lh = start.Lh + u * (tgt["Lh"] - start.Lh)
        rows.append(cmd.row())
    cmd.R, cmd.L, cmd.Rh, cmd.Lh = tgt["R"], tgt["L"], tgt["Rh"], tgt["Lh"]
    return rows


def yaw_rot(yaw: float) -> Rotation:
    return Rotation.from_euler("z", yaw)
