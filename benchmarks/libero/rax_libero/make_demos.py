"""Make LIBERO demonstrations for the RAX 'libero' backend (operator tool; LIBERO-PRO's venv, PYTHONPATH = a RAX copy
with services/libero installed + the LIBERO-PRO root, LIBERO_CONFIG_PATH set, EGL on the simulator GPU).

LIBERO-10's human demonstrations (libero_10/<task>_demo.hdf5, demo_0, demo_1, ...) are replayed open loop in this
simulator from each demonstration's own start (its fixture placement and first state), with its recorded controller
inputs; a replay is kept only when LIBERO's success check holds at its end; the first `--want` kept make the set.
Every STRIDE-th control step (and the last) records the scene camera and the measured proprioception. Export
(dexjoco_demos_v1 layout, as RoboTwin's materials):
  video/libero/<task>/experts/demo-i: videos/agentview.mp4, frames/ (keyframes), episode.json;
  rgbdp/libero/<task>/experts/demo-i: the video tier plus depth.npz (scene-camera depth in mm per frame and its
    calibration) and state.npz (measured gripper-centre pose, gripper opening, arm joints, time; no commanded actions);
  operator/progress.json: per kept demonstration and frame, how many of the task's goal predicates hold (simulator
    truth, operator side: the brief's stage targets), and which hdf5 demonstration it is.

    python -m services.libero.make_demos --task kitchen4_bowl_drawer --want 3 --out <dir>
"""
import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import numpy as np

KEYFRAMES = 8
STRIDE = 2  # 10 Hz frames


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write_video(path, frames, fps):
    import imageio
    with imageio.get_writer(str(path), fps=fps, codec='libx264', pixelformat='yuv420p', macro_block_size=16) as w:
        for f in frames:
            w.append_data(f)


def replay(task, k, tmp):
    """Replay hdf5 demo_k: (success at the end, success at any step, frames)."""
    import h5py
    from services.libero import session as S
    with h5py.File(S.T.dataset(task), 'r') as f:
        actions = np.asarray(f[f'data/demo_{k}/actions'], dtype=np.float64)
    s = S.LiberoSession(tmp, task, S.T.DEMO_COLLECTION, include_depth=True)
    s.env = S.make_env(task)
    try:
        s.env.seed(0)
        s.env.reset()
        s._set_scene(*S.demo_start(task, k, S.fixed_bodies(s.sim)))
        frames, any_done = [], False

        def record(i):
            rgb, depth = s._render()
            frames.append({'step': i, 'rgb': rgb, 'depth_mm': np.clip(np.round(depth * 1000), 0, 65535).astype(np.uint16),
                           'state': s._state(), 'progress': s.progress()[0]})
        record(0)
        for i, a in enumerate(actions, 1):
            _, _, done, _ = s.env.step(a)
            any_done = any_done or bool(done)
            if i % STRIDE == 0 or i == len(actions):
                record(i)
        ok = bool(s.env.env._check_success())
        intr, poses = s._calibration()
        return ok, any_done, frames, intr['agentview'], poses['agentview'], s.progress()[1]
    finally:
        s.close()


def export(out, task, name, frames, intr, pose):
    from PIL import Image
    from services.libero.session import quat_matrix
    n = len(frames)
    keys = sorted({int(round(i * (n - 1) / (KEYFRAMES - 1))) for i in range(KEYFRAMES)})
    imgs = [f['rgb'] for f in frames]
    m = np.eye(4); m[:3, :3] = quat_matrix(pose['quaternion_wxyz']); m[:3, 3] = pose['position_m']
    for tier in ('video', 'rgbdp'):
        d = out / tier / 'libero' / task / 'experts' / name
        (d / 'videos').mkdir(parents=True); (d / 'frames').mkdir()
        write_video(d / 'videos/agentview.mp4', imgs, fps=20 // STRIDE)
        index = []
        for k in keys:
            f = f'frames/frame_{k:06d}.jpg'
            Image.fromarray(imgs[k]).save(d / f, quality=92); index.append({'step': k, 'file': f})
        (d / 'frames/index.json').write_text(json.dumps({'camera': 'agentview', 'frames': index}, indent=1) + '\n')
        ep = {'kind': 'demonstration video', 'camera': 'agentview', 'frames': n}
        if tier == 'rgbdp':
            np.savez_compressed(d / 'depth.npz', depth_mm=np.asarray([f['depth_mm'] for f in frames]),
                                intrinsics=np.asarray(intr['matrix'], dtype=np.float64), cam2world_gl=m)
            st = np.asarray([f['state'] for f in frames], dtype=np.float64)
            np.savez(d / 'state.npz', ee_pose=st[:, 0:7], gripper=st[:, 7], joint_positions=st[:, 9:16],
                     timestamp=np.asarray([f['step'] * 0.05 for f in frames]))
            ep = {**ep, 'kind': 'RGB-D demonstration (one fixed camera) with measured proprioception',
                  'depth_npz': {'depth_mm': 'scene-camera depth in millimetres, one image per video frame (0 = no reading)',
                                'intrinsics': '3x3 pinhole matrix (OpenCV convention)',
                                'cam2world_gl': '4x4 camera-to-world pose, OpenGL camera: looks along -Z, +Y up'},
                  'state_npz': {'ee_pose': 'measured gripper-centre position (m) + quaternion wxyz, world frame',
                                'gripper': 'measured finger opening, 0 closed .. 1 open',
                                'joint_positions': 'the 7 arm joints (rad)',
                                'timestamp': 'seconds since the start of the demonstration'}}
        (d / 'episode.json').write_text(json.dumps(ep, indent=1) + '\n')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--task', required=True)
    p.add_argument('--want', type=int, default=3)
    p.add_argument('--max-tries', type=int, default=10)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    out = a.out.resolve()
    if out.exists():
        raise SystemExit(f'{out} exists; never overwritten')
    out.mkdir(parents=True)
    report, kept, progress = {'task': a.task, 'attempts': []}, [], {}
    for k in range(a.max_tries):
        if len(kept) >= a.want:
            break
        row, t = {'hdf5_demo': f'demo_{k}'}, time.monotonic()
        try:
            ok, any_done, frames, intr, pose, of = replay(a.task, k, out / 'work')
            row.update(success_at_end=ok, success_during=any_done, frames=len(frames),
                       progress_end=frames[-1]['progress'], of=of, seconds=round(time.monotonic() - t, 1))
            if ok:
                name = f'demo-{len(kept) + 1}'
                export(out, a.task, name, frames, intr, pose)
                kept.append(name); row['exported'] = name
                progress[name] = {'hdf5_demo': f'demo_{k}', 'of': of, 'stride': STRIDE,
                                  'progress': [f['progress'] for f in frames]}
        except Exception as exc:  # noqa: BLE001 - recorded, never hidden
            row['error'] = f'{type(exc).__name__}: {exc}'[:500]
        report['attempts'].append(row)
        print(json.dumps(row), flush=True)
    for tier, content in (('video', 'scene-camera RGB video and its keyframes only'),
                          ('rgbdp', 'scene-camera RGB video, its keyframes, depth and calibration; measured '
                                    'proprioception per frame (state.npz: gripper-centre pose, gripper opening, arm '
                                    'joints), no commanded actions')):
        root = out / tier / 'libero' / a.task
        if root.exists():
            files = {e: {q.relative_to(root / 'experts' / e).as_posix(): sha(q)
                         for q in sorted((root / 'experts' / e).rglob('*')) if q.is_file()} for e in kept}
            (root / 'manifest.json').write_text(json.dumps({
                'schema': 'dexjoco_demos_v1', 'benchmark': 'libero', 'task': a.task, 'experts': kept, 'files': files,
                'content': content, 'source': 'LIBERO-10 human demonstrations, replayed in the simulator'}, indent=1) + '\n')
    (out / 'operator').mkdir()
    (out / 'operator/progress.json').write_text(json.dumps(progress) + '\n')
    report['kept'] = kept
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    shutil.rmtree(out / 'work', ignore_errors=True)
    print(json.dumps({'kept': kept}))


if __name__ == '__main__':
    main()
