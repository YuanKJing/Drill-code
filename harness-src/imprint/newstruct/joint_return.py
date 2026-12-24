"""Operator joint-space return by actuator commands. Never write robot qpos/qvel."""
import numpy as np


def configuration(sim):
    raw=sim.raw;m=raw._model;d=raw._data
    names=[f'joint{i}_{side}' for side in ('right','left') for i in range(1,8)]
    names+=list(raw._allegro_joint_right_names)+list(raw._allegro_joint_left_names)
    return {'names':names,'qpos':[float(d.qpos[int(m.joint(n).qposadr)]) for n in names]}


def move(sim, target, *, max_steps=600):
    """PD+gravity arm torques, native hand position actuators, 3s interpolation.

    Physics remains live throughout. These are extra operator-return motion steps,
    outside the restored episode clock, explicitly charged by realmode.
    """
    import mujoco
    raw=sim.raw;m=raw._model;d=raw._data
    now=configuration(sim)
    if target['names']!=now['names']:raise ValueError('joint schema changed')
    q0=np.asarray(now['qpos']);goal=np.asarray(target['qpos'],float)
    if goal.shape!=(46,) or not np.isfinite(goal).all():raise ValueError('invalid boundary joints')
    qids=np.array([int(m.joint(n).qposadr) for n in target['names']])
    vids=np.array([int(m.joint(n).dofadr) for n in target['names']])
    aids=np.r_[raw._panda_right_ctrl_ids,raw._panda_left_ctrl_ids]
    hand=raw._allegro_ctrl_ids
    converged=False;hand_integral=np.zeros(32)
    for step in range(max_steps):
        t=min(1.,(step+1)/150);blend=t*t*(3-2*t);desired=q0+blend*(goal-q0)
        for _ in range(raw._n_substeps):
            torque=180*(desired[:14]-d.qpos[qids[:14]])-30*d.qvel[vids[:14]]+d.qfrc_bias[vids[:14]]
            d.ctrl[aids]=np.clip(torque,m.actuator_ctrlrange[aids,0],m.actuator_ctrlrange[aids,1])
            hand_integral=np.clip(hand_integral+4*m.opt.timestep*(desired[14:]-d.qpos[qids[14:]]),-.15,.15)
            d.ctrl[hand]=np.clip(desired[14:]+hand_integral,m.actuator_ctrlrange[hand,0],m.actuator_ctrlrange[hand,1])
            mujoco.mj_step(m,d)
        err=np.abs(d.qpos[qids]-goal)
        if step>=149 and max(err[:14])<.005 and max(err[14:])<.03 and max(abs(d.qvel[vids]))<.03:
            converged=True;break
    refresh_observation(sim)
    return dict(enabled=True,steps=step+1,converged=converged,arm_max_error=float(max(err[:14])),
                hand_max_error=float(max(err[14:])),max_velocity=float(max(abs(d.qvel[vids]))),
                method='actuator_pd_gravity_interpolated_no_robot_state_copy')


def refresh_observation(sim):
    """Refresh wrapper RGB/proprio after direct actuator physics, without motion."""
    import mujoco
    mujoco.mj_forward(sim.raw._model,sim.raw._data)
    obs=sim.raw._compute_observation()
    import gymnasium as gym
    wrapped=sim.env.env;adapters=[]
    if '_env' in vars(wrapped):wrapped=wrapped._env  # RAX's observation tap
    while isinstance(wrapped,gym.Wrapper):
        if isinstance(wrapped,gym.ObservationWrapper):adapters.append(wrapped)
        wrapped=wrapped.env
    for adapter in reversed(adapters):obs=adapter.observation(obs)
    sim.env._update_raw_obs(obs)
    sim.env.obs=sim.env._process_obs(obs)
    tap=sim.env.env
    if hasattr(tap,'last_obs'):
        tap.last_obs=obs
        success,_=sim.raw._compute_success_metrics()
        tap.last_info={**tap.last_info,'succeed':bool(success)}
