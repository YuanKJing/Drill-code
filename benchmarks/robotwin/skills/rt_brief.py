"""Demo brief for RoboTwin (jmy 2026-11-26, after ywang's newstruct brief): the task's structure from the
demonstrations' measured wrist poses and gripper openings (`state.npz`; no action rows, no joint angles).

    python3 .agents/skills/practice-and-adapt/rt_brief.py runtime/experts --out memory/brief.json

Per demonstration and per arm: grasps (gripper closes), releases (opens), handovers (a release while the other gripper
holds near it), lift heights, and the **rest boundaries**: the first moment after a placement at which both grippers
are open (no hand on an object). A segment is the stretch from one rest boundary to the next; `placements_done` is how
many objects have been put down (not handed over) by its end; `target` is the operator's count of sub-goals done
then (what `rest_after` and the judgement use; `--first-counted 2` for tasks whose first placement completes no
sub-goal, e.g. the base bowl of a stack or the first block of a row; set by task by default; jmy 11-26 fix).
Positions are wrist positions in the world frame (m), the same frame as your robot's proprioception. Frames index the
demonstration's video and keyframes. Priors: mean, std (with one pseudo-observation of 2 cm / 30 % of a duration), n.
"""
import argparse
import json
from pathlib import Path

import numpy as np

ARMS = ('left', 'right')
SETTLE = 5          # frames after a release before a boundary (the object comes to rest)
HANDOVER_M = 0.30   # the other arm grasped near this one while it held: its release is a handover
MERGE = 10          # boundaries closer than this many frames are one
# the placement that completes the operator's first sub-goal (must match rax_robotwin/session.py progress()):
# a stack counts bowls on another bowl, a row counts blocks next to the previous one
FIRST_COUNTED = {'stack_bowls_three': 2, 'blocks_ranking_rgb': 2, 'stack_blocks_three': 2, 'hanging_mug': 2}  # hanging_mug: the operator counts only the hung mug


def load(demo, closed_below=0.5, min_grasp=0):
    """closed: gripper opening below `closed_below`; closures shorter than `min_grasp` frames are not grasps (jmy 12-13:
    RoboDojo's grippers hold wide objects at 0.51-0.59 and its demonstrators touch and let go in 1-11 frames)."""
    d = np.load(demo / 'state.npz'); s = {}
    for a in ARMS:
        c = d[f'{a}_gripper'] < closed_below
        edges = np.flatnonzero(np.diff(np.r_[0, c.astype(int), 0]))
        for b, e in zip(edges[::2], edges[1::2]):
            if e - b < min_grasp:
                c[b:e] = False
        s[a] = {'pos': d[f'{a}_wrist_pose'][:, :3], 'closed': c}
    return s


def events(s):
    n = len(s['left']['pos']); out = []
    for a in ARMS:
        edges = np.flatnonzero(np.diff(s[a]['closed'].astype(int))) + 1
        for f in edges:
            out.append({'frame': int(f), 'arm': a, 'kind': 'grasp' if s[a]['closed'][f] else 'release',
                        'wrist': [round(float(x), 3) for x in s[a]['pos'][f]]})
    out.sort(key=lambda e: e['frame'])
    held = {}
    for e in out:  # a release is a handover when the other arm grasped, near it, while this arm held
        if e['kind'] == 'grasp':
            held[e['arm']] = e['frame']; continue
        other, since = ('right' if e['arm'] == 'left' else 'left'), held.pop(e['arm'], None)
        took = [x for x in out if x['arm'] == other and x['kind'] == 'grasp' and since is not None and since < x['frame'] < e['frame']]
        if took and np.linalg.norm(s[other]['pos'][took[-1]['frame']] - s[e['arm']]['pos'][took[-1]['frame']]) < HANDOVER_M:
            e['kind'] = 'handover'
    grasp_at = {}
    for e in out:  # lift: highest wrist between a grasp and the arm's next opening, above the grasp height
        if e['kind'] == 'grasp':
            grasp_at[e['arm']] = e
        elif e['arm'] in grasp_at:
            g = grasp_at.pop(e['arm']); z = s[e['arm']]['pos'][g['frame']:e['frame'] + 1, 2]
            g['lift_m'] = round(float(z.max() - z[0]), 3); g['held_frames'] = e['frame'] - g['frame']
    return out, n


def segments(s, evs, n, first=1):
    """Rest boundaries: the first frame, SETTLE frames after a release or handover, with both grippers open."""
    both_open = ~s['left']['closed'] & ~s['right']['closed']
    bounds = []
    for e in evs:
        if e['kind'] in ('release', 'handover'):
            f = e['frame'] + SETTLE
            while f < n and not both_open[f]:
                f += 1
            if f < n:
                if bounds and f - bounds[-1] < MERGE:
                    bounds[-1] = f
                elif not bounds or f > bounds[-1]:
                    bounds.append(f)
    out, start = [], 0
    for f in bounds + ([n - 1] if not bounds or bounds[-1] < n - 1 - MERGE and any(e['frame'] >= bounds[-1] for e in evs) else []):
        seg = [x for x in evs if start <= x['frame'] < f]
        if seg:
            out.append({'frames': [start, f], 'arms': sorted({x['arm'] for x in seg}),
                        'placements_done': sum(x['kind'] == 'release' for x in evs if x['frame'] < f),
                        'target': max(0, sum(x['kind'] == 'release' for x in evs if x['frame'] < f) - (first - 1)),
                        'events': [f"{x['frame']} {x['arm']} {x['kind']}" for x in seg]})
        start = f
    return out


def prior(values, s0):
    v = np.array(values, float)
    return {'mean': round(float(v.mean()), 3), 'std': round(float(np.sqrt((((v - v.mean()) ** 2).sum() + s0 ** 2) / len(v))), 3),
            'n': len(v), 'values': [round(float(x), 3) for x in v]}


def add_height_priors(brief):
    """Heights do not depend on which arm acts (jmy 12-03): per stage, the lift of its grasp and the wrist height at its
    release, pooled over the arms (segment<k>.grasp.lift_m, segment<k>.release.wrist_z), when every demonstration has
    them; the same statistic as the other priors (one pseudo-observation of 2 cm)."""
    pooled = {}
    full = [d for d in brief['demos'].values() if len(d.get('segments', [])) == brief['structure']['segments']]
    for demo in full:
        for k, seg in enumerate(demo['segments'], 1):
            lo, hi = seg['frames']
            inside = [e for e in demo['events'] if lo <= e['frame'] < hi]
            grasp = next((e for e in inside if e['kind'] == 'grasp' and e.get('lift_m') is not None), None)
            release = [e for e in inside if e['kind'] == 'release']
            if grasp:
                pooled.setdefault(f'segment{k}.grasp.lift_m', []).append(grasp['lift_m'])
            if release:
                pooled.setdefault(f'segment{k}.release.wrist_z', []).append(release[-1]['wrist'][2])
    for name, values in pooled.items():
        if full and len(values) == len(full):
            brief['priors'][name] = prior(values, 0.02)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('experts', type=Path, help='directory with demo-*/state.npz')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--first-counted', type=int, help='the placement that completes the first sub-goal (default: by task)')
    p.add_argument('--closed-below', type=float, default=0.5, help='gripper opening under which it holds (0 closed .. 1 open)')
    p.add_argument('--min-grasp', type=int, default=0, help='frames a closure must last to be a grasp')
    a = p.parse_args()
    task = a.experts.resolve().parent.name.removesuffix('_random')
    a.first_counted = a.first_counted or FIRST_COUNTED.get(task, 1)
    demos = sorted(d for d in a.experts.iterdir() if (d / 'state.npz').is_file())
    per, counts = {}, []
    for d in demos:
        s = load(d, a.closed_below, a.min_grasp); evs, n = events(s); segs = segments(s, evs, n, a.first_counted)
        per[d.name] = {'frames': n, 'events': evs, 'segments': segs}; counts.append(len(segs))
    k = max(set(counts), key=counts.count)
    priors = {}
    for i in range(k):
        rows = [per[d]['segments'][i] for d in per if len(per[d]['segments']) == k]
        priors[f'segment{i + 1}.frames'] = prior([r['frames'][1] - r['frames'][0] for r in rows], 0.3 * np.mean([r['frames'][1] - r['frames'][0] for r in rows]))
        keep = [d for d in per if len(per[d]['segments']) == k]
        for arm in ARMS:
            for kind in ('grasp', 'release', 'handover'):
                evs = [[e for e in per[d]['events'] if r['frames'][0] <= e['frame'] < r['frames'][1]
                        and e['kind'] == kind and e['arm'] == arm] for d, r in zip(keep, rows)]
                for j in range(min(map(len, evs))):  # only what every demo does in this segment
                    for c, axis in enumerate('xyz'):
                        priors[f'segment{i + 1}.{arm}.{kind}{j + 1}.wrist_{axis}'] = prior([e[j]['wrist'][c] for e in evs], 0.02)
                    if kind == 'grasp' and all('lift_m' in e[j] for e in evs):
                        priors[f'segment{i + 1}.{arm}.grasp{j + 1}.lift_m'] = prior([e[j]['lift_m'] for e in evs], 0.02)
    brief = {'demos': per, 'structure': {'segments': k, 'segment_counts': counts,
             'placements_at_boundaries': [per[d]['segments'][i]['placements_done'] for d in per if len(per[d]['segments']) == k
                                          for i in range(k)][:k],
             'targets_at_boundaries': [per[d]['segments'][i]['target'] for d in per if len(per[d]['segments']) == k
                                       for i in range(k)][:k]},
             'priors': priors,
             'notes': 'wrist positions in the world frame; segment i ends at a rest boundary (both grippers open after a '
                      'placement); declare those boundaries in strategy.json ("rest_after": target, the operator\'s count then)'}
    add_height_priors(brief)
    a.out.parent.mkdir(parents=True, exist_ok=True); a.out.write_text(json.dumps(brief, indent=1))
    print(f'{len(demos)} demos; segments per demo {counts}; canonical {k}')
    for i, seg in enumerate(next(per[d]['segments'] for d in per if len(per[d]['segments']) == k)):
        print(f'  segment {i + 1}: arms {seg["arms"]}, placements done at its end {seg["placements_done"]}, operator target (rest_after) {seg["target"]}; events {seg["events"]}')
    for name, v in priors.items():
        print(f'  {name}: {v["mean"]} +- {v["std"]} (n={v["n"]})')
    print(f'brief -> {a.out}')


if __name__ == '__main__':
    main()
