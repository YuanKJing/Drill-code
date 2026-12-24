"""A faster, bit-identical stand-in for the official operational-space controller (DexJoCo
``dexjoco/sim/controllers/opspace.py``), used by the inner-loop simulator's fast mode (sim.py).

The official controller spends most of its ~80 us per call (20 calls per 0.02 s control step) in Python and numpy
overhead around tiny arrays: dm_robotics' quaternion helpers (nested ``np.stack``, ``np.tile``, ``np.where``), the
argument checks inside ``np.linalg.inv``/``det``, a fresh 64x64 mass matrix per call. ``opspace`` below performs the
same floating-point operations in the same order on arrays of the same shape, dtype and memory layout (so numpy hands
OpenBLAS/LAPACK identical calls): the same ``matmul`` expressions, the same LAPACK gufuncs that ``np.linalg.inv``/``det``
call, ``np.trace``/``add.reduce``/``arccos``/``arcsin`` on the same operands. Only the construction of operands that
involves no arithmetic (copies, negations, constant gains) is done more cheaply. Arguments other than the ones the
bimanual envs pass fall back to the official function.

``python -m newstruct.fastosc`` compares the two on every physics substep of scripted motions of both tasks
(array_equal of every torque); ``python -m newstruct.check_accel`` also compares whole program episodes.
"""
from __future__ import annotations

import mujoco
import numpy as np
from numpy.linalg import _umath_linalg
from numpy.linalg.linalg import _raise_linalgerror_singular, get_linalg_error_extobj

_TOL = 1e-10                       # dm_robotics _transformations._TOL
_TOL_ARCCOS = 1 / np.sqrt(2)       # dm_robotics _transformations._TOL_ARCCOS (same expression, same value)
_EXTOBJ = get_linalg_error_extobj(_raise_linalgerror_singular)
_inv, _det, _add_reduce = _umath_linalg.inv, _umath_linalg.det, np.add.reduce
_sqrt, _arccos, _arcsin, _trace = np.sqrt, np.arccos, np.arcsin, np.trace
_mj_jacSite, _mj_fullM = mujoco.mj_jacSite, mujoco.mj_fullM

_official = None


def official():
    global _official
    if _official is None:
        from dexjoco.sim.controllers.opspace import opspace as f
        _official = f
    return _official


def _gains(gains, damping_ratio):
    # official: kp = np.asarray(gains); kd = damping_ratio * 2 * np.sqrt(kp); kp_kv = np.stack([kp, kd], -1); the
    # PD terms multiply by -kp_kv[:, 0] and -kp_kv[:, 1]
    kp = np.asarray(gains)
    kd = damping_ratio * 2 * np.sqrt(kp)
    kp_kv = np.stack([kp, kd], axis=-1)
    return -kp_kv[:, 0], -kp_kv[:, 1]


class _Arm:
    """Constants and scratch buffers for one (model, site, dofs, gains) combination."""

    def __init__(self, model, site_id, dof_ids, pos_gains, ori_gains, damping_ratio, nullspace_stiffness):
        nv = model.nv
        self.dof_ids = np.asarray(dof_ids)
        n = len(self.dof_ids)
        self.neg_kp_pos, self.neg_kd_pos = _gains(pos_gains, damping_ratio)
        self.neg_kp_ori, self.neg_kd_ori = _gains(ori_gains, damping_ratio)
        self.neg_kp_joint, self.neg_kd_joint = _gains(np.full((n,), nullspace_stiffness), damping_ratio)
        self.jac = np.zeros((6, nv), dtype=np.float64)      # rows 0-2: jacp, 3-5: jacr (mj_jacSite zeroes them)
        self.jacp, self.jacr = self.jac[:3], self.jac[3:]
        self.M = np.zeros((nv, nv), dtype=np.float64)
        self.m_idx = (self.dof_ids[:, None] * nv + self.dof_ids[None, :]).ravel()
        self.eye = np.eye(n)
        self.mat4 = np.eye(4)                                # mat_to_quat's homogeneous matrix (row/col 3 fixed)


_ARMS: dict = {}  # per (model, arm, gains); not thread-safe (nor is stepping one env from two threads)


def _arm(model, site_id, dof_ids, pos_gains, ori_gains, damping_ratio, nullspace_stiffness):
    key = (id(model), site_id, tuple(int(i) for i in dof_ids), tuple(pos_gains), tuple(ori_gains), damping_ratio,
           nullspace_stiffness)
    arm = _ARMS.get(key)
    if arm is None or arm.model_ref is not model:
        if len(_ARMS) >= 64:  # envs built and dropped over a long-lived process: do not keep their models alive
            _ARMS.clear()
        arm = _Arm(model, site_id, dof_ids, pos_gains, ori_gains, damping_ratio, nullspace_stiffness)
        arm.model_ref = model
        _ARMS[key] = arm
    return arm


def _mat_to_quat(arm, xmat9):
    """dm_robotics mat_to_quat of site_xmat.reshape(3, 3), same operations."""
    mat = arm.mat4
    mat[0:3, 0:3] = xmat9.reshape((3, 3))
    q = np.empty((4,), dtype=np.float64)
    t = _trace(mat)
    if t > mat[3, 3]:
        q[0] = t
        q[3] = mat[1, 0] - mat[0, 1]
        q[2] = mat[0, 2] - mat[2, 0]
        q[1] = mat[2, 1] - mat[1, 2]
    else:
        i, j, k = 0, 1, 2
        if mat[1, 1] > mat[0, 0]:
            i, j, k = 1, 2, 0
        if mat[2, 2] > mat[i, i]:
            i, j, k = 2, 0, 1
        t = mat[i, i] - (mat[j, j] + mat[k, k]) + mat[3, 3]
        q[i + 1] = t
        q[j + 1] = mat[i, j] + mat[j, i]
        q[k + 1] = mat[k, i] + mat[i, k]
        q[0] = mat[k, j] - mat[j, k]
    q *= 0.5 / np.sqrt(t * mat[3, 3])
    return q


def _quat_diff_active(source, target):
    """dm_robotics quat_diff_active(source_quat, target_quat) = normalize(quat_mul(target, quat_conj(source)))."""
    # quat_mul's 4x4 matrix and quat_conj hold copies and negations only (exact), built here from Python floats
    w1, x1, y1, z1 = target.tolist()
    qmat = np.array([[w1, -x1, -y1, -z1], [x1, w1, -z1, y1], [y1, z1, w1, -x1], [z1, -y1, x1, w1]], dtype=np.float64)
    s0, s1, s2, s3 = source.tolist()
    conj = np.array([s0, -s1, -s2, -s3], dtype=np.float64)
    quat = np.squeeze(qmat @ np.expand_dims(conj, axis=-1), axis=-1)
    # np.linalg.norm(quat, axis=-1, keepdims=True) for a real array: sqrt(add.reduce(x.conj() * x, axis=(-1,), ...))
    return quat / _sqrt(_add_reduce(quat * quat, axis=(-1,), keepdims=True))


def _quat_to_axisangle(quat):
    """dm_robotics quat_to_axisangle (positive_leading_quat twice, quat_angle, quat_axis), same operations."""
    if quat[0] < 0:  # positive_leading_quat: np.where(tile(q[..., 0:1] < 0), -q, q)
        quat = -quat
    cond = quat[..., 0] < _TOL_ARCCOS
    # official: np.where(cond, arccos(q0, where=cond), arcsin(norm(q[1:]), where=~cond)); only the branch np.where
    # keeps is evaluated here, with the same masked call
    if cond:
        angle = 2 * _arccos(quat[..., 0], where=cond)
    else:
        v = quat[..., 1:]
        angle = 2 * _arcsin(_sqrt(_add_reduce(v * v, axis=(-1,))), where=~cond)
    if angle < _TOL:
        return np.zeros(3)
    axis = quat[..., 1:4]
    return axis / _sqrt(_add_reduce(axis * axis, axis=(-1,), keepdims=True)) * angle


def opspace(model, data, site_id, dof_ids, pos=None, ori=None, joint=None, pos_gains=(200.0, 200.0, 200.0),
            ori_gains=(200.0, 200.0, 200.0), damping_ratio=1.0, nullspace_stiffness=0.5, max_pos_acceleration=None,
            max_ori_acceleration=None, gravity_comp=True):
    if (pos is None or ori is None or joint is None or max_pos_acceleration is not None
            or max_ori_acceleration is not None or not gravity_comp or np.shape(ori) != (4,)):
        return official()(model, data, site_id, dof_ids, pos=pos, ori=ori, joint=joint, pos_gains=pos_gains,
                          ori_gains=ori_gains, damping_ratio=damping_ratio, nullspace_stiffness=nullspace_stiffness,
                          max_pos_acceleration=max_pos_acceleration, max_ori_acceleration=max_ori_acceleration,
                          gravity_comp=gravity_comp)
    arm = _arm(model, site_id, dof_ids, pos_gains, ori_gains, damping_ratio, nullspace_stiffness)
    ids = arm.dof_ids
    x_des = np.asarray(pos)
    quat_des = np.asarray(ori)
    q_des = np.asarray(joint)

    q = data.qpos[ids]
    dq = data.qvel[ids]
    _mj_jacSite(model, data, arm.jacp, arm.jacr, site_id)
    # exactly as the official code builds them: a[:, ids] is F-ordered (3, 7) and the concatenation keeps F order;
    # the layout decides which BLAS call numpy makes, so it must not change
    J_v = arm.jacp[:, ids]
    J_w = arm.jacr[:, ids]
    J = np.concatenate([J_v, J_w], axis=0)

    # position PD
    x_err = data.site_xpos[site_id] - x_des
    dx_err = J_v @ dq
    x_err *= arm.neg_kp_pos
    dx_err *= arm.neg_kd_pos
    ddx = x_err + dx_err

    # orientation PD
    quat = _mat_to_quat(arm, data.site_xmat[site_id])
    if quat @ quat_des < 0.0:
        quat *= -1.0
    w_err = J_w @ dq
    ori_err = _quat_to_axisangle(_quat_diff_active(quat_des, quat))
    ori_err *= arm.neg_kp_ori
    w_err *= arm.neg_kd_ori
    dw = ori_err + w_err

    # task-space inertia
    _mj_fullM(model, arm.M, data.qM)
    M = arm.M.take(arm.m_idx).reshape(len(ids), len(ids))
    M_inv = _inv(M, signature="d->d", extobj=_EXTOBJ)
    Mx_inv = J @ M_inv @ J.T
    if abs(_det(Mx_inv, signature="d->d")) >= 1e-2:
        Mx = _inv(Mx_inv, signature="d->d", extobj=_EXTOBJ)
    else:
        Mx = np.linalg.pinv(Mx_inv, rcond=1e-2)

    ddx_dw = np.concatenate([ddx, dw], axis=0)
    tau = J.T @ Mx @ ddx_dw

    # joint task in the nullspace
    x_err = q - q_des
    x_err *= arm.neg_kp_joint
    dq *= arm.neg_kd_joint
    ddq = x_err + dq
    Jnull = M_inv @ J.T @ Mx
    tau += (arm.eye - J.T @ Jnull.T) @ ddq
    tau += data.qfrc_bias[ids]
    return tau


# ---------------------------------------------------------------------------- check
def _check(n_layouts: int = 2, every: int = 1) -> None:
    """Both controllers on every physics substep of short scripted episodes of both tasks (array_equal)."""
    import time
    from .sim import Sim, hold_row
    all_equal = True
    for task in ("bimanual_hanoi_wide", "bimanual_assembly_wide"):
        sim = Sim(task, fast_controller=False)
        raw = sim.raw
        f_off = official()
        calls = [0, 0]  # compared, mismatches
        t_off = t_fast = 0.0

        def compare(**kw):
            nonlocal t_off, t_fast
            t0 = time.perf_counter()
            a = f_off(**kw)
            t1 = time.perf_counter()
            b = opspace(**kw)
            t2 = time.perf_counter()
            t_off += t1 - t0
            t_fast += t2 - t1
            calls[0] += 1
            if not np.array_equal(a, b) or a.dtype != b.dtype or a.shape != b.shape:
                calls[1] += 1
            return a

        glb = raw.step.__func__.__globals__  # the per-instance globals of the fast-mode step (sim._fast_step)
        glb["opspace"] = compare
        try:
            rng = np.random.default_rng(3)
            for _ in range(n_layouts):
                s0 = sim.reset(sim.draw_layout(rng))
                base = hold_row(s0)
                for t in range(300):
                    r = base.copy()
                    r[2] -= 0.15 * np.sin(np.pi * t / 300)
                    r[25] -= 0.1 * np.sin(np.pi * t / 150)
                    r[3:6] += 0.3 * np.sin(np.pi * t / 100)
                    r[6:22] += 0.4 * np.sin(np.pi * t / 60)
                    if sim.step(r)["done"]:
                        break
        finally:
            glb["opspace"] = f_off
        print(f"{task}: {calls[0]} controller calls compared, {calls[1]} differ; official {1e6 * t_off / calls[0]:.1f} "
              f"us/call, fast {1e6 * t_fast / calls[0]:.1f} us/call")
        all_equal &= calls[1] == 0
    return all_equal


if __name__ == "__main__":
    _check()
