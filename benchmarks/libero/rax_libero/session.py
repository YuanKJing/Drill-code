"""LIBERO-PRO simulator session (RAX backend 'libero', jmy 2026-12-10): one episode per process.

Same RPC ops, operator files and rest-state protocol as services/robotwin/session.py (metadata, reset, observe,
chunk_step, hold, rest, finish_pilot; reset.json, operator_state.json, evaluation_outcome.json, summary.json,
sensors.mp4). Runs in LIBERO-PRO's venv (+ msgpack) with LIBERO_CONFIG_PATH set.

A row is [gripper-centre xyz, quaternion wxyz, gripper] in the world frame. It is executed by a servo loop on LIBERO's
own controller (OSC_POSE, delta inputs, 20 Hz): every control step the remaining pose error, clipped to the
controller's input range, is the delta command; the row ends when the pose has converged (5 mm, 0.05 rad, arm still,
gripper done) or after ROW_MAX_CONTROL_STEPS. Gripper < 0.5 closes, >= 0.5 opens (LIBERO's gripper is binary).
One row counts one step of the step limit. Success is LIBERO's _check_success (the BDDL goal predicates); formal
episodes end at the first control step where it holds. Real mode (exploration): as RoboTwin's, one end label.
Rest states (practice): MuJoCo's full state (time, qpos, qvel; the model has no actuator activations), the fixture
placements (body poses LIBERO samples per layout) and the gripper's command state, restored exactly, also on
another layout of the same task.
"""
from __future__ import annotations

import json
import os
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from services.libero import tasks as T
from services.simulator.io import RejectedBeforeAction, action_execution_scope, reject_unless, require, write_json

SCHEMA = "libero_operator_state_v1"
OPERATOR_FIXED_S, OPERATOR_PER_OBJECT_S, ARMS_RETURN_S, JUDGE_S = 10.0, 6.0, 2.0, 3.0  # as RoboTwin's operator
FRAME_STRIDE = T.FRAME_STRIDE
STILL, JOINT_STILL = 0.02, 0.05          # m/s for free objects, rad/s or m/s for doors, drawers, knobs
POS_TOL, ROT_TOL = 0.005, 0.05           # row convergence
ROBOT_PREFIXES = ("robot0_", "gripper0_", "mount0_")


def make_env(task):
    from libero.libero.envs import OffScreenRenderEnv
    return OffScreenRenderEnv(bddl_file_name=str(T.bddl(task)), camera_names=list(T.CAMERAS),
                              camera_heights=T.IMAGE_SIZE, camera_widths=T.IMAGE_SIZE, camera_depths=True,
                              use_camera_obs=False, ignore_done=True,
                              render_gpu_device_id=int(os.environ.get("MUJOCO_EGL_DEVICE_ID", "0")))


def fixed_bodies(sim):
    """Bodies attached to the world without joints (fixtures, table): LIBERO places them per layout via body_pos."""
    m = sim.model
    return [m.body_id2name(i) for i in range(1, m.nbody) if m.body_parentid[i] == 0 and m.body_jntnum[i] == 0]


def official_init_states(task):
    import torch
    return torch.load(T.init_states_file(task), weights_only=False)


def demo_start(task, k, names):
    """Demonstration k's fixture placements (from its recorded model) and first simulator state."""
    import h5py
    with h5py.File(T.dataset(task), "r") as f:
        g = f[f"data/demo_{int(k)}"]
        xml, state = g.attrs["model_file"], np.asarray(g["states"][0], dtype=np.float64)
    bodies = {b.get("name"): b for b in ET.fromstring(xml).iter("body")}
    # LIBERO never moves a scene's table between layouts; LIVING_ROOM_SCENE6's recorded models give the table another
    # body frame (its region sites then land 0.5 m off), so the table stays as this model builds it (jmy 12-10)
    fixtures = {n: ([float(v) for v in bodies[n].get("pos", "0 0 0").split()],
                    [float(v) for v in bodies[n].get("quat", "1 0 0 0").split()]) for n in names
                if n in bodies and not n.endswith("table")}
    return fixtures, state


def quat_matrix(q):
    w, x, y, z = np.asarray(q, dtype=np.float64) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def matrix_quat(m):
    from scipy.spatial.transform import Rotation as R
    x, y, z, w = R.from_matrix(m).as_quat()
    return [float(w), float(x), float(y), float(z)]


def rotvec(m):
    from scipy.spatial.transform import Rotation as R
    return R.from_matrix(m).as_rotvec()


class LiberoSession:
    def __init__(self, output, task, collection, *, include_depth, real_mode=False):
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.task = task
        self.info = T.task_info(task)
        self.collection = int(collection)
        self.episode_mode = {T.FORMAL_COLLECTION: "formal", T.DEMO_COLLECTION: "demonstration"}.get(self.collection, "exploration")
        self.include_depth = bool(include_depth)
        self.real_mode = bool(real_mode) and self.collection != T.FORMAL_COLLECTION
        self.cameras = list(T.CAMERAS)
        self.step_limit = T.step_limit(task)
        self.env = None
        self.episode_id = self.episode_dir = self.layout_id = self.seed = None
        self.step_id = 0
        self.terminated = self.success = False
        self.truncated = False  # set by services.simulator.rpc on a wall timeout (its serve contract)
        self.invalid_reason = self.finish_reason = None
        self.obs = self.video = self.last_row = None
        self.instruction = self.info["prompt"]
        self.rests, self.charges, self.control_steps = {}, None, 0
        self.metadata = {
            "task": task, "benchmark": "libero", "official_task": self.info["official"],
            "instruction": self.instruction, "cameras": self.cameras, "native_step_limit": self.step_limit,
            "action_dim": T.ACTION_DIM, "state_dim": T.STATE_DIM, "depth": self.include_depth,
            "frame_stride": FRAME_STRIDE, "episode_mode": self.episode_mode, "embodiment": "one 7-joint arm, parallel gripper, operational-space control"}

    # ------------------------------------------------------------- simulator access
    @property
    def sim(self):
        return self.env.env.sim

    @property
    def robot(self):
        return self.env.env.robots[0]

    def _ee(self):
        sid = self.sim.model.site_name2id(self.robot.gripper.important_sites["grip_site"])
        return self.sim.data.site_xpos[sid].copy(), self.sim.data.site_xmat[sid].reshape(3, 3).copy()

    def _opening(self):
        q = self.sim.data.qpos[self.robot._ref_gripper_joint_pos_indexes]
        return float(np.clip((q[0] - q[1]) / 0.08, 0.0, 1.0))

    def _scene_joints(self):
        """{object: [(joint type, qpos address, qvel address)]} for every non-robot joint, by its root body."""
        m, out = self.sim.model, {}
        for j in range(m.njnt):
            if m.joint_id2name(j).startswith(ROBOT_PREFIXES):
                continue
            b = m.jnt_bodyid[j]
            while m.body_parentid[b] != 0:
                b = m.body_parentid[b]
            out.setdefault(m.body_id2name(b), []).append((int(m.jnt_type[j]), int(m.jnt_qposadr[j]), int(m.jnt_dofadr[j])))
        return out

    def _still(self):
        v = self.sim.data.qvel
        return all((np.linalg.norm(v[d:d + 3]) < STILL) if t == 0 else (abs(v[d]) < JOINT_STILL)
                   for joints in self._scene_joints().values() for t, _, d in joints)

    def _commanded_open(self):
        """The gripper's integrated command: robosuite keeps [+1, -1] fully open, [-1, +1] fully closed."""
        return float(self.robot.gripper.current_action[0]) > 0

    def _gripper_open(self):
        return bool(self.robot.gripper.current_action[0] >= 1.0 - 1e-6 and self._opening() >= 0.9)

    def _at_rest(self):
        return self._gripper_open() and self._still()

    # ------------------------------------------------------------- observation
    def _state(self):
        p, m = self._ee()
        return [*map(float, p), *matrix_quat(m), self._opening(), 1.0 if self._commanded_open() else 0.0,
                *map(float, self.sim.data.qpos[self.robot._ref_joint_pos_indexes])]

    def _render(self):
        c = self.cameras[0]
        rgb, depth = self.sim.render(width=T.IMAGE_SIZE, height=T.IMAGE_SIZE, camera_name=c, depth=True)
        m = self.sim.model
        near, far = m.vis.map.znear * m.stat.extent, m.vis.map.zfar * m.stat.extent
        linear = near / (1.0 - np.asarray(depth, dtype=np.float64) * (1.0 - near / far))
        return np.ascontiguousarray(rgb[::-1, :, :3]).astype(np.uint8), np.ascontiguousarray(linear[::-1]).astype(np.float32)

    def _calibration(self):
        m, d = self.sim.model, self.sim.data
        intrinsics, poses = {}, {}
        for c in self.cameras:
            cid = m.camera_name2id(c)
            f = 0.5 * T.IMAGE_SIZE / np.tan(np.radians(float(m.cam_fovy[cid])) / 2)
            intrinsics[c] = {"matrix": [[f, 0.0, T.IMAGE_SIZE / 2], [0.0, f, T.IMAGE_SIZE / 2], [0.0, 0.0, 1.0]],
                             "width": T.IMAGE_SIZE, "height": T.IMAGE_SIZE}
            poses[c] = {"position_m": d.cam_xpos[cid].tolist(), "quaternion_wxyz": matrix_quat(d.cam_xmat[cid].reshape(3, 3)),
                        "frame": "world", "convention": "OpenGL camera: looks along -Z, +Y up; image row 0 at the top"}
        return intrinsics, poses

    def _agent_observation(self, *, depth=None):
        depth = self.include_depth if depth is None else depth
        rgb, d = self._render()
        obs = {self.cameras[0]: rgb, "state": self._state(), "instruction": self.instruction, "step_id": int(self.step_id)}
        if depth and self.include_depth:
            obs[f"{self.cameras[0]}_depth_m"] = d
            obs["camera_intrinsics"], obs["camera_poses"] = self._calibration()
        return obs

    # ----------------------------------------------------------------- episode
    def _set_scene(self, fixtures, state, gripper_action=None):
        m = self.sim.model
        for name, (pos, quat) in fixtures.items():
            i = m.body_name2id(name)
            m.body_pos[i], m.body_quat[i] = pos, quat
        self.sim.set_state_from_flattened(np.asarray(state, dtype=np.float64))
        if gripper_action is not None:
            self.robot.gripper.current_action = np.asarray(gripper_action, dtype=np.float64).copy()
        self.sim.forward()
        self.env.env._post_process()

    def _fixtures(self):
        m = self.sim.model
        return {n: (m.body_pos[m.body_name2id(n)].tolist(), m.body_quat[m.body_name2id(n)].tolist()) for n in fixed_bodies(self.sim)}

    def _settle(self):
        """Gripper opens and the scene settles, holding the arm (LIBERO's evaluations wait 10 steps first)."""
        low, high = T.SETTLE_CONTROL_STEPS
        hold = np.zeros(7); hold[6] = -1.0
        for k in range(high):
            self.env.step(hold)
            if k + 1 >= low and self._at_rest():
                break

    def reset(self, layout_id, source="agent", policy_version="mcp"):
        require(self.episode_id is None, "One fresh episode per process; no reset")
        T.check_collection(self.collection, layout_id)
        started = time.monotonic()
        self.layout_id = int(layout_id)
        self.env = make_env(self.task)
        if self.collection == T.DEMO_COLLECTION:  # the human demonstration's own start (fixtures and state)
            self.seed = None
            self.env.seed(0)
            self.env.reset()
            self._set_scene(*demo_start(self.task, self.layout_id, fixed_bodies(self.sim)))
        elif self.collection == T.FORMAL_COLLECTION:  # LIBERO's official initial state k, set as its evaluation does
            self.seed = None
            self.env.seed(0)
            self.env.reset()
            self.env.set_init_state(official_init_states(self.task)[self.layout_id])
        else:
            self.seed = T.SEED_BASE[self.collection] + self.layout_id
            self.env.seed(self.seed)
            self.env.reset()
        self._settle()
        self.rests = {}
        self.charges = {"motion_s": 0.0, "operator_s": OPERATOR_FIXED_S + OPERATOR_PER_OBJECT_S * len(self._movable()),
                        "restores": 0, "objects_replaced": 0, "rows": 0, "judgements": 0}
        self.control_steps = 0
        self.episode_id = f"{self.task}_{self.episode_mode}_{self.layout_id}_{uuid.uuid4().hex[:8]}"
        self.episode_dir = self.output / self.episode_id
        self.episode_dir.mkdir(parents=True)
        self.step_id = 0
        self._open_video()
        self.obs = self._agent_observation()
        self._write_video_frame()
        write_json(self.output / "reset.json", {
            "episode_id": self.episode_id, "task": self.task, "official_task": self.info["official"],
            "collection": self.collection, "layout_id": self.layout_id, "seed": self.seed, "source": source,
            "policy_version": policy_version, "native_step_limit": self.step_limit, "instruction": self.instruction,
            "reset_seconds": round(time.monotonic() - started, 3), "started_at_unix_s": time.time()})
        (self.output / "reset.json").chmod(0o600)
        self._write_operator_state()
        if T.protocol().get("keep_episode_starts") and self.real_mode and self.episode_mode == "exploration":
            try:  # the operator keeps every exploration layout's start (a kept start for practice)
                self.rest("store", f"ep{self.layout_id}s0")
            except Exception:  # noqa: BLE001 - not at rest yet: no kept start for this layout
                pass
        return {"episode_id": self.episode_id, "step_id": 0, "native_step_limit": self.step_limit}

    def _open_video(self):
        import imageio
        self.video = imageio.get_writer(str(self.output / "sensors.mp4"), fps=2, codec="libx264",
                                        pixelformat="yuv420p", macro_block_size=16,
                                        output_params=["-movflags", "+faststart"])

    def _write_video_frame(self):
        if self.video is not None:
            self.video.append_data(self.obs[self.cameras[0]])

    def _close_video(self):
        if self.video is not None:
            try:
                self.video.close()
            finally:
                self.video = None

    def _control(self, row, *, min_steps=1, max_steps=T.ROW_MAX_CONTROL_STEPS):
        """Servo the gripper centre to the row's pose with LIBERO's controller; True when success ended the episode."""
        p_t, R_t = np.asarray(row[:3]), quat_matrix(row[3:7])
        close = row[7] < 0.5
        out_max = np.asarray(self.robot.controller.output_max, dtype=np.float64)
        for k in range(max_steps):
            p, R = self._ee()
            a = np.zeros(7)
            a[:3] = np.clip((p_t - p) / out_max[:3], -1, 1)
            a[3:6] = np.clip(rotvec(R_t @ R.T) / out_max[3:6], -1, 1)
            a[6] = 1.0 if close else -1.0
            _, _, done, _ = self.env.step(a)
            self.control_steps += 1
            if done and not self.real_mode:
                return True
            if k + 1 >= min_steps and self._converged(p_t, R_t, close):
                return False
        return False

    def _converged(self, p_t, R_t, close):
        p, R = self._ee()
        d = self.sim.data
        g = self.robot.gripper.current_action[0]
        return bool(np.linalg.norm(p_t - p) < POS_TOL and np.linalg.norm(rotvec(R_t @ R.T)) < ROT_TOL
                    and np.abs(d.qvel[self.robot._ref_joint_vel_indexes]).max() < JOINT_STILL
                    and abs(g) >= 1.0 - 1e-6 and (g > 0) != close
                    and np.abs(d.qvel[self.robot._ref_gripper_joint_vel_indexes]).max() < 0.01)

    def _env_step(self, row, *, hold=False):
        row = np.asarray(row, dtype=np.float64).copy()
        n = np.linalg.norm(row[3:7]); reject_unless(n > 1e-6, "the quaternion must be non-zero"); row[3:7] /= n
        row[7] = float(np.clip(row[7], 0.0, 1.0))
        steps = T.HOLD_CONTROL_STEPS
        succeeded = self._control(row, min_steps=steps if hold else 1, max_steps=steps if hold else T.ROW_MAX_CONTROL_STEPS)
        self.last_row = row.tolist()
        self.step_id += 1
        if self.real_mode:
            self.terminated = self.step_id >= self.step_limit
            if self.terminated:
                self.success = self._final_label()
                self._end_progress = self.progress()
        else:
            self.success = bool(self.success or succeeded)
            self.terminated = bool(self.success or self.step_id >= self.step_limit)
        self.obs = self._agent_observation()
        self._write_video_frame()
        return self.terminated

    def _execute(self, rows, *, kind, hold=False):
        require(not (self.terminated or self.truncated), "Episode already ended")
        frames, steps = [], []
        for row in rows:
            ended = self._env_step(row, hold=hold)
            if self.charges is not None:
                self.charges["rows"] += 1
            steps.append({"step_id": self.step_id, "executed_action": self.last_row, "terminated": self.terminated,
                          "truncated": self.truncated, **({"success": self.success} if ended else {})})
            frames.append(self.obs if ended else {k: v for k, v in self.obs.items() if not k.endswith("_depth_m")})
            if ended:
                break
        if self.terminated:
            self._write_summary("terminal")
        else:
            self._write_operator_state()
        return {"episode_id": self.episode_id, "step_id": self.step_id, "kind": kind,
                "frame_stride": FRAME_STRIDE, "frame_count": len(frames), "frames": frames, "steps": steps,
                "terminated": self.terminated, "truncated": self.truncated,
                **({"success": self.success} if self.terminated else {})}

    def chunk_step(self, actions):
        matrix = np.asarray(actions, dtype=np.float64)
        reject_unless(matrix.ndim == 2 and matrix.shape[1] == T.ACTION_DIM and 1 <= len(matrix) <= T.MAX_ACTION_ROWS,
                      f"actions must be 1..{T.MAX_ACTION_ROWS} rows of {T.ACTION_DIM} numbers")
        reject_unless(bool(np.isfinite(matrix).all()), "actions must be finite")
        return self._execute(iter(matrix), kind="official_actions")

    def hold(self, steps):
        reject_unless(type(steps) is int and steps >= 1, "steps must be a positive integer")
        if self.last_row is None:  # the measured pose with the current gripper command
            s = self.obs["state"]
            self.last_row = [*s[0:7], 1.0 if self._commanded_open() else 0.0]
        return self._execute((list(self.last_row) for _ in range(steps)), kind="hold", hold=True)

    # ---------------------------------------------------------- operator files
    def _write_operator_state(self, reason=None):
        if self.episode_id is None:
            return
        state = {"schema": SCHEMA, "simulator_pid": os.getpid(), "updated_at_unix_s": time.time(),
                 "benchmark": "libero", "task": self.task, "official_task": self.info["official"],
                 "instruction": self.instruction, "episode_id": self.episode_id, "collection": self.collection,
                 "layout_id": self.layout_id, "seed": self.seed, "episode_mode": self.episode_mode,
                 "step_id": int(self.step_id), "episode_step_limit": self.step_limit, "step_limit_enforced": True,
                 "control_steps": int(self.control_steps),
                 "observation_file": f"{self.episode_id}/live.npz", "cameras": self.cameras, "reason": reason,
                 "charges": self._charges(), "end_progress": getattr(self, "_end_progress", None),
                 "reward": {"native_success": bool(self.success) if self.terminated or not self.real_mode else None,
                            "native_reward": 1.0 if self.success else 0.0,
                            "native_score_percent": 100.0 if self.success else 0.0,
                            "terminated": bool(self.terminated), "truncated": bool(self.truncated),
                            "valid_for_success_rate": bool(self.terminated and not self.invalid_reason)}}
        live = self.episode_dir / "live.npz"
        with open(live.with_suffix(".tmp"), "wb") as stream:
            np.savez(stream, **{c: self.obs[c] for c in self.cameras if c in self.obs})
        live.with_suffix(".tmp").replace(live)
        write_json(self.output / "operator_state.json", state)
        (self.output / "operator_state.json").chmod(0o600)

    def _write_summary(self, reason):
        if self.episode_id is None:
            return
        reason = self.finish_reason or reason
        complete = bool(self.terminated)
        eligible = complete and not self.invalid_reason
        write_json(self.output / "evaluation_outcome.json", {
            "complete": complete, "valid_for_success_rate": eligible,
            "native_success": self.success if eligible else None,
            "native_score": None if self.invalid_reason else (1.0 if self.success else 0.0),
            "valid_for_score": not self.invalid_reason, "score_source": "libero_check_success",
            "invalid_reason": self.invalid_reason, "status": "native_completed" if eligible else "incomplete",
            "reason": reason, "end_reason": "task_complete" if self.success else ("step_limit" if self.terminated else None),
            "native_control_steps": self.step_id, "episode_step_limit": self.step_limit, "step_limit_enforced": True,
            "controller_steps": int(self.control_steps)})
        write_json(self.output / "summary.json", {
            "episode_id": self.episode_id, "step_id": self.step_id, "success": self.success,
            "terminated": self.terminated, "truncated": self.truncated, "complete": complete, "reason": reason,
            "no_rollback": True, "collection": self.collection, "layout_id": self.layout_id, "seed": self.seed,
            "episode_mode": self.episode_mode, "controller_steps": int(self.control_steps)})
        self._write_operator_state(reason=reason)
        done, of = self.progress() if self.env is not None else (None, None)
        write_json(self.output / "private_goal_report.json", {
            "schema": "libero_goal_report_v1", "episode_id": self.episode_id, "task": self.task, "seed": self.seed,
            "reason": reason, "step_id": int(self.step_id), "success": bool(self.success), "goals_done": done,
            "goals": of, "goal_state": [list(g) for g in self.env.env.parsed_problem["goal_state"]] if self.env else None})
        (self.output / "private_goal_report.json").chmod(0o600)

    # ------------------------------------------------- rest states (practice)
    def _charges(self):
        if self.charges is None:
            return None
        motion = round(self.control_steps * T.CONTROL_SECONDS, 3)
        return {**self.charges, "motion_s": motion, "total_s": round(motion + self.charges["operator_s"], 3)}

    def _movable(self):
        return self._scene_joints()

    def _poses(self):
        q = self.sim.data.qpos
        return {name: np.concatenate([q[a:a + (7 if t == 0 else 1)] for t, a, _ in joints])
                for name, joints in self._scene_joints().items()}

    def _moved(self, a, b, joints):
        o = 0
        for t, _, _ in joints:
            n = 7 if t == 0 else 1
            x, y = a[o:o + n], b[o:o + n]
            if t == 0:
                angle = 2 * np.degrees(np.arccos(min(1.0, abs(float(np.dot(x[3:], y[3:]) / np.linalg.norm(x[3:]) / np.linalg.norm(y[3:]))))))
                if np.linalg.norm(x[:3] - y[:3]) > 0.005 or angle > 3:
                    return True
            elif abs(float(x[0] - y[0])) > 0.01:
                return True
            o += n
        return False

    def rest(self, op, name, target=None):
        """Practice support, as services/robotwin/session.py: `store` the current rest state (objects still, the gripper
        open); `restore` it as an operator would (objects that moved are put back, the arm returns; charged as
        operator time); `judge` the sub-goals done; `list` the stored names. The stored content is never returned."""
        reject_unless(self.real_mode and self.episode_mode == "exploration", "Rest states exist only in exploration episodes")
        require(not (self.terminated or self.truncated), "Episode already ended")
        store = self._rest_store()
        if op == "list":
            kept = sorted(q.stem for q in store.glob("*.json")) if store else []
            return {"rests": sorted(self.rests), "kept_across_episodes": kept, "charges": self._public_charges()}
        if op == "judge":
            return self.judge(target)
        if op == "practiced":
            self.charges["practice_runs"] = self.charges.get("practice_runs", 0) + 1
            self._write_operator_state()
            return {"practice_runs_this_episode": self.charges["practice_runs"], "charges": self._public_charges()}
        if op == "store":
            reject_unless(self._gripper_open(), "A rest state needs the gripper open (no object in the hand)")
            reject_unless(self._still(), "Objects are still moving; hold first")
            reject_unless(len(self.rests) < 20 or name in self.rests or store, "At most 20 rest states per episode")
            self.rests[name] = {"seed": self.seed, "layout_id": self.layout_id, "collection": self.collection,
                                "step": int(self.step_id), "last_row": self.last_row,
                                "state": self.env.get_sim_state().tolist(), "fixtures": self._fixtures(),
                                "gripper_action": self.robot.gripper.current_action.tolist()}
            if store:  # kept for the whole session: the operator can set this scene up again in a later episode
                reject_unless(len(list(store.glob("*.json"))) < 300 or (store / f"{name}.json").exists(), "At most 300 kept rest states")
                write_json(store / f"{name}.json", self.rests[name])
            return {"stored": name, "rests": sorted(self.rests), "charges": self._public_charges()}
        kept = store / f"{name}.json" if store else None
        r = json.loads(kept.read_text()) if kept and kept.is_file() else None
        reject_unless(op == "restore" and (name in self.rests or r is not None),
                      f"Unknown rest state {name!r}; stored: {sorted(self.rests)}")
        saved = self.rests.get(name) or r
        if r is not None and name not in self.rests:
            self.rests[name] = saved = r
        switched = (saved["layout_id"], saved["collection"]) != (self.layout_id, self.collection)
        joints, before = self._scene_joints(), self._poses()
        placed = saved.setdefault("placed", None)  # where the objects were last put (stored or last restore)
        self._set_scene(saved["fixtures"] if switched else {}, saved["state"], saved["gripper_action"])
        after = self._poses()
        reference = {k: np.asarray(v) for k, v in placed.items()} if placed else after
        moved = [k for k in joints if self._moved(before[k], reference[k], joints[k])]
        if moved and not T.protocol().get("restore_exact"):  # placement error by hand on the objects put back
            rng, q = np.random.default_rng(), self.sim.data.qpos.copy()
            for k in moved:
                for t, a, _ in joints[k]:
                    if t == 0:
                        q[a:a + 2] += np.clip(rng.normal(0, 0.01, 2), -0.025, 0.025)
                        yaw = np.radians(np.clip(rng.normal(0, 5), -12, 12))
                        dq = np.array([np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)])
                        w, x, y, z = dq; Q = q[a + 3:a + 7]
                        q[a + 3:a + 7] = [w * Q[0] - z * Q[3], w * Q[1] - z * Q[2], w * Q[2] + z * Q[1], w * Q[3] + z * Q[0]]
            self.sim.data.qpos[:] = q
            self.sim.forward()
            hold = np.zeros(7); hold[6] = -1.0
            for _ in range(T.HOLD_CONTROL_STEPS):  # 0.5 s of settling, not charged as motion
                self.env.step(hold)
            saved["placed"] = {k: v.tolist() for k, v in self._poses().items()}
        if switched:  # setting up another layout moves every object (as RoboTwin's operator charge)
            self.layout_id, self.seed, self.collection = saved["layout_id"], saved["seed"], saved["collection"]
            moved = list(joints)
        n = len(moved)
        self.charges["operator_s"] += (OPERATOR_FIXED_S + OPERATOR_PER_OBJECT_S * n) if n else ARMS_RETURN_S
        self.charges["restores"] += 1
        self.charges["objects_replaced"] += n
        self.step_id, self.last_row = saved["step"], saved["last_row"]
        self.obs = self._agent_observation()
        self._write_video_frame()
        self._write_operator_state()
        return {"restored": name, "objects_put_back": n, "episode_id": self.episode_id, "step_id": self.step_id,
                "charges": self._public_charges()}

    def _rest_store(self):
        path = T.protocol().get("rest_store")
        if not path:
            return None
        Path(path).mkdir(parents=True, exist_ok=True)
        return Path(path)

    def progress(self):
        """How many of the task's goal predicates hold (LIBERO's own predicates; operator side)."""
        e = self.env.env
        goals = e.parsed_problem["goal_state"]
        return int(sum(bool(e._eval_predicate(g)) for g in goals)), len(goals)

    def judge(self, target):
        """The operator's end-of-segment judgement (3 s): ok when at least `target` goal predicates hold and the scene
        is at rest (objects still, the gripper open). Waits up to 1 s for a moving scene to settle (charged as motion)."""
        reject_unless(type(target) is int and target >= 0, "judge needs an integer target (sub-goals done)")
        row = self.last_row or [*self.obs["state"][0:7], 1.0]
        for _ in range(int(1.0 / T.CONTROL_SECONDS)):
            if self._at_rest() or not self._gripper_open():
                break
            self._control(np.asarray(row, dtype=np.float64), min_steps=1, max_steps=1)
        done, total = self.progress()
        rest = self._at_rest()
        self.charges["operator_s"] += JUDGE_S
        self.charges["judgements"] += 1
        self.obs = self._agent_observation()
        self._write_operator_state()
        return {"ok": bool(done >= target and rest), "progress": int(done), "of": int(total), "target": int(target),
                "rest": rest, "grippers_open": self._gripper_open(), "charges": self._public_charges()}

    def _public_charges(self):
        c = self._charges() or {}
        return {"robot_seconds_this_episode": c.get("total_s"), "restores_this_episode": c.get("restores"),
                "rows_this_episode": c.get("rows")}

    def _final_label(self):
        return bool(self.env.env._check_success())

    def finish(self, reason):
        self.finish_reason = self.finish_reason or reason
        if self.real_mode and not self.terminated and self.env is not None and self.episode_id is not None:
            self.success, self.terminated = self._final_label(), True  # the one end-of-episode label
            self._end_progress = self.progress()
        self._write_summary(reason)
        self._close_video()
        return {"episode_id": self.episode_id, "step_id": self.step_id, "reason": reason}

    def close(self):
        self._close_video()
        if self.env is not None:
            try:
                self.env.close()
            except Exception:  # noqa: BLE001
                pass
            self.env = None

    # --------------------------------------------------------------- dispatch
    def _check_identity(self, episode_id, step_id):
        require(self.episode_id is not None, "No active episode")
        reject_unless(episode_id == self.episode_id, "Stale episode")
        reject_unless(int(step_id) == self.step_id, f"Stale step: {step_id} != {self.step_id}")

    def dispatch(self, op, args):
        with action_execution_scope(self, op):
            return self._dispatch(op, args)

    def _dispatch(self, op, args):
        if op == "metadata":
            return self.metadata
        if op == "reset":
            return self.reset(**args)
        if op == "finish_pilot":
            require(args["episode_id"] == self.episode_id, "Stale episode")
            return self.finish(str(args.get("reason", "finish")))
        self._check_identity(args["episode_id"], args["step_id"])
        data = {k: v for k, v in args.items() if k not in ("episode_id", "step_id")}
        if op == "observe":
            return self.obs
        if op == "chunk_step":
            return self.chunk_step(data["actions"])
        if op == "hold":
            return self.hold(int(data["steps"]))
        if op == "rest":
            return self.rest(str(data["action"]), str(data.get("name") or "start"), data.get("target"))
        raise RejectedBeforeAction(f"Unknown op: {op}")
