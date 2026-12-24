"""RoboDojo expert demonstrations in the RoboTwin study's format (jmy 2026-12-02): for <task>, three episodes of the
RoboDojo dataset (data/RoboDojo/<task>/arx_x5/data/episode_*.hdf5: teleoperated, 25 Hz, three RGB cameras, measured
end-effector poses, gripper openings and joints) become runtime/experts/demo-<k>/ with
  frames/head_<i>.jpg (every 5th head-camera frame) + frames/index.json,
  state.npz: left_wrist_pose / right_wrist_pose (xyz + quaternion, world), left_gripper / right_gripper (0 closed ..
             1 open), joint_positions (14: 6 joints + gripper per arm, left then right), timestamp,
  episode.json (instruction, frames, fps, cameras, source file),
plus manifest.json and brief.json (rt_brief.py: stages, targets, priors; plus arm-independent height priors per
stage). No commanded actions are copied.
    python make_rd_demos.py <task> [--episodes 0 1 2] [--first-counted 2] [--closed-below 0.65 --min-grasp 15] --out <dir>   # RoboDojo python (h5py)
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import h5py
import numpy as np

DATA = Path(os.environ.get('ROBODOJO_DATA_ROOT') or (Path.home() / 'RoboDojo/data/RoboDojo'))
BRIEF = Path(__file__).resolve().parents[1] / 'robotwin/skills/rt_brief.py'
EVERY = 5


def convert(src, dst):
    dst.mkdir(parents=True)
    (dst / 'frames').mkdir()
    with h5py.File(src, 'r') as f:
        n = f['state/left_ee_poses'].shape[0]
        state = {f'{a}_wrist_pose': f[f'state/{a}_ee_poses'][:] for a in ('left', 'right')}
        state.update({f'{a}_gripper': f[f'state/{a}_ee_joint_states'][:, 0] for a in ('left', 'right')})
        state['joint_positions'] = np.concatenate([f['state/left_arm_joint_states'][:], f['state/left_ee_joint_states'][:],
                                                   f['state/right_arm_joint_states'][:], f['state/right_ee_joint_states'][:]], 1)
        fps = int(f['additional_info/frequency'][()])
        state['timestamp'] = np.arange(n) / fps
        index = []
        for i in range(0, n, EVERY):
            (dst / 'frames' / f'head_{i:04d}.jpg').write_bytes(bytes(f['vision/cam_head/colors'][i]))
            index.append({'file': f'head_{i:04d}.jpg', 'frame': i})
        instruction = f['instruction'][()]
        instruction = instruction.decode() if isinstance(instruction, bytes) else str(instruction)
        intrinsics = f['vision/cam_head/intrinsic_matrix'][:].tolist()
    np.savez(dst / 'state.npz', **state)
    (dst / 'frames/index.json').write_text(json.dumps(index, indent=1))
    (dst / 'episode.json').write_text(json.dumps({
        'instruction': instruction, 'frames': n, 'fps': fps, 'keyframe_every': EVERY, 'camera': 'cam_head',
        'head_intrinsics': intrinsics, 'source': src.name,
        'content': 'head-camera RGB keyframes and measured proprioception (wrist poses, gripper openings 0 closed .. '
                   '1 open, joints) of one teleoperated demonstration; no commanded actions'}, indent=1))
    return n


def main():
    p = argparse.ArgumentParser()
    p.add_argument('task')
    p.add_argument('--episodes', type=int, nargs='+', default=[0, 1, 2])
    p.add_argument('--first-counted', type=int, default=1)
    # jmy 12-13: RoboDojo grippers hold wide objects at 0.51-0.59 (0.5 missed 3 of play_stacking_toy's 10 grasps) and
    # its demonstrators touch and let go in 1-11 frames; build_tower's, stack_blocks' and stack_bowls' briefs used 0.5, 0
    p.add_argument('--closed-below', type=float, default=0.65)
    p.add_argument('--min-grasp', type=int, default=15)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    experts = a.out / a.task / 'experts'
    if experts.exists():
        raise SystemExit(f'{experts} exists; never overwritten')
    files, names = {}, []
    for k, e in enumerate(a.episodes, 1):
        src = DATA / a.task / f'arx_x5/data/episode_{e:07d}.hdf5'
        name = f'demo-{k}'
        n = convert(src, experts / name)
        names.append(name)
        files[name] = {str(q.relative_to(experts / name)): hashlib.sha256(q.read_bytes()).hexdigest()
                       for q in sorted((experts / name).rglob('*')) if q.is_file()}
        print(a.task, name, src.name, n, 'frames')
    (experts / 'manifest.json').write_text(json.dumps({'experts': names, 'files': files, 'task': a.task,
        'content': 'RoboDojo dataset episodes ' + ', '.join(map(str, a.episodes)) + '; RGB keyframes + proprioception'}, indent=1))
    subprocess.run([sys.executable, str(BRIEF), str(experts), '--out', str(experts / 'brief.json'),
                    '--first-counted', str(a.first_counted), '--closed-below', str(a.closed_below),
                    '--min-grasp', str(a.min_grasp)], check=True)
    add_height_priors(experts / 'brief.json')


def add_height_priors(path):
    """Heights do not depend on which arm acts: per stage, the lift of its grasp and the wrist height at its release,
    pooled over the arms (segment<k>.grasp.lift_m, segment<k>.release.wrist_z), the brief's statistic (one
    pseudo-observation of 2 cm). Added because the demonstrators changed arms between demonstrations."""
    b = json.loads(path.read_text())
    pooled = {}
    for demo in b['demos'].values():
        events = demo['events']
        for k, seg in enumerate(demo.get('segments', []), 1):
            lo, hi = seg['frames']
            inside = [e for e in events if lo <= e['frame'] < hi]
            grasp = next((e for e in inside if e['kind'] == 'grasp' and e.get('lift_m') is not None), None)
            release = [e for e in inside if e['kind'] == 'release']
            if grasp:
                pooled.setdefault(f'segment{k}.grasp.lift_m', []).append(grasp['lift_m'])
            if release:
                pooled.setdefault(f'segment{k}.release.wrist_z', []).append(release[-1]['wrist'][2])
    for name, values in pooled.items():
        if len(values) == len(b['demos']):
            v = np.array(values, float)
            b['priors'][name] = {'mean': round(float(v.mean()), 3), 'n': len(v), 'values': [round(float(x), 3) for x in v],
                                 'std': round(float(np.sqrt((((v - v.mean()) ** 2).sum() + 0.02 ** 2) / len(v))), 3)}
    path.write_text(json.dumps(b, indent=1))


if __name__ == '__main__':
    main()
