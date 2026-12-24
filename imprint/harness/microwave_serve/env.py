"""Operator/environment implementation of bimanual_microwave_serve; never included in a learner workspace.

Installed by install.py as ``services/dexjoco/microwave_serve_env.py`` of a PRIVATE RAX checkout. The official
environment file is not edited and not copied: ``MicrowaveServeEnv`` subclasses the official
``PandaBimanualMicrowaveCookGymEnv`` and runs its code objects:

- ``__init__``: the official one, reading the scene file from this task's folder (the official scene text plus the
  serving mark, one site of the table body) instead of the official one;
- ``reset``: the official one (the same draws from the global numpy stream, in the same order: table height, food
  yaw, food xy), then the stage record is cleared;
- ``step``: the official one (action parsing, controller, physics, observation, 30 Hz pacing, ``env_step`` count),
  then the stages are advanced on the new state and the official step's two episode-end rules are replaced:
  the cap is ``STEP_CAP`` instead of 1100 and the episode ends on stage 8 instead of the official success. The
  official success predicate itself is stage 4, called unchanged (``official_success``).

Both rebindings resolve their names when called, in the globals of the function that calls them, so the practice
harness's fast mode (newstruct.sim: no sleep, its bit-identical controller, a blank renderer) applies to this class as
it does to an official one.
"""
import time
import types
from pathlib import Path

import mujoco
import numpy as np
from dexjoco.sim.envs import panda_bimanual_microwave_cook_env as _official

from services.dexjoco.microwave_serve_config import (
    ANGULAR_TOL, DOOR_CLOSED, DOOR_OPEN, FINAL_HOLD_STEPS, INSIDE_MARGIN, LINEAR_TOL, MARK_HALF, N_STAGES, ON_MARK_Z,
    OUT_MARGIN, STEP_CAP)

Official = _official.PandaBimanualMicrowaveCookGymEnv
# Names the official code looks up in its module; a caller (newstruct.sim) may replace them on THIS module only.
opspace = _official.opspace
MujocoRenderer = _official.MujocoRenderer
_XML_PATH = Path(__file__).with_name('microwave_serve_scene') / 'arena_arm_hand_microwave_serve.xml'
_REBOUND = {}


def _rebound(function, **names):
    """``function`` (an official method: the same code object, defaults and closure) with ``names`` replacing the
    official module's globals of those names. The official module itself is never written."""
    key = (function, tuple(sorted((k, id(v)) for k, v in names.items())))
    if key not in _REBOUND:
        scope = dict(vars(_official))
        scope.update(names)
        made = types.FunctionType(function.__code__, scope, function.__name__, function.__defaults__,
                                  function.__closure__)
        made.__kwdefaults__ = function.__kwdefaults__
        _REBOUND[key] = (made, names)  # keeps ``names`` alive, so their ids stay theirs
    return _REBOUND[key][0]


def _below(model, root):
    """Ids of ``root`` and every body under it."""
    out = set()
    for body in range(model.nbody):
        ancestor = body
        while ancestor and ancestor != root:
            ancestor = int(model.body_parentid[ancestor])
        if ancestor == root:
            out.add(body)
    return out


class MicrowaveServeEnv(Official):
    def __init__(self, *args, **kwargs):
        _rebound(Official.__init__, _XML_PATH=_XML_PATH, MujocoRenderer=MujocoRenderer)(self, *args, **kwargs)
        m = self._model
        self._mark_site_id = int(m.site('serve_mark_site').id)
        self._table_top_site_id = int(m.site('table_top').id)
        self._food_dof = int(m.joint('hot_dog_free').dofadr[0])
        self._serve_bodies = {b: 'door' for b in _below(m, int(m.jnt_bodyid[m.joint('microjoint').id]))}
        self._serve_bodies[int(self._hot_dog_body_id)] = 'food'
        self._hand_body_ids = {}
        for side in ('right', 'left'):
            for body in _below(m, int(m.body('allegro_palm_' + side).id)):
                self._hand_body_ids[body] = side
        # The official __init__ keeps its hand joint names local; the practice harness's stored states read them from
        # the environment (newstruct/joint_return.py, as the hanoi and assembly environments provide them).
        self._allegro_joint_right_names = [f'{finger}j{i}_right' for finger in ('ff', 'mf', 'rf', 'th') for i in range(4)]
        self._allegro_joint_left_names = [f'{finger}j{i}_left' for finger in ('rf', 'mf', 'ff', 'th') for i in range(4)]
        assert [int(m.joint(n).qposadr[0]) for n in self._allegro_joint_right_names] == list(self._allegro_dof_right_ids)
        assert [int(m.joint(n).qposadr[0]) for n in self._allegro_joint_left_names] == list(self._allegro_dof_left_ids)
        self._serve_clear()

    # ------------------------------------------------------------------ episode
    def _serve_clear(self):
        self._serve_progress = 0          # 0..N_STAGES: stages done, in order; never decreases within an episode
        self._serve_cooked = False        # stage 4 (the official success predicate) was true once stages 1-3 were done
        self._serve_hold = 0              # consecutive control steps the final condition has held
        self._serve_latched_at = [None] * N_STAGES  # env_step at which each stage was latched

    def reset(self, seed=None, **kwargs):
        out = Official.reset(self, seed=seed, **kwargs)
        self._serve_clear()
        return out

    def step(self, action):
        obs, _reward, _terminated, truncated, info = _rebound(Official.step, time=time, opspace=opspace)(self, action)
        flags = self._advance()
        success = self._serve_progress >= N_STAGES
        terminated = bool(success or self.env_step >= STEP_CAP)
        info = dict(info)
        info.update(succeed=success, progress=int(self._serve_progress), cooked=bool(self._serve_cooked),
                    official_success=flags['official_success'], door_open=flags['door_open'],
                    door_closed=flags['door_closed'], food_inside=flags['food_inside'], food_out=flags['food_out'],
                    food_on_mark=flags['food_on_mark'], food_still=flags['food_still'],
                    hands_clear=not flags['hand_contacts'])
        return obs, 1.0 if success else 0.0, terminated, truncated, info

    # ------------------------------------------------------------------ stages
    def official_success(self):
        """Stage 4: the official task's success predicate, unchanged (food inside, door closed, START touched)."""
        return bool(Official._compute_success(self))

    def _compute_success(self):
        """Success of THIS task: all stages latched. Reads only; the official step's own call changes nothing."""
        return self._serve_progress >= N_STAGES

    def hand_contacts(self):
        """[(hand, 'food' | 'door')] for every touching contact between a palm or finger body and the food or door."""
        m, out = self._model, []
        for i in range(int(self._data.ncon)):
            c = self._data.contact[i]
            if c.dist > 0:
                continue
            a, b = int(m.geom_bodyid[c.geom1]), int(m.geom_bodyid[c.geom2])
            for hand, other in ((a, b), (b, a)):
                if hand in self._hand_body_ids and other in self._serve_bodies:
                    out.append((self._hand_body_ids[hand], self._serve_bodies[other]))
        return sorted(set(out))

    def food_outside_microwave(self, margin=OUT_MARGIN):
        """Food centre outside the microwave's exterior box (sites ext_p0..ext_pz, microwave frame) grown by margin."""
        p = self.world_to_body('microwave_object', self._data.xpos[self._hot_dog_body_id])
        lo = self._model.site('ext_p0').pos
        hi = (self._model.site('ext_px').pos[0], self._model.site('ext_py').pos[1], self._model.site('ext_pz').pos[2])
        return bool(any(p[i] < lo[i] - margin or p[i] > hi[i] + margin for i in range(3)))

    def stage_flags(self):
        """The same-step facts the stages are made of, from simulator state (no latch is read or written)."""
        d = self._data
        angle = float(d.joint('microjoint').qpos[0])
        food = d.xpos[self._hot_dog_body_id]
        mark = d.site_xpos[self._mark_site_id]
        velocity = d.qvel[self._food_dof:self._food_dof + 6]
        height = float(food[2] - d.site_xpos[self._table_top_site_id][2])
        return {
            'door_angle': angle,
            'door_open': bool(angle <= -DOOR_OPEN),
            'door_closed': bool(abs(angle) < DOOR_CLOSED),
            'food_inside': bool(self.hot_dog_inside_microwave(margin=INSIDE_MARGIN)),
            'food_out': self.food_outside_microwave(),
            'official_success': self.official_success(),
            'food_mark_offset': [float(food[0] - mark[0]), float(food[1] - mark[1])],
            'food_height': height,
            'food_on_mark': bool(abs(food[0] - mark[0]) <= MARK_HALF and abs(food[1] - mark[1]) <= MARK_HALF
                                 and height <= ON_MARK_Z),
            'food_still': bool(np.linalg.norm(velocity[:3]) < LINEAR_TOL and np.linalg.norm(velocity[3:]) < ANGULAR_TOL),
            'hand_contacts': self.hand_contacts(),
        }

    def _advance(self):
        """Latch every stage whose condition holds now, in order (a later stage never counts before an earlier one)."""
        f = self.stage_flags()
        hands = {name for _, name in f['hand_contacts']}
        served = f['food_on_mark'] and f['food_still'] and 'food' not in hands
        ordered = (f['door_open'], f['food_inside'], f['door_closed'] and f['food_inside'], f['official_success'],
                   f['door_open'], f['food_out'], served)
        while self._serve_progress < N_STAGES - 1 and ordered[self._serve_progress]:
            self._serve_latched_at[self._serve_progress] = int(self.env_step)
            self._serve_progress += 1
            if self._serve_progress == 4:
                self._serve_cooked = True
        if self._serve_progress == N_STAGES - 1:
            final = served and f['door_closed'] and not hands
            self._serve_hold = self._serve_hold + 1 if final else 0
            if self._serve_hold >= FINAL_HOLD_STEPS:
                self._serve_latched_at[N_STAGES - 1] = int(self.env_step)
                self._serve_progress = N_STAGES
        return f

    def _compute_success_metrics(self):
        """(success, metrics): what the operator's judgement and the tests read; changes nothing."""
        f = self.stage_flags()
        f.update(progress=int(self._serve_progress), cooked=bool(self._serve_cooked), hold=int(self._serve_hold),
                 latched_at=list(self._serve_latched_at), illegal_state=False, illegal_reason='')
        return bool(self._serve_progress >= N_STAGES), f
