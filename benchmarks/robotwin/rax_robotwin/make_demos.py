"""Make RoboTwin demonstrations for the RAX 'robotwin' backend (operator tool; runs in runtime/envs/robotwin).

For each demonstration layout k (collection 2, expert-solved seeds from SEED_BASE[2], disjoint from exploration and
formal) RoboTwin's own expert (play_once) runs with frame recording on (save_data, every `save_freq` physics steps),
as RoboTwin's data collection does; only episodes the expert solves are kept. Export (dexjoco_demos_v1 layout):
  tier1/<task>/experts/demo-i: robot.npz (left/right wrist pose, grippers, joint positions, timestamp = frame index),
    videos/<camera>.mp4 for every camera, frames/ (head-camera keyframes), episode.json;
  video/<task>/experts/demo-i: videos/head_camera.mp4, frames/, episode.json;
  rgbd/<task>/experts/demo-i: the video tier plus depth.npz (head-camera depth in mm per frame, and its calibration:
    intrinsics, camera-to-world pose), as one fixed RGB-D camera watching (real mode, jmy 2026-11-21: external demos
    carry RGB and perceivable depth only, no robot records).
Expert internals (object poses, grasp annotations, planner calls) are never exported.

    python make_demos.py --task place_empty_cup_random --want 3 --out <dir>
"""
import argparse
import hashlib
import json
import os
import pickle
import shutil
import sys
from pathlib import Path

import numpy as np

KEYFRAMES = 8


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write_video(path, frames, fps=10):
    import imageio
    with imageio.get_writer(str(path), fps=fps, codec='libx264', pixelformat='yuv420p', macro_block_size=16) as w:
        for f in frames:
            w.append_data(f)


def record(task, layout, tmp):
    from services.robotwin import session as S, tasks as T
    name, config = T.official(task)
    args = S._task_args(name, config, depth=True)
    seed = S.valid_seed(name, config, T.DEMO_COLLECTION, layout, args)
    args.update(save_data=True, save_path=str(tmp), save_freq=15)
    env = S._make_env(name)
    env.setup_demo(now_ep_num=layout, seed=seed, is_test=True, **args)
    env.play_once()
    ok = bool(env.plan_success and env.check_success())
    cache = Path(tmp) / '.cache' / f'episode{layout}'
    frames = [pickle.load(open(cache / f'{i}.pkl', 'rb')) for i in range(len(list(cache.glob('*.pkl'))))]
    env.close_env(clear_cache=True)
    return ok, seed, frames


def export(out, task, name, frames, cameras):
    n = len(frames)
    keys = sorted({int(round(i * (n - 1) / (KEYFRAMES - 1))) for i in range(KEYFRAMES)})
    imgs = {c: [np.asarray(f['observation'][c]['rgb'])[..., :3].astype(np.uint8) for f in frames] for c in cameras}
    for tier in ('tier1', 'video', 'rgbd'):
        d = out / tier / task / 'experts' / name
        (d / 'videos').mkdir(parents=True); (d / 'frames').mkdir()
        cams = cameras if tier == 'tier1' else ('head_camera',)
        for c in cams:
            write_video(d / 'videos' / f'{c}.mp4', imgs[c])
        from PIL import Image
        index = []
        for k in keys:
            f = f'frames/frame_{k:06d}.jpg'
            Image.fromarray(imgs['head_camera'][k]).save(d / f, quality=92); index.append({'step': k, 'file': f})
        (d / 'frames/index.json').write_text(json.dumps({'camera': 'head_camera', 'frames': index}, indent=1) + '\n')
        if tier == 'tier1':
            e = [f['endpose'] for f in frames]
            np.savez_compressed(d / 'robot.npz',
                                left_wrist_pose=np.asarray([x['left_endpose'] for x in e], dtype=np.float64),
                                right_wrist_pose=np.asarray([x['right_endpose'] for x in e], dtype=np.float64),
                                left_gripper=np.asarray([x['left_gripper'] for x in e], dtype=np.float64),
                                right_gripper=np.asarray([x['right_gripper'] for x in e], dtype=np.float64),
                                joint_positions=np.asarray([f['joint_action']['vector'] for f in frames], dtype=np.float64),
                                timestamp=np.arange(n, dtype=np.float64))
            ep = {'kind': 'robot demonstration (scripted expert)', 'cameras': list(cams), 'keyframe_camera': 'head_camera',
                  'frames': n, 'robot_npz': {'left_wrist_pose': 'measured xyz + quaternion wxyz, world frame',
                                              'right_wrist_pose': 'measured xyz + quaternion wxyz, world frame',
                                              'left_gripper': '0 closed .. 1 open', 'right_gripper': '0 closed .. 1 open',
                                              'joint_positions': 'left 6 + gripper, right 6 + gripper',
                                              'timestamp': 'frame index (frames are evenly spaced in time)'}}
        else:
            ep = {'kind': 'demonstration video', 'camera': 'head_camera', 'frames': n}
        if tier == 'rgbd':
            head = [f['observation']['head_camera'] for f in frames]
            np.savez_compressed(d / 'depth.npz', depth_mm=np.asarray([np.asarray(h['depth']) for h in head], dtype=np.uint16),
                                intrinsics=np.asarray(head[0]['intrinsic_cv'], dtype=np.float64),
                                cam2world_gl=np.asarray(head[0]['cam2world_gl'], dtype=np.float64))
            ep = {**ep, 'kind': 'RGB-D demonstration (one fixed camera)',
                  'depth_npz': {'depth_mm': 'head-camera depth in millimetres, one image per video frame (0 = no reading)',
                                'intrinsics': '3x3 pinhole matrix (OpenCV convention)',
                                'cam2world_gl': '4x4 camera-to-world pose, OpenGL camera: looks along -Z, +Y up'}}
        (d / 'episode.json').write_text(json.dumps(ep, indent=1) + '\n')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--task', required=True)
    p.add_argument('--want', type=int, default=3)
    p.add_argument('--max-tries', type=int, default=8)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    from services.robotwin import tasks as T
    for path in (str(T.ROOT), str(T.ROOT / 'description' / 'utils')):
        sys.path.insert(0, path)
    out = a.out.resolve()
    if out.exists():
        raise SystemExit(f'{out} exists; never overwritten')
    out.mkdir(parents=True)
    os.chdir(T.ROOT)
    report, kept = {'task': a.task, 'attempts': []}, []
    for k in range(a.max_tries):
        if len(kept) >= a.want:
            break
        row = {'demo_layout': k}
        try:
            ok, seed, frames = record(a.task, k, out / 'work')
            row.update(seed=seed, expert_success=ok, frames=len(frames))
            if ok and frames:
                name = f'demo-{len(kept) + 1}'
                export(out, a.task, name, frames, T.CAMERAS)
                kept.append(name); row['exported'] = name
        except Exception as exc:  # noqa: BLE001 - recorded, never hidden
            row['error'] = f'{type(exc).__name__}: {exc}'[:500]
        report['attempts'].append(row)
        print(json.dumps(row), flush=True)
    for tier, content in (('tier1', 'tier 1: robot proprioception and all robot camera RGB'),
                          ('video', 'head-camera RGB video and its keyframes only'),
                          ('rgbd', 'head-camera RGB video, its keyframes, depth and calibration only')):
        root = out / tier / a.task
        if root.exists():
            files = {e: {q.relative_to(root / 'experts' / e).as_posix(): sha(q)
                         for q in sorted((root / 'experts' / e).rglob('*')) if q.is_file()} for e in kept}
            (root / 'manifest.json').write_text(json.dumps({'schema': 'dexjoco_demos_v1', 'benchmark': 'robotwin',
                'task': a.task, 'experts': kept, 'files': files, 'content': content}, indent=1) + '\n')
    report['kept'] = kept
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    shutil.rmtree(out / 'work', ignore_errors=True)
    print(json.dumps({'kept': kept}))


if __name__ == '__main__':
    main()
