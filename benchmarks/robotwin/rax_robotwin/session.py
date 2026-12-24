"""RoboTwin 2.0 simulator session (RAX backend 'robotwin', jmy 2026-11-15): one episode per process.

Same RPC ops and operator files as services/maniskill/session.py (metadata, reset, observe, chunk_step, hold,
finish_pilot; reset.json, operator_state.json, evaluation_outcome.json, summary.json, sensors.mp4). Runs only in
runtime/envs/robotwin with the working directory at the RoboTwin root (its assets are loaded by relative paths).

Episode protocol as the official evaluation (script/eval_policy.py, as RoboDawn's harness): a layout's seed is used only
if RoboTwin's expert solves it, and the expert runs on the same task object right before the policy episode (some
tasks set attributes in play_once that check_success reads). Rows are RoboTwin end-effector actions (both wrists'
xyz + quaternion wxyz + gripper 0..1, world frame); each row is one `take_action(row, 'ee')`: a planned motion that
counts one step of the official per-task step limit. The episode ends at the first success or at the limit.
Real mode (jmy 2026-11-21, exploration and rehearsals only; formal episodes stay official): success does not end the
episode and is never reported while it runs; the episode ends at the limit or when it is finished, and only then
receives one binary label from the final state (an operator judging the scene at the end).
"""
from __future__ import annotations

import fcntl
import importlib
import json
import os
import time
import uuid
from pathlib import Path

import numpy as np

from services.robotwin import tasks as T
from services.simulator.io import RejectedBeforeAction, action_execution_scope, reject_unless, require, write_json

SCHEMA = "robotwin_operator_state_v1"
# Charged time (jmy 2026-11-24, ywang's operator rule in seconds): an operator restore costs a fixed part plus a part
# per object put back; when nothing moved, the arms return by themselves.
OPERATOR_FIXED_S, OPERATOR_PER_OBJECT_S, ARMS_RETURN_S, JUDGE_S = 10.0, 6.0, 2.0, 3.0
FRAME_STRIDE = T.FRAME_STRIDE


def _articulated(a):
    from envs.utils.actor_utils import ArticulationActor
    return isinstance(a, ArticulationActor)


def _speeds(objects):
    """Linear speeds of the rigid objects' bodies and joint speeds of the articulated fixtures (jmy 12-10)."""
    out = []
    for a in objects.values():
        if _articulated(a):
            out += [abs(float(v)) for v in a.get_qvel()]
        else:
            out += [float(np.linalg.norm(c.get_linear_velocity())) for c in a.actor.get_components()
                    if type(c).__name__ == "PhysxRigidDynamicComponent"]
    return out


def _task_args(name, config, *, depth):
    import yaml
    from envs import CONFIGS_PATH
    with open(Path(CONFIGS_PATH) / f"{config}.yml", encoding="utf-8") as f:
        args = yaml.safe_load(f)
    args.update(task_name=name, task_config=config, ckpt_setting="rax", policy_name="rax")
    with open(Path(CONFIGS_PATH) / "_embodiment_config.yml", encoding="utf-8") as f:
        kinds = yaml.safe_load(f)
    with open(Path(CONFIGS_PATH) / "_camera_config.yml", encoding="utf-8") as f:
        cameras = yaml.safe_load(f)
    head = args["camera"]["head_camera_type"]
    args["head_camera_h"], args["head_camera_w"] = cameras[head]["h"], cameras[head]["w"]
    (kind,) = args["embodiment"]
    robot_file = kinds[kind]["file_path"]
    with open(Path(robot_file) / "config.yml", encoding="utf-8") as f:
        embodiment = yaml.safe_load(f)
    args.update(left_robot_file=robot_file, right_robot_file=robot_file, dual_arm_embodied=True,
                left_embodiment_config=embodiment, right_embodiment_config=embodiment,
                eval_mode=True, render_freq=0, eval_video_save_dir=None, eval_video_log=False, collect_data=False)
    args["camera"].update(collect_head_camera=True, collect_wrist_camera=True)
    args["data_type"].update(rgb=True, depth=bool(depth), endpose=True, qpos=True, pointcloud=False,
                             third_view=False, mesh_segmentation=False, actor_segmentation=False)
    return args


def _make_env(name):
    return getattr(importlib.import_module(f"envs.{name}"), name)()


def _expert(env, seed, args):
    """RoboTwin's expert on `seed`: (solved, info). Leaves the env closed."""
    from envs.utils.create_actor import UnStableError
    try:
        env.setup_demo(now_ep_num=0, seed=seed, is_test=True, **args)
        out = env.play_once()
        ok = bool(env.plan_success and env.check_success())
    except UnStableError:
        ok, out = False, {}
    except Exception:  # noqa: BLE001 - an unsolvable seed, as the official protocol treats it
        ok, out = False, {}
    finally:
        try:
            env.close_env()
        except Exception:  # noqa: BLE001
            pass
    return ok, (out.get("info", {}) if isinstance(out, dict) else {})


def valid_seed(name, config, collection, layout_id, args):
    """The layout's seed: the layout_id-th expert-solved seed from SEED_BASE[collection] (cached, locked)."""
    cache_dir = Path(os.environ.get("ROBOTWIN_SEED_CACHE", T.ROOT.parent / "robotwin-seed-cache"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{name}__{config}__c{collection}.json"
    with open(path.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cache = json.loads(path.read_text()) if path.exists() else {"seeds": [], "next": T.SEED_BASE[collection]}
        env = None
        while len(cache["seeds"]) <= layout_id:
            env = env or _make_env(name)
            seed = int(cache["next"])
            ok, _ = _expert(env, seed, args)
            cache["next"] = seed + 1
            if ok:
                cache["seeds"].append(seed)
            path.with_suffix(".tmp").write_text(json.dumps(cache))
            path.with_suffix(".tmp").replace(path)
        return int(cache["seeds"][layout_id])


def _quat_matrix(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


class RobotwinSession:
    def __init__(self, output, task, collection, *, include_depth, real_mode=False):
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.task = task
        self.info = T.task_info(task)
        self.name, self.config = self.info["name"], self.info["config"]
        self.collection = int(collection)
        self.episode_mode = {T.FORMAL_COLLECTION: "formal", T.DEMO_COLLECTION: "demonstration"}.get(self.collection, "exploration")
        self.include_depth = bool(include_depth)
        self.real_mode = bool(real_mode) and self.collection != T.FORMAL_COLLECTION
        self.cameras = list(T.CAMERAS)
        self.step_limit = T.step_limit(self.name)
        self.env = None
        self.args = None
        self.episode_id = self.episode_dir = self.layout_id = self.seed = None
        self.step_id = 0
        self.terminated = self.success = False
        self.truncated = False  # set by services.simulator.rpc on a wall timeout (its serve contract)
        self.invalid_reason = self.finish_reason = None
        self.obs = None
        self.raw = None
        self.video = None
        self.last_row = None
        self.instruction = self.info["prompt"]
        self.rests, self.charges, self._physics_steps = {}, None, 0
        self.metadata = {
            "task": task, "benchmark": "robotwin", "official_task": self.name, "task_config": self.config,
            "instruction": self.instruction, "cameras": self.cameras, "native_step_limit": self.step_limit,
            "action_dim": T.ACTION_DIM, "state_dim": T.STATE_DIM, "depth": self.include_depth,
            "frame_stride": FRAME_STRIDE, "episode_mode": self.episode_mode, "embodiment": "aloha-agilex"}

    # ------------------------------------------------------------- observation
    def _state(self):
        e = self.raw["endpose"]; j = self.raw["joint_action"]
        return [*map(float, e["left_endpose"]), *map(float, e["right_endpose"]), float(e["left_gripper"]),
                float(e["right_gripper"]), *map(float, j["vector"])]

    def _calibration(self):
        intrinsics, poses = {}, {}
        for camera in self.cameras:
            c = self.raw["observation"][camera]
            K = np.asarray(c["intrinsic_cv"], dtype=np.float64); m = np.asarray(c["cam2world_gl"], dtype=np.float64)
            from scipy.spatial.transform import Rotation as R
            x, y, z, w = R.from_matrix(m[:3, :3]).as_quat()
            h, wd = np.asarray(c["rgb"]).shape[:2]
            intrinsics[camera] = {"matrix": K.tolist(), "width": int(wd), "height": int(h)}
            poses[camera] = {"position_m": m[:3, 3].tolist(), "quaternion_wxyz": [w, x, y, z], "frame": "world",
                             "convention": "OpenGL camera: looks along -Z, +Y up; image row 0 at the top"}
        return intrinsics, poses

    def _agent_observation(self, *, depth=None):
        depth = self.include_depth if depth is None else depth
        self.raw = self.env.get_obs()
        cams = self.raw["observation"]
        obs = {c: np.ascontiguousarray(np.asarray(cams[c]["rgb"])[..., :3]).astype(np.uint8) for c in self.cameras}
        obs["state"] = self._state()
        obs["instruction"] = self.instruction
        obs["step_id"] = int(self.step_id)
        if depth and self.include_depth:
            for c in self.cameras:
                obs[f"{c}_depth_m"] = np.asarray(cams[c]["depth"], dtype=np.float32) / 1000.0
            obs["camera_intrinsics"], obs["camera_poses"] = self._calibration()
        return obs

    # ----------------------------------------------------------------- episode
    def reset(self, layout_id, source="agent", policy_version="mcp"):
        require(self.episode_id is None, "One fresh episode per process; no reset")
        T.check_collection(self.collection, layout_id)
        started = time.monotonic()
        self.layout_id = int(layout_id)
        self.args = _task_args(self.name, self.config, depth=self.include_depth)
        self.seed = valid_seed(self.name, self.config, self.collection, self.layout_id, self.args)
        ok, info = self._setup_scene()
        try:
            from generate_episode_instructions import generate_episode_descriptions
            options = generate_episode_descriptions(self.name, [info], 1)[0]["unseen" if self.collection == T.FORMAL_COLLECTION else "seen"]
            self.instruction = str(np.random.RandomState(self.seed).choice(options))
        except Exception:  # noqa: BLE001 - the task's public description instead
            pass
        self.env.set_instruction(instruction=self.instruction)
        self._count_physics()
        self.rests = {}
        self.charges = {"motion_s": 0.0, "operator_s": OPERATOR_FIXED_S + OPERATOR_PER_OBJECT_S * len(self._dynamic()),
                        "restores": 0, "objects_replaced": 0, "rows": 0, "judgements": 0}
        self.episode_id = f"{self.task}_{self.episode_mode}_{self.layout_id}_{uuid.uuid4().hex[:8]}"
        self.episode_dir = self.output / self.episode_id
        self.episode_dir.mkdir(parents=True)
        self.step_id = 0
        self._open_video()
        self.obs = self._agent_observation()
        self._write_video_frame()
        write_json(self.output / "reset.json", {
            "episode_id": self.episode_id, "task": self.task, "official_task": self.name, "task_config": self.config,
            "collection": self.collection, "layout_id": self.layout_id, "seed": self.seed, "expert_replay_ok": ok,
            "source": source, "policy_version": policy_version, "native_step_limit": self.step_limit,
            "instruction": self.instruction, "reset_seconds": round(time.monotonic() - started, 3),
            "started_at_unix_s": time.time()})
        (self.output / "reset.json").chmod(0o600)
        self._write_operator_state()
        if T.protocol().get("keep_episode_starts") and self.real_mode and self.episode_mode == "exploration":
            try:  # jmy 11-27: the operator keeps every exploration layout's start (a kept start for practice)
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
            frames = [self.obs[c] for c in self.cameras]
            h = min(f.shape[0] for f in frames)
            self.video.append_data(np.concatenate([f[:h] for f in frames], axis=1))

    def _close_video(self):
        if self.video is not None:
            try:
                self.video.close()
            finally:
                self.video = None

    def _env_step(self, row):
        row = np.asarray(row, dtype=np.float64).copy()
        for q in (slice(3, 7), slice(11, 15)):
            n = np.linalg.norm(row[q]); reject_unless(n > 1e-6, "quaternions must be non-zero"); row[q] /= n
        row[[7, 15]] = np.clip(row[[7, 15]], 0.0, 1.0)
        if self.real_mode:  # take_action checks success every physics step and cuts the motion there; not in real mode
            self.env.check_success = lambda: False
            try:
                self.env.take_action(row, action_type="ee")
            finally:
                del self.env.check_success  # the task's own check again
        else:
            self.env.take_action(row, action_type="ee")
        self.last_row = row.tolist()
        self.step_id = int(self.env.take_action_cnt)
        if self.real_mode:
            self.terminated = self.step_id >= self.step_limit
            if self.terminated:
                self.success = self._final_label()
                self._end_progress = self.progress()
        else:
            self.success = bool(self.success or self.env.eval_success)
            self.terminated = bool(self.success or self.step_id >= self.step_limit)
        self.obs = self._agent_observation()
        self._write_video_frame()
        return self.terminated

    def _execute(self, rows, *, kind):
        require(not (self.terminated or self.truncated), "Episode already ended")
        frames, steps = [], []
        for row in rows:
            ended = self._env_step(row)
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
        if self.last_row is None:  # the measured wrist poses with the current gripper values
            s = self.obs["state"]
            self.last_row = [*s[0:7], s[14], *s[7:14], s[15]]
        return self._execute((list(self.last_row) for _ in range(steps)), kind="hold")

    # ---------------------------------------------------------- operator files
    def _write_operator_state(self, reason=None):
        if self.episode_id is None:
            return
        state = {"schema": SCHEMA, "simulator_pid": os.getpid(), "updated_at_unix_s": time.time(),
                 "benchmark": "robotwin", "task": self.task, "official_task": self.name, "task_config": self.config,
                 "instruction": self.instruction, "episode_id": self.episode_id, "collection": self.collection,
                 "layout_id": self.layout_id, "seed": self.seed, "episode_mode": self.episode_mode,
                 "step_id": int(self.step_id), "episode_step_limit": self.step_limit, "step_limit_enforced": True,
                 "observation_file": f"{self.episode_id}/live.npz", "cameras": self.cameras, "reason": reason,
                 "charges": self._charges(), "end_progress": getattr(self, "_end_progress", None),
                 "reward": {"native_success": bool(self.success) if self.terminated or not self.real_mode else None, "native_reward": 1.0 if self.success else 0.0,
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
            "valid_for_score": not self.invalid_reason, "score_source": "robotwin_check_success",
            "invalid_reason": self.invalid_reason, "status": "native_completed" if eligible else "incomplete",
            "reason": reason, "end_reason": "task_complete" if self.success else (
                "step_limit" if self.terminated else None),
            "native_control_steps": self.step_id, "episode_step_limit": self.step_limit, "step_limit_enforced": True})
        write_json(self.output / "summary.json", {
            "episode_id": self.episode_id, "step_id": self.step_id, "success": self.success,
            "terminated": self.terminated, "truncated": self.truncated, "complete": complete, "reason": reason,
            "no_rollback": True, "collection": self.collection, "layout_id": self.layout_id, "seed": self.seed,
            "episode_mode": self.episode_mode})
        self._write_operator_state(reason=reason)
        write_json(self.output / "private_goal_report.json", {
            "schema": "robotwin_goal_report_v1", "episode_id": self.episode_id, "task": self.task, "seed": self.seed,
            "reason": reason, "step_id": int(self.step_id), "success": bool(self.success)})
        (self.output / "private_goal_report.json").chmod(0o600)

    # ------------------------------------------------- rest states (practice)
    def _count_physics(self):
        """Count physics steps so that motion is charged in simulated seconds."""
        step, dt = self.env.scene.step, self.env.scene.get_timestep()
        self._dt = dt

        def counted():
            self._physics_steps += 1
            return step()
        self.env.scene.step = counted
        self._raw_step = step

    def _charges(self):
        if self.charges is None:
            return None
        return {**self.charges, "motion_s": round(self._physics_steps * getattr(self, "_dt", 0.0), 3),
                "total_s": round(self._physics_steps * getattr(self, "_dt", 0.0) + self.charges["operator_s"], 3)}

    def _dynamic(self):
        """The task's movable objects: every Actor (or list of Actors) of the task with a non-kinematic body, and every
        articulated fixture with joints (jmy 12-10, put_object_cabinet's drawer: its root stays fixed, its joints move)."""
        from envs.utils.actor_utils import Actor
        def movable(a):
            if _articulated(a):
                return len(a.get_qpos()) > 0
            return any(type(c).__name__ == "PhysxRigidDynamicComponent" and not c.kinematic for c in a.actor.get_components())
        out = {}
        for key, value in vars(self.env).items():
            if isinstance(value, Actor) and movable(value):
                out[key] = value
            elif isinstance(value, (list, tuple)) and value and all(isinstance(x, Actor) for x in value):
                out.update({f"{key}[{i}]": x for i, x in enumerate(value) if movable(x)})
        return out

    def rest(self, op, name, target=None):
        """Practice support (jmy 2026-11-24): `store` the current rest state under a name (objects still, both
        grippers open); `restore` it as an operator would: objects that moved are put back with placement noise,
        the arms return to the stored pose, and the time is charged (operator 10 s + 6 s per object put back; arms
        only: 2 s); `list` the stored names. The stored content stays in this process and is never returned."""
        reject_unless(self.real_mode and self.episode_mode == "exploration", "Rest states exist only in exploration episodes")
        require(not (self.terminated or self.truncated), "Episode already ended")
        objects, robot = self._dynamic(), self.env.robot
        store = self._rest_store()
        if op == "list":
            kept = sorted(q.stem for q in store.glob("*.json")) if store else []
            return {"rests": sorted(self.rests), "kept_across_episodes": kept, "charges": self._public_charges()}
        if op == "judge":
            return self.judge(target)
        if op == "practiced":  # jmy 11-26: the inner loop ran in this episode (the evaluate gate of practice_required)
            self.charges["practice_runs"] = self.charges.get("practice_runs", 0) + 1
            self._write_operator_state()
            return {"practice_runs_this_episode": self.charges["practice_runs"], "charges": self._public_charges()}
        if op == "store":
            reject_unless(self.env.is_left_gripper_open() and self.env.is_right_gripper_open(),
                          "A rest state needs both grippers open (no object in a hand)")
            reject_unless(all(v < 0.02 for v in _speeds(objects)), "Objects are still moving; hold first")
            reject_unless(len(self.rests) < 20 or name in self.rests or store, "At most 20 rest states per episode")
            self.rests[name] = {"poses": {k: (np.array(a.actor.get_pose().p), np.array(a.actor.get_pose().q)) for k, a in objects.items()
                                          if not _articulated(a)},
                                "joints": {k: np.array(a.get_qpos()) for k, a in objects.items() if _articulated(a)},
                                "qpos": (robot.left_entity.get_qpos().copy(), robot.right_entity.get_qpos().copy()),
                                "step": int(self.step_id), "last_row": self.last_row}
            if store:  # kept for the whole session: the operator can set this scene up again in a later episode
                reject_unless(len(list(store.glob("*.json"))) < 300 or (store / f"{name}.json").exists(), "At most 300 kept rest states")
                r = self.rests[name]
                write_json(store / f"{name}.json", {"seed": int(self.seed), "layout_id": int(self.layout_id), "step": r["step"],
                           "instruction": self.instruction,  # jmy 12-13: a restore of this layout restores its instruction
                           "last_row": r["last_row"], "poses": {k: [v[0].tolist(), v[1].tolist()] for k, v in r["poses"].items()},
                           "joints": {k: v.tolist() for k, v in r["joints"].items()},
                           "qpos": [r["qpos"][0].tolist(), r["qpos"][1].tolist()]})
            return {"stored": name, "rests": sorted(self.rests), "charges": self._public_charges()}
        kept = store / f"{name}.json" if store else None
        r = json.loads(kept.read_text()) if kept and kept.is_file() else None
        reject_unless(op == "restore" and (name in self.rests or r is not None),
                      f"Unknown rest state {name!r}; stored: {sorted(self.rests)}")
        import sapien
        from scipy.spatial.transform import Rotation as Rot
        switched = False
        if r is not None and (name not in self.rests or r["seed"] != self.seed):
            if r["seed"] != self.seed:
                switched = True  # another layout: the operator sets that layout's scene up again first
                self._switch_layout(r["layout_id"], r["seed"], r.get("instruction"))
            self.rests[name] = {"poses": {k: (np.array(v[0]), np.array(v[1])) for k, v in r["poses"].items()},
                                "joints": {k: np.array(v) for k, v in r.get("joints", {}).items()},
                                "qpos": (np.array(r["qpos"][0]), np.array(r["qpos"][1])), "step": r["step"], "last_row": r["last_row"]}
            objects, robot = self._dynamic(), self.env.robot
        exact = bool(T.protocol().get("restore_exact"))
        saved, rng, moved = self.rests[name], np.random.default_rng(), 0
        placed = saved.setdefault("placed", {})  # where each object was last put (stored pose or the last restore)
        for key, a in objects.items():
            if _articulated(a):
                if np.max(np.abs(np.array(a.get_qpos()) - saved["joints"][key]), initial=0.0) > 0.005:
                    moved += 1
                    a.set_qpos(saved["joints"][key]); a.set_qvel(np.zeros(len(saved["joints"][key])))
                continue
            pos, quat = saved["poses"][key]
            ref_p, ref_q = placed.get(key, (pos, quat))
            now = a.actor.get_pose()
            angle = Rot.from_quat([*now.q[1:], now.q[0]]).inv() * Rot.from_quat([*ref_q[1:], ref_q[0]])
            if np.linalg.norm(np.array(now.p) - ref_p) <= 0.005 and np.degrees(angle.magnitude()) <= 3:
                continue
            moved += 1
            dxy = np.zeros(2) if exact else np.clip(rng.normal(0, 0.01, 2), -0.025, 0.025)
            dyaw = 0.0 if exact else np.radians(np.clip(rng.normal(0, 5), -12, 12))
            q = (Rot.from_euler("z", dyaw) * Rot.from_quat([*quat[1:], quat[0]])).as_quat()
            a.actor.set_pose(sapien.Pose([pos[0] + dxy[0], pos[1] + dxy[1], pos[2]], [q[3], q[0], q[1], q[2]]))
            for c in a.actor.get_components():
                if hasattr(c, "set_linear_velocity") and not getattr(c, "kinematic", True):
                    c.set_linear_velocity([0, 0, 0]); c.set_angular_velocity([0, 0, 0])
        for entity, qpos in zip((robot.left_entity, robot.right_entity), saved["qpos"]):
            entity.set_qpos(qpos); entity.set_qvel(np.zeros(len(qpos)))
            for joint, value in zip(entity.get_active_joints(), qpos):
                joint.set_drive_target(float(value))
        for _ in range(125):  # 0.5 s of settling, not charged as motion
            self._raw_step()
        for key, a in objects.items():
            if not _articulated(a):
                p = a.actor.get_pose()
                placed[key] = (np.array(p.p), np.array(p.q))
        if switched:  # setting up another layout moves every object (as ywang's operator charge)
            moved = len(objects)
        self.env._update_render()
        self.charges["operator_s"] += (OPERATOR_FIXED_S + OPERATOR_PER_OBJECT_S * moved) if moved else ARMS_RETURN_S
        self.charges["restores"] += 1
        self.charges["objects_replaced"] += moved
        self.env.take_action_cnt = saved["step"]
        self.step_id, self.last_row = saved["step"], saved["last_row"]
        self.obs = self._agent_observation()
        self._write_video_frame()
        self._write_operator_state()
        return {"restored": name, "objects_put_back": moved, "episode_id": self.episode_id, "step_id": self.step_id,
                "charges": self._public_charges()}

    def _rest_store(self):
        """Session-wide kept rest states (aligned with ywang's StateStore; jmy 2026-11-26), in an operator directory
        the learner cannot read; None when the protocol keeps rest states inside one episode only."""
        path = T.protocol().get("rest_store")
        if not path:
            return None
        Path(path).mkdir(parents=True, exist_ok=True)
        return Path(path)

    def _setup_scene(self, tries=4, wait_s=60):
        """Expert first (official protocol, same object), then the policy's scene and one observation. jmy 12-22: a
        setup that raises before the controller starts (12-21: GPU out of memory -> missing planner, camera buffer) is
        retried on a fresh env, up to 3 more times 60 s apart (setup-retries.jsonl); the last failure raises as before."""
        for attempt in range(tries):
            try:
                self.env = _make_env(self.name)
                ok, info = _expert(self.env, self.seed, self.args)
                self._setup_policy(self.layout_id, self.seed)
                self.env.get_obs()
                return ok, info
            except Exception as e:  # noqa: BLE001
                if attempt == tries - 1:
                    raise
                with open(self.output / "setup-retries.jsonl", "a") as f:
                    f.write(json.dumps({"time": time.time(), "layout_id": self.layout_id, "attempt": attempt + 1,
                                        "error": f"{type(e).__name__}: {e}"[:500]}) + "\n")
                try:
                    self.env.close_env()
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(wait_s)

    def _setup_policy(self, layout_id, seed):
        """The policy's scene. On UnStableError, once more on a fresh env with the same seed, else raise as before
        (jmy 12-22: dump_bin_bigbin layout 100 is unstable on the env the expert just used, stable on a fresh one)."""
        from envs.utils.create_actor import UnStableError
        try:
            self.env.setup_demo(now_ep_num=layout_id, seed=seed, is_test=True, **self.args)
        except UnStableError:
            try:
                self.env.close_env()
            except Exception:  # noqa: BLE001
                pass
            self.env = _make_env(self.name)
            self.env.setup_demo(now_ep_num=layout_id, seed=seed, is_test=True, **self.args)

    def _switch_layout(self, layout_id, seed, instruction=None):
        """Rebuild the scene of an earlier exploration layout in this episode (same seed: same objects, clutter,
        light); the restore then puts every object back where the kept state had it."""
        try:
            self.env.close_env()
        except Exception:  # noqa: BLE001
            pass
        self.env = _make_env(self.name)
        self._setup_policy(int(layout_id), int(seed))
        self.instruction = instruction or self.instruction  # jmy 12-13 fix: the layout's own (kept starts before it: unchanged)
        self.env.set_instruction(instruction=self.instruction)
        self._count_physics()
        self.layout_id, self.seed = int(layout_id), int(seed)
        self.rests = {}

    def _at_rest(self):
        return bool(self.env.is_left_gripper_open() and self.env.is_right_gripper_open()
                    and all(v < 0.02 for v in _speeds(self._dynamic())))

    def progress(self):
        """How many of the task's sub-goals are done, as an operator would count them (simulator truth, harness side;
        jmy 2026-11-24, after ywang's d3 judge): shoes in the box tip-left, bottles in the dustbin, bowls stacked."""
        e, name = self.env, self.name
        if name == "place_dual_shoes":
            box_z, target_q = e.shoe_box.get_pose().p[2], np.array([0.5, 0.5, -0.5, -0.5])
            done = 0
            for shoe, y in ((e.left_shoe, -0.17), (e.right_shoe, -0.09)):
                p, q = np.array(shoe.get_pose().p), np.array(shoe.get_pose().q)
                q = -q if q[0] < 0 else q
                done += bool(np.all(np.abs(p[:2] - [0, y]) < 0.05) and np.all(np.abs(q - target_q) < 0.07)
                             and abs(p[2] - (box_z + 0.01)) < 0.03)
            return done, 2
        if name == "put_bottles_dustbin":
            done = sum(bool(np.all(np.abs(np.array(b.get_pose().p[:2]) - [-0.45, 0]) < [0.221, 0.325])
                            and 0.2 < b.get_pose().p[2] < 0.7) for b in e.bottles)
            return done, len(e.bottles)
        if name == "stack_bowls_three":
            if e.check_success():
                return 2, 2
            ps = [np.array(b.get_pose().p) for b in (e.bowl1, e.bowl2, e.bowl3)]
            pair = any(np.linalg.norm(a[:2] - b[:2]) < 0.04 and 0.01 < b[2] - a[2] < 0.06 for a in ps for b in ps)
            return int(pair), 2
        if name == "blocks_ranking_rgb":  # jmy 11-26: blocks in a row, red-green-blue from left to right
            b, eps = [np.array(x.get_pose().p) for x in (e.block1, e.block2, e.block3)], [0.13, 0.03]
            pair = lambda u, v: bool(np.all(abs(u[:2] - v[:2]) < eps) and u[0] < v[0])
            first = pair(b[0], b[1])
            return int(first) + int(first and pair(b[1], b[2])), 2
        if name == "stack_blocks_three":  # jmy 12-01: blocks on the one below (the env's check without the grippers)
            if e.check_success():
                return 2, 2
            b = [np.array(x.get_pose().p) for x in (e.block1, e.block2, e.block3)]
            on = lambda u, v: bool(np.all(abs(v - np.array([*u[:2], u[2] + 0.05])) < [0.025, 0.025, 0.012]))
            return int(on(b[0], b[1])) + int(on(b[0], b[1]) and on(b[1], b[2])), 2
        if name == "place_cans_plasticbox":  # jmy 12-01: cans within 4 cm of a box slot (the env's check per can)
            slots = [np.array(e.plasticbox.get_functional_point(i)[0:2]) for i in (0, 1)]
            near = lambda o: min(np.linalg.norm(np.array(o.get_pose().p[0:2]) - q) for q in slots) < 0.04
            return int(near(e.object1)) + int(near(e.object2)), 2
        return int(bool(e.check_success())), 1

    def judge(self, target):
        """The operator's end-of-segment judgement (charged as a label, 3 s): ok when at least `target` sub-goals are
        done and the scene is at rest (objects still, both grippers open)."""
        reject_unless(type(target) is int and target >= 0, "judge needs an integer target (sub-goals done)")
        # jmy 11-26 fix: the operator waits up to 1 s for objects to settle before judging (charged as motion);
        # the DF r1 runs judged right after the last row and rejected done segments as "not at rest"
        for _ in range(int(1.0 / getattr(self, '_dt', 0.004))):
            if self._at_rest() or not (self.env.is_left_gripper_open() and self.env.is_right_gripper_open()):
                break
            self.env.scene.step()
        done, total = self.progress()
        rest = self._at_rest()
        grippers_open = bool(self.env.is_left_gripper_open() and self.env.is_right_gripper_open())
        self.charges["operator_s"] += JUDGE_S
        self.charges["judgements"] += 1
        self._write_operator_state()
        return {"ok": bool(done >= target and rest), "progress": int(done), "of": int(total), "target": int(target),
                "rest": rest, "grippers_open": grippers_open, "charges": self._public_charges()}

    def _public_charges(self):
        c = self._charges() or {}
        return {"robot_seconds_this_episode": c.get("total_s"), "restores_this_episode": c.get("restores"),
                "rows_this_episode": c.get("rows")}

    def _final_label(self):
        return bool(self.env.check_success())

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
                self.env.close_env(clear_cache=True)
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
