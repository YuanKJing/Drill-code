"""RaxRobot: the one robot interface a newstruct program sees, over any RAX ``ctx``.

The same file runs in two places, so a program behaves the same in learning and in deployment:
- inside an exported bundle (export.py copies it next to controller.py), over the sandbox's ``ctx`` (RAX formal);
- in our own process, over ``newstruct.bridge.ctx_shim.ShimContext`` (inner loop, our simulator).

Only numpy, PIL and the standard library (what the bundle's Python has). Everything comes from MCP replies: the
46-d proprio ``state``, the cameras (RGB, depth in metres, intrinsics and world poses); no object poses.

    robot = RaxRobot(ctx)
    meta, rgb, depth = robot.observe()     # rgb[cam] HxWx3 uint8, depth[cam] HxW float32 m (nan = invalid)
    robot.step(rows)                       # 44-d rows, any number: sent in chunks of <= 150, cut at the episode end
    robot.hold(30)                         # official stay()
    robot.remaining, robot.ended, robot.complete
"""
import base64
import io
import json
import os
import time

import numpy as np

MAX_ROWS = 150  # dexjoco_step / dexjoco_hold rows per call (services/dexjoco/tools.py MAX_ACTION_ROWS)


class EpisodeEnded(Exception):
    """Raised by ``step``/``hold`` with ``strict=True`` when the episode is over."""


def decode(reply):
    """An MCP reply -> (meta, rgb, depth): the JSON text and the image attachments it lists."""
    from PIL import Image
    blocks = reply["content"]
    meta = json.loads(blocks[0]["text"])
    rgb, depth = {}, {}
    for att in meta.get("attachments", []):
        image = Image.open(io.BytesIO(base64.b64decode(blocks[att["content_index"]]["data"])))
        if att["kind"] == "rgb":
            rgb[att["camera"]] = np.asarray(image.convert("RGB"))
        elif att["kind"] == "depth":
            info = meta["depth"][att["camera"]]
            raw = np.asarray(image)
            d = raw.astype(np.float32) * np.float32(info.get("meters_per_unit", 0.001))
            d[raw == info.get("invalid_value", 0)] = np.nan
            depth[att["camera"]] = d
    return meta, rgb, depth


class RaxRobot:
    def __init__(self, ctx, data_dir=None, out_dir="output", log_name="program_log.txt", echo=True):
        self.ctx = ctx
        self.data_dir = data_dir
        self.out_dir = out_dir
        self.echo = echo
        self.t0 = time.time()
        self.meta = None          # JSON of the last reply (observe or step)
        self._reply = None        # the last reply that carried images
        self.ended = False
        self.complete = None      # task_complete once the episode has ended
        self.remaining = None     # remaining_episode_steps
        self.step_limit = None
        self.calls = {"observe": 0, "step": 0, "hold": 0}
        self._log = None
        if out_dir:
            try:
                os.makedirs(out_dir, exist_ok=True)
                self._log = open(os.path.join(out_dir, log_name), "a")
            except OSError:
                self._log = None
        self.observe()

    # ------------------------------------------------------------------ io
    def _update(self, meta):
        self.meta = meta
        limits = meta.get("episode_limits") or {}
        if "remaining_episode_steps" in limits:
            self.remaining = int(limits["remaining_episode_steps"])
        if "episode_step_limit" in limits:
            self.step_limit = int(limits["episode_step_limit"])
        transition = meta.get("transition") if isinstance(meta.get("transition"), dict) else {}
        if meta.get("episode_ended") or transition.get("episode_ended"):
            self.ended = True
        done = meta.get("task_complete", transition.get("task_complete"))
        if done is not None:
            self.complete = bool(done)

    def observe(self):
        """dexjoco_observe (no physics). Returns (meta, rgb, depth)."""
        reply = self.ctx.call("dexjoco_observe")
        self.calls["observe"] += 1
        self._reply = reply
        meta, rgb, depth = decode(reply)
        self._update(meta)
        return meta, rgb, depth

    def frame(self):
        """(meta, rgb, depth) of the last reply with images (a step's final frame or an observe), without a call."""
        return decode(self._reply)

    def state(self):
        """The 46-d official state of the last reply: [R pos 3, R quat wxyz 4, L pos 3, L quat 4, R hand 16, L hand 16]."""
        return np.asarray(self.meta["state"], dtype=np.float64)

    def calibration(self):
        """camera -> {"K": 3x3, "position": 3, "R": 3x3 world-from-camera (OpenGL: looks along -Z, +Y up)}."""
        out = {}
        for cam, k in (self.meta.get("camera_intrinsics") or {}).items():
            pose = self.meta["camera_poses"][cam]
            w, x, y, z = pose["quaternion_wxyz"]
            R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
            out[cam] = {"K": np.asarray(k["matrix"], float), "position": np.asarray(pose["position_m"], float), "R": R}
        return out

    def _ended_error(self, exc):
        if "Episode ended" in str(exc) or "Episode has ended" in str(exc):
            self.ended = True
            return True
        return False

    def step(self, rows, strict=False):
        """Execute 44-d rows (one control step each). Rows past the episode's remaining steps are dropped; stops at
        the episode's end. Returns the last reply's meta. ``strict``: raise EpisodeEnded instead of returning."""
        rows = [[float(v) for v in r] for r in np.asarray(rows, dtype=np.float64).reshape(-1, 44)]
        for i in range(0, len(rows), MAX_ROWS):
            chunk = rows[i:i + MAX_ROWS]
            if self.remaining is not None:
                chunk = chunk[:max(0, self.remaining)]
            if self.ended or not chunk:
                break
            try:
                reply = self.ctx.call("dexjoco_step", actions=chunk)
            except RuntimeError as exc:
                if self._ended_error(exc):
                    break
                raise
            self.calls["step"] += 1
            self._reply = reply
            self._update(json.loads(reply["content"][0]["text"]))
        if strict and self.ended:
            raise EpisodeEnded()
        return self.meta

    def hold(self, steps, strict=False):
        """Hold the measured pose for ``steps`` control steps (official stay())."""
        left = int(steps)
        while left > 0 and not self.ended:
            n = min(MAX_ROWS, left, self.remaining if self.remaining is not None else MAX_ROWS)
            if n <= 0:
                break
            try:
                reply = self.ctx.call("dexjoco_hold", steps=n)
            except RuntimeError as exc:
                if self._ended_error(exc):
                    break
                raise
            self.calls["hold"] += 1
            self._reply = reply
            self._update(json.loads(reply["content"][0]["text"]))
            left -= n
        if strict and self.ended:
            raise EpisodeEnded()
        return self.meta

    # ------------------------------------------------------------------ records
    def log(self, *args):
        msg = f"[{time.time() - self.t0:7.1f}s r{self.remaining}] " + " ".join(str(a) for a in args)
        if self.echo:
            print(msg, flush=True)
        if self._log:
            self._log.write(msg + "\n")
            self._log.flush()

    def write_summary(self, status, **extra):
        if not self.out_dir:
            return
        try:
            with open(os.path.join(self.out_dir, "summary.json"), "w") as f:
                json.dump({"status": status, "task_complete": self.complete, "ended": self.ended,
                           "remaining_steps": self.remaining, "calls": self.calls,
                           "elapsed_s": round(time.time() - self.t0, 2), **extra}, f, indent=1)
        except OSError:
            pass
