"""The robot a program drives: the same calls in the inner-loop simulator and in a RAX episode.

A program only uses: ``state()`` (46-d proprio), ``step(rows)`` (44-d rows; returns {done, success, steps}),
``move(n, R=, L=, Rh=, Lh=, hold=)`` / ``hold(n)`` (interpolated moves of the commanded state ``cmd``), ``remaining``,
``ended``, ``complete``, and ``world()`` (object poses from its perception, block G). In the simulator ``world()`` can
be the true poses (``oracle=True``, the inner loop's default) or the program's own perception on rendered images.
The RAX-side robot (newstruct/bridge) implements the same calls over a RAX controller ``ctx``.
"""
from __future__ import annotations

import numpy as np

from .motion import Cmd, plan

STEP_CAP = 1500  # the official episode (control steps of 0.02 s); the simulator is imported only by SimRobot users


class EpisodeEnded(Exception):
    pass


class Robot:
    cmd: Cmd = None

    def begin(self):
        self.cmd = Cmd.from_state(self.state())

    def move(self, n, R=None, L=None, Rh=None, Lh=None, hold=0):
        rows = plan(self.cmd, n, R=R, L=L, Rh=Rh, Lh=Lh)
        rows += [self.cmd.row() for _ in range(int(hold))]
        return self.step(rows)

    def hold(self, n):
        return self.step([self.cmd.row() for _ in range(max(1, int(n)))])


class SimRobot(Robot):
    """Robot over a ``Sim``. ``trace``: when a list, every step appends (step, state, objects) for costs."""

    def __init__(self, sim, oracle: bool = True, noise: dict | None = None, rng=None):
        self.sim, self.oracle, self.noise = sim, oracle, noise or {}
        self.rng = rng or np.random.default_rng(0)
        self.trace = None
        self.ended = False
        self.complete = False

    @property
    def remaining(self) -> int:
        return STEP_CAP - self.sim.steps

    def state(self) -> np.ndarray:
        return self.sim.state()

    def step(self, rows) -> dict:
        if self.ended:
            raise EpisodeEnded("episode already ended")
        out = {"done": False, "success": False, "steps": self.sim.steps}
        for row in rows:
            out = self.sim.step(row)
            if self.trace is not None:
                self.trace.append((out["steps"], self.sim.state(), self.sim.objects()))
            if out["done"]:
                self.ended, self.complete = True, out["success"]
                raise EpisodeEnded(f"episode ended (success={out['success']})")
        return out

    def world(self) -> dict:
        """True object poses, with optional perception noise {'pos': m, 'yaw': rad} on every 7-d pose."""
        objs = self.sim.objects()
        if not self.noise:
            return objs
        from .motion import Pose, yaw_rot
        out = {}
        for k, v in objs.items():
            if isinstance(v, np.ndarray) and v.shape == (7,):
                p = Pose.from_array(v)
                p = Pose(p.pos + self.rng.normal(0, self.noise.get("pos", 0.0), 3) * [1, 1, 0],
                         yaw_rot(self.rng.normal(0, self.noise.get("yaw", 0.0))) * p.rot)
                out[k] = np.r_[p.pos, p.rot.as_quat(scalar_first=True)]
            else:
                out[k] = v
        return out
