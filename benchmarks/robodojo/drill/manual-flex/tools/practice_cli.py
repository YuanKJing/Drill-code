"""Judged segment practice in one command (jmy 2026-11-25, after ywang's d3 `rm.py stage/trial`; RoboDojo port
2026-12-08). Run it inside an active exploration episode; it drives your code/s1 program through the same robot
interface as your scripts. Robot time is counted in units of the task's step limit (1 unit = one whole episode's
steps); RoboDojo has no unit budget, so units here only bound what a call may spend.

  stage: run --steps (optional) from the current scene, then ask the operator whether at least --target sub-goals are
         done with the scene at rest; if so, keep that scene as the rest state --name.
      python3 .agents/skills/practice-and-adapt/practice_cli.py stage --name seg2 --steps grasp,lift,place --target 1
  trial: restore the rest state --rest, run --steps to their end (checks advisory), judge against --target; per
         parameter variant, --repeat times. Stops before a trial when fewer than --reserve units would be left.
      python3 .agents/skills/practice-and-adapt/practice_cli.py trial --rest seg2 --steps grasp2,lift2,place2 --target 2 \
          --repeat 3 --variants '[{}, {"grasp_dz": -0.01}]'

  drill: the whole program, segment by segment, from the current scene (the episode start): after each segment the
         operator judges its --segments target; a failed segment is retried in place from its stored start, up to
         --repeat tries in all, and the drill stops at a segment that never passes. --segments names each segment's
         last step and target, in order (the steps between come from strategy.json); without --segments, the
         steps of strategy.json that carry "rest_after": k end the segments.
      python3 .agents/skills/practice-and-adapt/practice_cli.py drill --segments '[["left_placed", 1], ["right_placed", 2]]' \
          --repeat 3

  practice: the inner loop, without the agent (jmy 2026-11-27, ywang's `tune`): per segment, generations of samples
         of its parameters (CEM: 5 samples around the current values with their `std`, inside their `range`, plus the
         current values) run from the segment's kept start states on up to 3 layouts and judged by the operator; the
         best sample, if it beats the current values, is confirmed on the other kept layouts and then written to
         params.json; the next generation goes to a segment drawn by its pass rate and cost (Thompson). Segments come
         from "rest_after" in strategy.json. Stops when every segment passes 90%, nothing is left to try, or this
         call's units are spent (--units; default a third of what is left above 2 units). Ledger in
         memory/practice_ledger.json; ends by restoring this episode's start, ready for a whole run.
      python3 .agents/skills/practice-and-adapt/practice_cli.py practice

Prints one JSON reply: judged ok counts, the progress seen, per check how often it held, raised a false alarm (failed
on a judged-ok trial) or missed (held on a judged failure), and the units left.
"""
import argparse
import time
import importlib.util
import json
from pathlib import Path

from api.runtime import Context

RUNTIME = Path('.agents/skills/component-system/s1/runtime.py')
REST = 'robodojo_rest'
STATUS = 'robodojo_status'
PRACTICE_UNITS = 3.0  # RoboDojo: what one practice call may spend when neither --units nor the system says


def load_runtime():
    spec = importlib.util.spec_from_file_location('s1rt', RUNTIME)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Replies:
    """ctx whose robodojo_rest / robodojo_status replies are values (an MCP reply carries its value as the JSON text
    block; fix 2026-11-25: read raw, every judgement looked failed); robot replies stay raw for the S1 runtime."""

    def __init__(self, ctx):
        self.ctx = ctx

    def call(self, tool, **args):
        reply = self.ctx.call(tool, **args)
        if tool not in (REST, STATUS) or not isinstance(reply, dict) or 'content' not in reply:
            return reply
        text = next((b.get('text') for b in reply['content'] if b.get('type') == 'text'), None)
        return json.loads(text) if text else {}


def _find(value, key):
    if isinstance(value, dict):
        if key in value:
            return value[key]
        for v in value.values():
            found = _find(v, key)
            if found is not None:
                return found
    return None


def units_left(ctx):
    return None  # RoboDojo: no robot-time budget (episodes bound both arms); a call is bounded by its allowance


def robot_units(ctx):
    """Robot time so far, all branches (discarded ones too), in units of the task's step limit."""
    st = ctx.call(STATUS) or {}
    steps = _find(st, 'total_interaction_steps')
    limit = _find(st, 'native_reference_step_limit') or _find(st, 'episode_step_limit')
    return None if steps is None or not limit else float(steps) / float(limit)


def drill(ctx, rt, a):
    """Segment-by-segment whole run with retries in place (jmy 2026-11-25, arm DR): one JSON row per segment."""
    steps_all = json.loads((Path(a.root) / 'strategy.json').read_text())['steps']
    order = [s['id'] for s in steps_all]
    # without --segments: the rest boundaries declared in strategy.json ("rest_after": sub-goals done after that step)
    segments = json.loads(a.segments) or [[s['id'], int(s['rest_after'])] for s in steps_all if 'rest_after' in s]
    if not segments:
        raise SystemExit('drill needs segments: --segments, or "rest_after": k on the last step of each segment')
    start, rows = 0, []
    tag = a.tag or f'd{int(time.time()) % 1000000}'  # kept states of this drill: <tag>s0 (start), <tag>s1, ...
    rt.rest_store(ctx, f'{tag}s0')
    for k, (last, target) in enumerate(segments):
        steps = order[start:order.index(last) + 1]
        row = {'segment': k + 1, 'steps': [steps[0], steps[-1]], 'target': target, 'tries': 0, 'ok': False,
               'progress': [], 'rest': [], 'first_failed': []}
        while row['tries'] < a.repeat and not row['ok']:
            left = units_left(ctx)
            if left is not None and left < a.reserve + 0.5:
                row['stopped'] = f'{left:.2f} units left; kept {a.reserve} for the closing whole runs'; break
            if row['tries']:
                rt.rest_restore(ctx, f'{tag}s{k}')
            summary = rt.run(ctx, a.root, only=steps, advisory=True)
            verdict = ctx.call(REST, op='judge', target=int(target))
            if not json.loads(a.segments) and verdict.get('of') is not None and int(segments[-1][1]) != verdict['of']:  # jmy 11-26
                raise SystemExit(f"segment targets {[s[1] for s in segments]} do not end at the operator's count of "
                                 f"{verdict['of']} sub-goals: use the brief's operator targets (rt_brief.py)")
            row['tries'] += 1; row['ok'] = bool(verdict.get('ok'))
            row['progress'].append(verdict.get('progress')); row['rest'].append(verdict.get('rest'))
            row['first_failed'].append(summary.get('first_failed_subgoal'))
            if summary.get('episode_over'):
                row['stopped'] = 'episode over'; break
        rows.append(row)
        if not row['ok'] or row.get('stopped'):
            break
        try:
            rt.rest_store(ctx, f'{tag}s{k + 1}')
        except Exception as error:  # not at rest after a judged-ok segment
            row['stopped'] = repr(error)[:200]; break
        start = order.index(last) + 1
    failing = next((r['segment'] for r in rows if not r['ok']), None)
    print(json.dumps({'segments': rows, 'first_failing_segment': failing, 'states': f'{tag}s0 .. {tag}s{len(rows) - (0 if rows and rows[-1]["ok"] else 1)}',
                      'units_left': units_left(ctx)}))


def _refs(args, out):
    if isinstance(args, str) and args.startswith('$'):
        out.add(args[1:])
    elif isinstance(args, dict):
        for v in args.values():
            _refs(v, out)
    elif isinstance(args, list):
        for v in args:
            _refs(v, out)
    return out


# jmy 11-27: ywang's search (imprint/newstruct/autotune.py, Drill v1b `tune`): per segment, generations of CEM samples
# of its parameters from stored start states on several layouts, Thompson allocation over segments, a winner confirmed
# on the other layouts before it is written to params.json. Trials are judged by the operator (d3) instead of the
# program's checks; the checks' agreement with those judgements (trust) and the attributed cells are reported only.
POP, ELITE, PER_GEN, THRESHOLD, STD_FLOOR, TRUST, RESERVE = 4, 2, 2, 0.9, 0.05, 5, 2.0
# jmy 12-09 (RoboDojo): 3 samples on 2 layouts per generation (RoboTwin: 5 on 3). A build_tower stage trial takes
# 90-315 steps (1.2 s each), so a RoboTwin-sized generation of a long stage needed 4.5-5.4 units, past an episode.
MARGIN = 2  # jmy 11-28: a commit needs at least 2 more layouts won than lost against the current values


class _Out(Exception):
    """The allowance (or the episode) is used up."""


def practice(ctx, rt, a):
    """Agent-free inner loop over segments (see the module text)."""
    import hashlib
    import math
    import re
    import numpy as np
    root = Path(a.root)
    steps_all = json.loads((root / 'strategy.json').read_text())['steps']
    order = [s['id'] for s in steps_all]
    ends = [(s['id'], int(s['rest_after'])) for s in steps_all if 'rest_after' in s]
    if not ends:
        raise SystemExit('practice needs segments: "rest_after": k on the last step of each segment in strategy.json')
    segs, start = [], 0
    for last, target in ends:
        segs.append({'steps': order[start:order.index(last) + 1], 'target': target}); start = order.index(last) + 1
    if a.whole:  # ywang's tune mode "whole": the whole program is one segment, every trial a whole run from a kept start
        segs = [{'steps': order[:order.index(ends[-1][0]) + 1], 'target': ends[-1][1]}]
    params = json.loads((root / 'params.json').read_text())
    filled = []  # v2 (jmy 11-27): a float parameter without a search spec gets the system's (10% of |value|, +- 3 std)
    bp = Path('runtime/experts/brief.json')
    priors = json.loads(bp.read_text()).get('priors', {}) if bp.is_file() else {}
    centre = {}  # jmy 11-28: a parameter tied to a demo prior is searched around the demonstrated mean and spread
    for n, v in params.items():
        if isinstance(v, dict) and type(v.get('value')) is float and v.get('prior') in priors:
            pm, ps = float(priors[v['prior']]['mean']), max(float(priors[v['prior']]['std']), 1e-4)
            v['std'], v['range'] = round(ps, 5), [round(min(v['value'], pm - 3 * ps), 5), round(max(v['value'], pm + 3 * ps), 5)]
            centre[n] = pm
    for n, v in params.items():
        if isinstance(v, dict) and type(v.get('value')) is float and not n.startswith('V.') \
                and not (v.get('std') and isinstance(v.get('range'), list)):
            s = round(0.1 * abs(v['value']), 5) or 0.01
            v['std'], v['range'] = s, [round(v['value'] - 3 * s, 5), round(v['value'] + 3 * s, 5)]; filled.append(n)
    tunable = lambda n: (isinstance(params.get(n), dict) and isinstance(params[n].get('value'), (int, float))
                         and float(params[n].get('std') or 0) > 0 and isinstance(params[n].get('range'), list))
    step_of = {s.get('subgoal'): s['id'] for s in steps_all}
    for g in segs:  # every tunable parameter the segment's steps read (jmy 11-27: autotune gives a parameter read by
        # several segments to the first only, which left a failing later segment nothing to search; a commit therefore
        # resets every segment's results, since earlier segments may read the changed values too)
        g['params'] = sorted(n for s in steps_all if s['id'] in g['steps'] for n in _refs(s.get('args', {}), set()) if tunable(n))
        g['params'] = sorted(set(g['params']))
    led_path = Path(a.ledger)
    led = json.loads(led_path.read_text()) if led_path.is_file() else {}
    trust = led.setdefault('checks', {})   # per check: agreed / disagreed with the operator
    cells = led.setdefault('cells', {})    # attributed failures: "segment k | step" -> count
    sig = lambda: hashlib.sha256(b''.join((root / f).read_bytes() for f in sorted(
        x.name for x in root.iterdir() if x.suffix in ('.py', '.json')))).hexdigest()[:12]
    st = led.get('tune') or {}
    if st.get('sig') != sig():  # first call, or the agent edited the program: what was measured is about another one
        st = {'sig': None, 'seg': {}, 'calls': 0}
    st['calls'] += 1
    rng = np.random.default_rng([st['calls'], 1]); rng_pick = np.random.default_rng([st['calls'], 2])
    seg = lambda i: st['seg'].setdefault(str(i + 1), {'mean': {}, 'std': {}, 'std0': {}, 'inc': {}, 'ptr': 0,
                                                      'cost_sum': 0.0, 'cost_n': 0, 'generations': 0, 'commits': 0})
    try:
        loop = ctx.call(REST, op='practice_start').get('inner_loop') or {}
    except Exception:
        loop = {}
    listing = ctx.call(REST, op='list')
    kept = set(listing.get('kept_across_episodes', [])) | set(listing.get('rests', []))
    tag = a.tag or f'p{int(time.time()) % 1000000}'
    mine = sorted(n for n in listing.get('rests', []) if re.fullmatch(r'(ep|p)\d+s0', n))  # this episode's layout, once
    here = mine[0] if mine else None
    if not mine:
        try:
            rt.rest_store(ctx, f'{tag}s0'); kept.add(f'{tag}s0'); here = f'{tag}s0'
        except Exception:
            pass  # not at rest: no start of this episode is kept
    layouts = sorted(n for n in kept if re.fullmatch(r'.+?s0', n))  # one start state per layout (or per practice call)
    first = robot_units(ctx)
    allow = a.units if a.units is not None else PRACTICE_UNITS
    status_loop = (ctx.call(STATUS) or {}).get('inner_loop') or {}
    if loop.get('due'):  # triggered by the system: its allowance, not the caller's
        allow = float(status_loop.get('allowance_units', allow))
    if a.wall is None:  # most of the episode's wall limit (the system runs it at the episode's start)
        a.wall = 0.6 * float(status_loop.get('episode_seconds')
                             or _find(ctx.call(STATUS) or {}, 'episode_timeout_seconds') or 1800)
    rows, n_trial, committed, history = [], [0], {}, []
    floor = [0.0]  # jmy 11-28: a trial that fails before any motion costs no rows; the allowance still counts it
    MIN_TRIAL = 0.05  # (observation and the operator's look), or a never-starting segment loops until the wall
    spent = lambda: ((robot_units(ctx) - first) if first is not None else 0.0) + floor[0]

    t0, walls = time.time(), []
    bad = set()  # jmy 12-04: start states from which a segment cannot start (nothing moved); never used again
    void = lambda sid: {'from': sid, 'ok': False, 'end': None, 'progress': 0, 'void': True, 'failed_step': None}

    def trial(i, sid, over=None):
        if sid in bad:
            return void(sid)
        g = seg(i)
        est = g['cost_sum'] / g['cost_n'] if g['cost_n'] else 1.0 / len(segs)
        left = units_left(ctx)
        if spent() + est > allow or (left is not None and left - est < RESERVE):
            raise _Out('allowance')
        if a.wall and time.time() - t0 + 1.5 * (max(walls) if walls else 120) > a.wall:
            raise _Out('wall time of this episode')  # the simulator ends an episode after its wall limit
        w0 = time.time()
        before = robot_units(ctx)
        rt.rest_restore(ctx, sid)
        summary = rt.run(ctx, a.root, only=segs[i]['steps'], overrides=over or None, advisory=True)
        verdict = ctx.call(REST, op='judge', target=segs[i]['target'])
        if verdict.get('of') is not None and segs[-1]['target'] != verdict['of']:
            raise SystemExit(f"rest_after targets {[s['target'] for s in segs]} do not end at the operator's count of "
                             f"{verdict['of']} sub-goals: use the brief's operator targets (rt_brief.py) in strategy.json")
        cost = (robot_units(ctx) - before) if before is not None else 0.0
        floor[0] += max(0.0, MIN_TRIAL - cost)
        if before is not None and cost <= 1e-6:  # jmy 12-04: no motion, so the segment had nothing it could do from here
            bad.add(sid); kept.discard(sid)      # (12-04 put_bottles: a knocked-over bottle failed 6 times, an
            rows.append({'segment': i + 1, 'from': sid, 'variant': over or {}, 'ok': False, 'void': True,  # already done
                         'progress': verdict.get('progress'), 'units': 0.0})                             # one passed twice)
            return void(sid)
        g['cost_sum'] += cost; g['cost_n'] += 1; walls.append(time.time() - w0)
        ok = bool(verdict.get('ok'))
        passed, attempted = set(summary.get('passed_subgoals') or []), summary.get('attempted_subgoals') or []
        for sg in attempted:  # a check agrees when it held on a judged-ok trial or failed on a judged failure
            c = trust.setdefault(sg, {'agree': 0, 'disagree': 0, 'gating': False})
            held = sg in passed
            if ok and not held or (not ok and held and sg == attempted[-1]):
                c['disagree'] += 1; c['gating'] = False
            elif ok and held or (not ok and not held):
                c['agree'] += 1
            c['gating'] = c['gating'] or (c['agree'] >= TRUST and c['disagree'] == 0)
        blame = None
        if not ok:  # attributed to the first failed check that has earned trust
            sg = next((x for x in attempted if x not in passed and trust.get(x, {}).get('gating')), None)
            if sg and step_of.get(sg):
                blame = f'{i + 1} | {step_of[sg]}'; cells[blame] = cells.get(blame, 0) + 1
        end = None
        if ok and i + 1 < len(segs) and verdict.get('progress') == segs[i]['target']:  # jmy 12-04: only at its boundary
            n_trial[0] += 1; name = f'{tag}s{i + 1}_{n_trial[0]}'
            try:
                rt.rest_store(ctx, name); end = name; kept.add(name)
            except Exception:
                pass
        rows.append({'segment': i + 1, 'from': sid, 'variant': over or {}, 'ok': ok, 'progress': verdict.get('progress'),
                     'first_failed': summary.get('first_failed_subgoal'), 'attributed_to': blame, 'units': round(cost, 3)})
        if summary.get('episode_over'):
            raise _Out('episode over')
        failed = next((x for x in attempted if x not in passed), None)
        return {'from': sid, 'ok': ok, 'end': end, 'progress': len(segs[i]['steps']) if ok else len(passed & set(attempted)),
                'failed_step': step_of.get(failed)}

    def incumbent(j, lay, sid):
        r = seg(j)['inc'].get(lay)
        if r is not None and r['from'] == sid and (r['end'] is None or r['end'] in kept or r['end'] in bad):
            return r
        r = seg(j)['inc'][lay] = trial(j, sid)
        return r

    def start_of(i, lay):
        j0, sid = 0, lay  # jmy 12-08 (RoboDojo): from the deepest stage end a whole run kept on that layout
        for j in range(i, 0, -1):
            b = f"{lay}.b{segs[j - 1]['target']}"
            if b in kept and b not in bad:
                j0, sid = j, b; break
        for j in range(j0, i):
            r = incumbent(j, lay, sid)
            if not r['ok'] or r['end'] is None or r['end'] in bad:  # jmy 12-04: a layout whose start went bad is done
                return None
            sid = r['end']
        return sid

    counts = lambda i: (sum(r['ok'] for k, r in seg(i)['inc'].items() if k in layouts),
                        sum(not r['ok'] and not r.get('void') for k, r in seg(i)['inc'].items() if k in layouts))
    k_mean = lambda i: (counts(i)[0] + 1) / (sum(counts(i)) + 2)
    key = lambda rs: (sum(r['ok'] for r in rs), sum(r['progress'] for r in rs))

    def generation(i):
        g, names, states, tried = seg(i), segs[i]['params'], [], 0
        n0 = len(rows)  # trials run (a trial that fails before any motion costs no units but still counts)
        pend = st.get('pending')
        if pend and pend['seg'] == i:  # jmy 11-28: a generation cut short by an earlier call's allowance goes on
            states = [tuple(s) for s in pend['states']]
            return finish(i, g, names, states, pend['cands'], pend['results'], pend['done'], n0)
        while len(states) < PER_GEN and tried < len(layouts):  # the incumbent on the next layouts of the pool
            lay = layouts[g['ptr'] % len(layouts)]
            sid = start_of(i, lay)
            r = incumbent(i, lay, sid) if sid is not None else None
            g['ptr'] += 1; tried += 1
            if r is not None and not r.get('void'):
                states.append((lay, sid, r))
        failing = {r.get('failed_step') for _, _, r in states if not r['ok']} - {None}
        if failing:  # jmy 12-04: search only what the failing steps read (a failed pick is not fixed by the drop height)
            names = [n for n in names if any(n in _refs(s.get('args', {}), set()) for s in steps_all if s['id'] in failing)]
        if not (states and names) or not counts(i)[1]:  # jmy: no search while the current values pass everywhere tried
            return len(rows) - n0
        for n in names:
            if n not in g['mean']:
                g['mean'][n], g['std'][n] = centre.get(n, float(params[n]['value'])), float(params[n]['std']); g['std0'][n] = g['std'][n]
        lo = {n: float(params[n]['range'][0]) for n in names}; hi = {n: float(params[n]['range'][1]) for n in names}
        cands = [{n: round(float(np.clip(rng.normal(g['mean'][n], g['std'][n]), lo[n], hi[n])), 5) for n in names}
                 for _ in range(POP - 1)]
        return finish(i, g, names, states, cands, [[] for _ in cands], 0, n0)

    def finish(i, g, names, states, cands, results, done, n0):
        try:
            for k in range(done, len(states)):  # layout by layout; a call that runs out keeps the rest for the next
                lay, sid, _ = states[k]
                for c, th in enumerate(cands):
                    if len(results[c]) <= k:
                        results[c].append(trial(i, sid, th))
                done = k + 1
        except _Out:
            st['pending'] = {'seg': i, 'states': states, 'cands': cands, 'results': results, 'done': done}
            raise
        st.pop('pending', None)
        if True:
            if done:
                inc = [r for _, _, r in states[:done]]
                keys = [key(inc)] + [key(rs[:done]) for rs in results]
                thetas = [{n: float(params[n]['value']) for n in names}] + cands
                rank = sorted(range(len(keys)), key=lambda c: (-keys[c][0], -keys[c][1], c))
                for n in names:  # refit on the elites
                    arr = np.array([thetas[c][n] for c in rank[:ELITE]])
                    g['mean'][n] = float(arr.mean()); g['std'][n] = float(max(arr.std(), STD_FLOOR * g['std0'][n]))
                best = rank[0] if rank[0] else rank[1]
                alts = [th for th, rs in zip(cands, results) if len(rs[:done]) >= 2 and all(r['ok'] for r in rs[:done])]
                for th in alts:  # jmy 12-08 (V2): values that passed on every kept layout tried; in-place tries use them
                    for n, v in th.items():
                        alt = params[n].setdefault('alternatives', [])
                        if v not in alt and v != params[n]['value']:
                            alt[:] = (alt + [v])[-3:]
                if alts:
                    (root / 'params.json').write_text(json.dumps(params, indent=1))
                rec = {'segment': i + 1, 'layouts': done, 'scores': [list(k) for k in keys], 'commit': False}
                if keys[best] > keys[0]:
                    won = confirm(i, cands[best - 1], states[:done], results[best - 1][:done])
                    if won:
                        commit(i, cands[best - 1], won); rec['commit'] = True
                g['generations'] += 1; history.append(rec)
        return len(rows) - n0

    def confirm(i, theta, states, results):
        """The winner also runs on the other layouts the incumbent has a result for; given up once it has failed on
        more layouts than the incumbent in all; kept when it still ranks above the incumbent (autotune.confirm) and,
        jmy 11-28, wins at least MARGIN more layouts than it loses against the current values (paired by layout)."""
        g, states, results = seg(i), list(states), list(results)
        seen_l = {lay for lay, _, _ in states}
        others = [(lay, r) for lay, r in g['inc'].items() if lay in layouts and lay not in seen_l and r['from'] in kept]
        inc = [r for _, _, r in states] + [r for _, r in others]
        allowed = sum(not r['ok'] for r in inc)
        for lay, r_inc in others:
            if sum(not r['ok'] for r in results) > allowed:
                return None
            results.append(trial(i, r_inc['from'], theta)); states.append((lay, r_inc['from'], r_inc))
        wins = sum(r['ok'] and not ri['ok'] for r, ri in zip(results, inc))
        losses = sum(ri['ok'] and not r['ok'] for r, ri in zip(results, inc))
        return list(zip(states, results)) if key(results) > key(inc) and wins - losses >= MARGIN else None

    def commit(i, theta, won):
        for n, v in theta.items():
            params[n].setdefault('tuned', {'from': params[n]['value']}); params[n]['value'] = v
            params[n].setdefault('tested', []).append(v); committed[n] = v
        (root / 'params.json').write_text(json.dumps(params, indent=1))
        for j in range(len(segs)):  # results measured with the old values are void (shared parameters)
            seg(j)['inc'] = {}
        seg(i)['inc'] = {lay: r for (lay, _, _), r in won}
        seg(i)['commits'] += 1

    stop = None
    if not layouts:
        stop = 'no kept start state (the scene is not at rest)'
    closed, blocked = set(), set()
    after = (loop or status_loop).get('after')  # jmy 12-08 (RoboDojo): a system call starts at the stage that stopped
    focus = next((k for k, g in enumerate(segs) if g['target'] > after), None) if loop.get('due') and after is not None else None
    try:
        while stop is None:
            eligible = [i for i in range(len(segs)) if i not in closed and i not in blocked and k_mean(i) < THRESHOLD]
            if not eligible:
                stop = 'every segment passes' if all(k_mean(i) >= THRESHOLD for i in range(len(segs))) else 'nothing left to try'
                break
            score = {}
            for j in eligible:  # Thompson: one draw of each segment's pass rate
                s, f = counts(j); c = seg(j)['cost_sum'] / seg(j)['cost_n'] if seg(j)['cost_n'] else 1.0 / len(segs)
                score[j] = -math.log(max(float(rng_pick.beta(s + 1, f + 1)), 1e-12)) / max(c, 0.02)
            i = max(eligible, key=lambda j: (score[j], -j))
            if st.get('pending') and st['pending']['seg'] in eligible:
                i = st['pending']['seg']
            elif focus in eligible:
                i = focus
            was_focus, focus = i == focus, None
            if not generation(i):
                blocked.add(i)
            if was_focus and counts(i)[0] and not counts(i)[1]:  # jmy 12-09 (RoboDojo): no failure to search
                # from, so the call ends rather than measure every other segment (55 min and 2.5 units in the test)
                stop = f'segment {i + 1}, where the run stopped, passed from every kept start tried'
    except _Out as e:
        stop = f'{e.args[0]}: {spent():.2f} of {allow:.2f} units'
    st['sig'] = sig(); led['tune'] = st
    led_path.parent.mkdir(parents=True, exist_ok=True); led_path.write_text(json.dumps(led, indent=1))
    summary = {'segments': {str(i + 1): {'ok': counts(i)[0], 'fail': counts(i)[1], 'pass_rate': round(k_mean(i), 3),
                                         'params': segs[i]['params'], 'generations': seg(i)['generations'],
                                         'commits': seg(i)['commits']} for i in range(len(segs))},
               'generations': history, 'committed_params': committed, 'stopped_because': stop,
               'attributed_cells': cells, 'trusted_checks': sorted(k for k, v in trust.items() if v['gating']),
               'checks': trust, 'failed_trials': [r for r in rows if not r['ok']][-30:]}
    Path('memory').mkdir(exist_ok=True); Path('memory/practice_last.json').write_text(json.dumps(summary, indent=1))
    analyst = None
    try:
        analyst = ctx.call(REST, op='practiced', name=re.sub(r'[^A-Za-z0-9_.-]', '_', str(stop))[:40]).get('analyst')
    except Exception:
        pass  # the episode ended inside the loop
    if here:
        try:
            rt.rest_restore(ctx, here)
        except Exception:
            pass
    print(json.dumps({'trials': rows, 'segments': {str(i + 1): {'ok': counts(i)[0], 'fail': counts(i)[1],
                      'pass_rate': round(k_mean(i), 3), 'params': segs[i]['params'], 'generations': seg(i)['generations'],
                      'commits': seg(i)['commits']} for i in range(len(segs))},
                      'layouts': len(layouts), 'generations': history, 'committed_params': committed,
                      'units_spent': round(spent(), 2), 'robot_units': robot_units(ctx), 'stopped_because': stop,
                      'attributed_cells': cells, 'trusted_checks': sorted(k for k, v in trust.items() if v['gating']),
                      'back_at': here, 'bad_starts': sorted(bad), 'search_spec_filled': filled, 'triggered_by_system': bool(loop.get('due')),
                      **({'analyst': analyst} if analyst else {})}))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('command', choices=('stage', 'trial', 'drill', 'practice'))
    p.add_argument('--units', type=float, help='practice: units this call may spend (default: a third of what is left above 2)')
    p.add_argument('--ledger', default='memory/practice_ledger.json')
    p.add_argument('--wall', type=float, help='practice: seconds this call may take (default 60% of the episode wall limit)')
    p.add_argument('--whole', action='store_true', help='practice: whole runs from kept starts instead of segments (the controlled comparison)')
    p.add_argument('--segments', default='[]', help='drill: [[last step id, target], ...] in strategy order')
    p.add_argument('--tag', default='', help='drill: name prefix of the states it keeps (default: from the clock)')
    p.add_argument('--name'); p.add_argument('--rest')
    p.add_argument('--steps', default='')
    p.add_argument('--target', type=int)
    p.add_argument('--repeat', type=int, default=1)
    p.add_argument('--variants', default='[{}]')
    p.add_argument('--reserve', type=float, default=1.0, help='units to keep for the closing whole runs')
    p.add_argument('--root', default='code/s1')
    a = p.parse_args()
    rt, steps = load_runtime(), [s for s in a.steps.split(',') if s]
    with Context() as raw:
        ctx = Replies(raw)
        if a.command == 'drill':
            return drill(ctx, rt, a)
        if a.command == 'practice':
            return practice(ctx, rt, a)
        if a.target is None:
            p.error('--target is required for stage and trial')
        if a.command == 'stage':
            summary = rt.run(ctx, a.root, only=steps, advisory=True) if steps else None
            verdict = ctx.call(REST, op='judge', target=a.target)
            stored = None
            if verdict.get('ok'):
                stored = rt.rest_store(ctx, a.name)
            print(json.dumps({'judgement': verdict, 'stored': bool(stored), 'name': a.name,
                              'first_failed': (summary or {}).get('first_failed_subgoal'), 'units_left': units_left(ctx)}))
            return
        rows = []
        for variant in json.loads(a.variants):
            row = {'overrides': variant, 'trials': 0, 'judged_ok': 0, 'progress': [], 'checks': {}}
            for _ in range(a.repeat):
                left = units_left(ctx)
                if left is not None and left < a.reserve + 0.5:
                    row['stopped'] = f'{left:.2f} units left; kept {a.reserve} for the closing whole runs'; break
                out = rt.practice(ctx, a.rest, steps, a.target, variants=[variant or None], repeats=1, root=a.root)[0]
                row['trials'] += out['trials']; row['judged_ok'] += out['judged_ok']; row['progress'] += out['progress']
                for g, c in out['checks'].items():
                    t = row['checks'].setdefault(g, {'held': 0, 'false_alarm': 0, 'miss': 0})
                    for k in t:
                        t[k] += c[k]
                if out.get('stopped'):
                    row['stopped'] = out['stopped']; break
            rows.append(row)
            if row.get('stopped'):
                break
        print(json.dumps({'trials': rows, 'units_left': units_left(ctx)}))


if __name__ == '__main__':
    main()
