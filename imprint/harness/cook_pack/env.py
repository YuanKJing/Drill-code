"""Operator/environment implementation of bimanual_cook_pack; never included in a learner workspace.

``CookPackEnv`` subclasses the official ``PandaBimanualMicrowaveCookGymEnv`` and runs its code objects (the pattern
of microwave_serve/env.py); the official file is neither edited nor copied:

- ``__init__``: the official one, reading this task's scene file (the official scene text plus the two official
  include lines of the basket and the boxed food, scene.py);
- ``reset``: the official one (the same draws from the global numpy stream in the same order: table height, hot dog
  yaw, hot dog xy), then the basket and the boxed food are placed from a generator of their own, seeded from the
  official draws, so the official stream and with it every hot-dog layout of the official task stay as they are;
- ``step``: the official one, then the stages are advanced on the new state; the cap is ``STEP_CAP`` and the episode
  ends on stage 6. Stage 4 is the official microwave success predicate called unchanged; stages 5 and 6 are the two
  halves of the official pick_bucket success predicate (box centre inside the basket's reference box; every basket
  bottom site 0.15 m above its height at reset).

``time``, ``opspace`` and ``MujocoRenderer`` are looked up in this module when called, so a caller may replace them
here (no sleep, a blank renderer) without touching the official module.
"""
import os
import time
import types
import zlib
from pathlib import Path

import mujoco
import numpy as np
from dexjoco.sim.envs import panda_bimanual_microwave_cook_env as _official

try:  # installed in a private checkout (install.py), else read next to this file
    from services.dexjoco import cook_pack_config as cfg
except ImportError:
    import importlib.util as _u
    _spec = _u.spec_from_file_location('cook_pack_config', Path(__file__).with_name('task.py'))
    cfg = _u.module_from_spec(_spec)
    _spec.loader.exec_module(cfg)

Official = _official.PandaBimanualMicrowaveCookGymEnv
opspace = _official.opspace
MujocoRenderer = _official.MujocoRenderer
_XML_PATH = Path(os.environ.get('COOK_PACK_SCENE') or Path(__file__).with_name('cook_pack_scene') / 'arena_arm_hand_cook_pack.xml')
_REBOUND = {}
N = cfg.N_STAGES


def _rebound(function, **names):
    key = (function, tuple(sorted((k, id(v)) for k, v in names.items())))
    if key not in _REBOUND:
        scope = dict(vars(_official))
        scope.update(names)
        made = types.FunctionType(function.__code__, scope, function.__name__, function.__defaults__, function.__closure__)
        made.__kwdefaults__ = function.__kwdefaults__
        _REBOUND[key] = (made, names)
    return _REBOUND[key][0]


def _below(model, root):
    out = set()
    for body in range(model.nbody):
        ancestor = body
        while ancestor and ancestor != root:
            ancestor = int(model.body_parentid[ancestor])
        if ancestor == root:
            out.add(body)
    return out


def _yawed(quat_wxyz, yaw):
    """quat of a rotation by ``yaw`` about world z applied after ``quat_wxyz`` (the official resets' product)."""
    out = np.zeros(4)
    mujoco.mju_mulQuat(out, np.array([np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)]), np.asarray(quat_wxyz, float))
    return out / np.linalg.norm(out)


class CookPackEnv(Official):
    def __init__(self, *args, **kwargs):
        _rebound(Official.__init__, _XML_PATH=_XML_PATH, MujocoRenderer=MujocoRenderer)(self, *args, **kwargs)
        m = self._model
        self._table_top_site_id = int(m.site('table_top').id)
        self._basket_body_id = int(m.body('bucket').id)
        self._handle_body_id = int(m.body('bucket_link_0').id)
        self._box_body_id = int(m.body('boxed_food_0').id)
        self._basket_z0 = float(m.body('bucket').pos[2])          # official heights over the unraised table
        self._box_z0 = float(m.body('boxed_food_0').pos[2])
        self._basket_quat0 = np.array(m.body('bucket').quat, float)
        self._box_quat0 = np.array(m.body('boxed_food_0').quat, float)
        self._basket_ref_site_ids = [int(m.site(f'bucket_ref_{i}').id) for i in range(8)]
        # the official pick_bucket "bottom" sites: bucket_ref_0, 2, 4, 6 (panda_pick_bucket_env.__init__)
        self._basket_bottom_site_ids = [int(m.site(f'bucket_ref_{i}').id) for i in (0, 2, 4, 6)]
        self._basket_bottom_z0 = None
        self._pack_bodies = {self._box_body_id: 'box', self._basket_body_id: 'basket', self._handle_body_id: 'handle',
                             int(self._hot_dog_body_id): 'food'}
        for b in _below(m, int(m.jnt_bodyid[m.joint('microjoint').id])):
            self._pack_bodies[b] = 'door'
        self._hand_body_ids = {}
        for side in ('right', 'left'):
            for body in _below(m, int(m.body('allegro_palm_' + side).id)):
                self._hand_body_ids[body] = side
        self._allegro_joint_right_names = [f'{finger}j{i}_right' for finger in ('ff', 'mf', 'rf', 'th') for i in range(4)]
        self._allegro_joint_left_names = [f'{finger}j{i}_left' for finger in ('rf', 'mf', 'ff', 'th') for i in range(4)]
        self.pack_layout = None      # a caller may set {'basket': (x, y, yaw_rad), 'box': (x, y, yaw_rad)} before reset
        self._clear()

    # ------------------------------------------------------------------ episode
    def _clear(self):
        self._progress = 0
        self._latched_at = [None] * N

    def place_pack_objects(self, basket, box):
        """Basket and boxed food at (x, y, yaw) on the table as it now stands; re-baselines the lift reference."""
        d = self._data
        for joint, (x, y, yaw), z0, q0 in (('bucket_root', basket, self._basket_z0, self._basket_quat0),
                                           ('boxed_food_0_freejoint', box, self._box_z0, self._box_quat0)):
            d.jnt(joint).qpos = np.r_[x, y, z0 + float(self.delta_h), _yawed(q0, yaw)]
            d.jnt(joint).qvel = 0.0
        d.joint('bucket_joint_0').qpos = 0.0
        mujoco.mj_forward(self._model, d)
        self._basket_bottom_z0 = d.site_xpos[self._basket_bottom_site_ids, 2].copy()
        self._pack_start = {'basket': tuple(map(float, basket)), 'box': tuple(map(float, box))}

    def draw_pack_layout(self):
        """(basket, box) start poses (x, y, yaw) from a generator of this task's own, seeded from the official draws of
        the current layout (table height, hot dog pose): the global stream is not advanced."""
        key = np.r_[float(self.delta_h), np.asarray(self._hot_dog_ori_pose, float)].tobytes()
        rng = np.random.default_rng(zlib.crc32(key))
        j, yaw = cfg.XY_JITTER, np.deg2rad(cfg.YAW_JITTER_DEG)
        basket = (*(np.asarray(cfg.BASKET_XY) + rng.uniform(-j, j, 2)), np.deg2rad(cfg.BASKET_YAW_DEG) + rng.uniform(-yaw, yaw))
        box = (*(np.asarray(cfg.BOX_XY) + rng.uniform(-j, j, 2)), np.deg2rad(cfg.BOX_YAW_DEG) + rng.uniform(-yaw, yaw))
        return basket, box

    def reset(self, seed=None, **kwargs):
        out = Official.reset(self, seed=seed, **kwargs)
        self._clear()
        if self.pack_layout is not None:
            basket, box = self.pack_layout['basket'], self.pack_layout['box']
        else:
            basket, box = self.draw_pack_layout()
        self.place_pack_objects(basket, box)
        return self._compute_observation(), out[1]

    def step(self, action):
        obs, _reward, _terminated, truncated, info = _rebound(Official.step, time=time, opspace=opspace)(self, action)
        flags = self._advance()
        success = self._progress >= N
        terminated = bool(success or self.env_step >= cfg.STEP_CAP)
        info = dict(info)
        info.update(succeed=success, progress=int(self._progress),
                    **{k: flags[k] for k in ('official_success', 'door_open', 'door_closed', 'food_inside',
                                             'box_in_basket', 'basket_lift', 'basket_lifted')})
        return obs, 1.0 if success else 0.0, terminated, truncated, info

    # ------------------------------------------------------------------ stages
    def official_success(self):
        return bool(Official._compute_success(self))

    def _compute_success(self):
        return self._progress >= N

    def hand_contacts(self):
        """[(hand, 'box' | 'basket' | 'handle' | 'food' | 'door')] for every touching palm/finger contact."""
        m, out = self._model, []
        for i in range(int(self._data.ncon)):
            c = self._data.contact[i]
            if c.dist > 0:
                continue
            a, b = int(m.geom_bodyid[c.geom1]), int(m.geom_bodyid[c.geom2])
            for hand, other in ((a, b), (b, a)):
                if hand in self._hand_body_ids and other in self._pack_bodies:
                    out.append((self._hand_body_ids[hand], self._pack_bodies[other]))
        return sorted(set(out))

    def box_in_basket(self):
        """The official pick_bucket test: box centre inside the axis-aligned box around the basket's 8 reference sites."""
        d = self._data
        corners = d.site_xpos[self._basket_ref_site_ids]
        p = d.xpos[self._box_body_id]
        return bool(np.all(p >= corners.min(axis=0)) and np.all(p <= corners.max(axis=0)))

    def basket_lift(self):
        """Smallest rise of the basket's bottom sites over their heights at reset (the official 'lifted' quantity)."""
        return float(np.min(self._data.site_xpos[self._basket_bottom_site_ids, 2] - self._basket_bottom_z0))

    def stage_flags(self):
        d = self._data
        angle = float(d.joint('microjoint').qpos[0])
        contacts = self.hand_contacts()
        lift = self.basket_lift()
        return {
            'door_angle': angle,
            'door_open': bool(angle <= -cfg.DOOR_OPEN),
            'door_closed': bool(abs(angle) < cfg.DOOR_CLOSED),
            'food_inside': bool(self.hot_dog_inside_microwave(margin=cfg.INSIDE_MARGIN)),
            'official_success': self.official_success(),
            'box_in_basket': self.box_in_basket(),
            'basket_lift': lift,
            'basket_lifted': bool(lift >= cfg.BASKET_LIFT),
            'hand_contacts': contacts,
        }

    def _advance(self):
        """Latch every stage whose condition holds now, in order; nothing is ever taken back."""
        f = self.stage_flags()
        touched = {name for _, name in f['hand_contacts']}
        ordered = (f['door_open'], f['food_inside'], f['door_closed'] and f['food_inside'], f['official_success'],
                   f['box_in_basket'] and 'box' not in touched, f['box_in_basket'] and f['basket_lifted'])
        while self._progress < N and ordered[self._progress]:
            self._latched_at[self._progress] = int(self.env_step)
            self._progress += 1
        return f

    def _compute_success_metrics(self):
        f = self.stage_flags()
        f.update(progress=int(self._progress), latched_at=list(self._latched_at), illegal_state=False, illegal_reason='')
        return bool(self._progress >= N), f
