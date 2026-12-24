"""Demo brief for LIBERO (jmy 2026-12-10; RoboTwin's rt_brief.py for one arm): the task's structure from the
demonstrations' measured gripper-centre poses and finger openings (`state.npz`; no action rows, no joint angles).

    python3 .agents/skills/practice-and-adapt/lb_brief.py runtime/experts --out memory/brief.json

Per demonstration: grasps (the fingers close: opening below 0.9 after they were open), releases (they open again),
lift heights, and the **rest boundaries**: the first moment at least SETTLE frames after a sub-goal is reached at
which the gripper has been open for SETTLE frames (no object in the hand, the object at rest). A segment is the stretch from one rest boundary to the next; `target` is the
operator's count of the task's sub-goals done then (what `rest_after` and the judgement use). The system's brief
(runtime/experts/brief.json) places the boundaries where the operator's count rose during the demonstration
(--progress, the operator's per-frame count); without it a boundary follows each release and the target counts the
releases. Positions are gripper-centre positions in the world frame (m), the frame of your proprioception; frames
index the demonstration's video and keyframes. Priors: mean, std (with one pseudo-observation of 2 cm / 30 % of a
duration), n.
"""
import argparse
import json
from pathlib import Path

import numpy as np

OPEN = 0.9     # finger opening at or above this: the gripper is open
SETTLE = 5     # frames after a sub-goal before a boundary (the object comes to rest)
MERGE = 10     # boundaries closer than this many frames are one


def load(demo):
    d = np.load(demo / 'state.npz')
    g = d['gripper']
    closed = g < OPEN
    first = int(np.argmax(~closed)) if (~closed).any() else len(g)
    closed[:first] = False  # the fingers start half open and open first: not a grasp
    return {'pos': d['ee_pose'][:, :3], 'closed': closed}


def events(s):
    edges = np.flatnonzero(np.diff(s['closed'].astype(int))) + 1
    out = [{'frame': int(f), 'kind': 'grasp' if s['closed'][f] else 'release',
            'ee': [round(float(x), 3) for x in s['pos'][f]]} for f in edges]
    for g, r in zip(out, out[1:]):  # lift: highest point between a grasp and the next release, above the grasp height
        if g['kind'] == 'grasp' and r['kind'] == 'release':
            z = s['pos'][g['frame']:r['frame'] + 1, 2]
            g['lift_m'] = round(float(z.max() - z[0]), 3); g['held_frames'] = r['frame'] - g['frame']
    return out, len(s['closed'])


def segments(s, evs, n, progress=None):
    """Rest boundaries: SETTLE frames after each rise of the operator's count (or each release), once the gripper has
    been open for SETTLE frames."""
    if progress is not None:
        best, rises = progress[0], []
        for f, p in enumerate(progress):
            if p > best:
                best = p; rises.append(f)
    else:
        rises = [e['frame'] for e in evs if e['kind'] == 'release']
    bounds = []
    for r in rises:
        f = r + SETTLE
        while f < n and s['closed'][f - SETTLE:f + 1].any():
            f += 1
        f = min(f, n - 1)
        if bounds and f - bounds[-1] < MERGE:
            bounds[-1] = f
        elif not bounds or f > bounds[-1]:
            bounds.append(f)
    out, start = [], 0
    for f in bounds:
        target = int(progress[f]) if progress is not None else sum(e['kind'] == 'release' for e in evs if e['frame'] < f)
        out.append({'frames': [start, f], 'target': target,
                    'events': [f"{x['frame']} {x['kind']}" for x in evs if start <= x['frame'] < f]})
        start = f
    return out


def prior(values, s0):
    v = np.array(values, float)
    return {'mean': round(float(v.mean()), 3), 'std': round(float(np.sqrt((((v - v.mean()) ** 2).sum() + s0 ** 2) / len(v))), 3),
            'n': len(v), 'values': [round(float(x), 3) for x in v]}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('experts', type=Path, help='directory with demo-*/state.npz')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--progress', type=Path, help="the operator's per-frame sub-goal counts (make_demos.py operator/progress.json)")
    a = p.parse_args()
    counts_of = json.loads(a.progress.read_text()) if a.progress else {}
    demos = sorted(d for d in a.experts.iterdir() if (d / 'state.npz').is_file())
    per, counts = {}, []
    for d in demos:
        s = load(d); evs, n = events(s)
        segs = segments(s, evs, n, counts_of[d.name]['progress'] if d.name in counts_of else None)
        per[d.name] = {'frames': n, 'events': evs, 'segments': segs}; counts.append(len(segs))
    k = max(set(counts), key=counts.count)
    keep = [d for d in per if len(per[d]['segments']) == k]
    priors = {}
    for i in range(k):
        rows = [per[d]['segments'][i] for d in keep]
        span = [r['frames'][1] - r['frames'][0] for r in rows]
        priors[f'segment{i + 1}.frames'] = prior(span, 0.3 * np.mean(span))
        for kind in ('grasp', 'release'):
            evs = [[e for e in per[d]['events'] if r['frames'][0] <= e['frame'] < r['frames'][1] and e['kind'] == kind]
                   for d, r in zip(keep, rows)]
            for j in range(min(map(len, evs))):  # only what every demonstration does in this segment
                for c, axis in enumerate('xyz'):
                    priors[f'segment{i + 1}.{kind}{j + 1}.ee_{axis}'] = prior([e[j]['ee'][c] for e in evs], 0.02)
                if kind == 'grasp' and all('lift_m' in e[j] for e in evs):
                    priors[f'segment{i + 1}.grasp{j + 1}.lift_m'] = prior([e[j]['lift_m'] for e in evs], 0.02)
    brief = {'demos': per, 'structure': {'segments': k, 'segment_counts': counts,
             'targets_at_boundaries': [per[keep[0]]['segments'][i]['target'] for i in range(k)]},
             'priors': priors,
             'notes': 'gripper-centre positions in the world frame; segment i ends at a rest boundary (the gripper open '
                      'after a sub-goal); declare those boundaries in strategy.json ("rest_after": target, the '
                      "operator's count then)"}
    a.out.parent.mkdir(parents=True, exist_ok=True); a.out.write_text(json.dumps(brief, indent=1))
    print(f'{len(demos)} demos; segments per demo {counts}; canonical {k}')
    for i, seg in enumerate(per[keep[0]]['segments']):
        print(f'  segment {i + 1}: operator target (rest_after) {seg["target"]}; events {seg["events"]}')
    for name, v in priors.items():
        print(f'  {name}: {v["mean"]} +- {v["std"]} (n={v["n"]})')
    print(f'brief -> {a.out}')


if __name__ == '__main__':
    main()
