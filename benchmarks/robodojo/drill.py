"""Our method's server side on RAX's RoboDojo branch (jmy 2026-12-02), installed as services/robodojo/drill.py by
prepare_rd.py, ported from the RoboTwin study's rax_robotwin/backend.py (check_program, with_stages).

check_program (at `register`): the program's stages match the demonstrations' brief, every float parameter a step
reads has a search spec (std and range, or a demonstrated prior), every stage's main action declares `search` and
`recover`, searches at least one demonstrated value started within 3 std of its mean with the demonstrated spread, and
runtime.py is the system's. with_stages (replies of whole runs): the run's stage record from the runtime's `end`
lines, also appended to agent-workspace/memory/stage_log.jsonl. Settings: drill.json beside this file.

Arm V2 (jmy 12-08, RoboTwin V2's gates; each on only when its flag is set in drill.json, so arm OURS is unchanged):
  inner_loop_trigger: a whole run (evaluate, rehearse) that stopped inside the task while starts are kept makes the
      inner loop due (whole_run); in a later exploration episode the agent's motion and evaluate wait for
      `practice_cli.py practice` (loop_gate; rest ops practice_start / practiced in rest_tool.py).
  submit_gate: while 4 or more exploration episodes remain, submit takes a bundle only after its last `submit_runs`
      rehearsals all succeeded.
  escalate: a whole run whose in-place tries at one step all failed escalates that step (reply `escalation`); the
      next rehearsal waits for a restore (a trial from a kept state).
  check_fix: a whole run that failed while every check passed (`check_miss`); register waits for a changed verify.py.
Optional diagnostic flags in drill.json:
  check_false_alarm: a whole run in which the operator counted a stage done although its check failed (the runtime's
      `check_false_alarm`, STAGE_REPORT) is reported (`check_false_alarm`); register waits for a changed verify.py.
  stage_time: replies of whole runs carry the steps each stage used (runtime `stage_end`) beside the longest
      demonstration's frames for that stage, and name the stages that took more than 1.5x.
  progress_reply: replies of exploration whole runs carry the operator's count without the inner loop.
"""
import hashlib
import json
import time
from pathlib import Path

SETTINGS = json.loads((Path(__file__).with_name('drill.json')).read_text())
ESCALATE_TRIES = 2  # in-place tries at one step, all failed, in one whole run: the step's motion is wrong
SUBMIT_OPEN = 4     # with fewer exploration episodes left, any rehearsed bundle may be submitted


def _mech(root, **event):
    with (Path(root) / 'mechanism.jsonl').open('a') as f:
        f.write(json.dumps({'time': time.time(), **event}) + '\n')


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


def check_program(source, root):
    source = Path(source)
    steps = json.loads((source / 'strategy.json').read_text())['steps']
    params = json.loads((source / 'params.json').read_text())
    brief = Path(root) / 'agent-workspace/runtime/experts/brief.json'
    briefs = json.loads(brief.read_text()) if brief.is_file() else {}
    priors = briefs.get('priors', {})
    problems = []
    targets = [s['rest_after'] for s in steps if 'rest_after' in s]
    want = (briefs.get('structure') or {}).get('targets_at_boundaries')
    if not targets:
        problems.append('no stages: put "rest_after": <sub-goals done> on the last step of each stage')
    elif want and targets != want:
        problems.append(f"stage targets {targets} differ from the brief's {want} (runtime/experts/brief.json)")
    used = {n for s in steps for n in _refs(s.get('args', {}), set())}
    bare = sorted(n for n in used if isinstance(params.get(n), dict) and type(params[n].get('value')) is float
                  and not (params[n].get('std') and isinstance(params[n].get('range'), list))
                  and params[n].get('prior') not in priors)
    if bare:
        problems.append(f'float parameters without a search spec (std and range in params.json): {bare}')
    lacking = [s.get('id') for s in steps if 'rest_after' in s and not (s.get('search') and s.get('recover'))]
    if lacking:
        problems.append(f'stage-ending steps without `search` and `recover`: {lacking} (declare the parameters that '
                        "decide whether the stage lands, and how to get back to the step's start)")
    nostd = sorted({n for s in steps for n in s.get('search', []) if not (params.get(n) or {}).get('std')})
    if nostd:
        problems.append(f'`search` parameters without std in params.json (the in-place tries step by std): {nostd}')
    if SETTINGS.get('prior_search'):
        unlinked = [s.get('id') for s in steps if 'rest_after' in s
                    and not any((params.get(n) or {}).get('prior') in priors for n in s.get('search', []))]
        if unlinked:
            problems.append(f'stage-ending steps whose `search` has no demonstrated value (`prior` in brief.json): {unlinked}')
        for n in sorted({n for s in steps for n in s.get('search', []) if (params.get(n) or {}).get('prior') in priors}):
            demo, spec = priors[params[n]['prior']], params[n]
            if not isinstance(spec.get('value'), (int, float)) or abs(spec['value'] - demo['mean']) > 3 * demo['std']:
                problems.append(f"{n} = {spec.get('value')} is not within 3 std of its demonstrated value "
                                f"{params[n]['prior']} ({demo['mean']} +- {demo['std']})")
            if not spec.get('std') or not 0.5 * demo['std'] <= spec['std'] <= 2 * demo['std']:
                problems.append(f"{n}: std {spec.get('std')} is not the demonstrated spread ({demo['std']}, x0.5..x2)")
    if SETTINGS.get('check_fix'):
        check_fix_gate(source, root)
    rt = source / 'runtime.py'
    if not rt.is_file() or hashlib.sha256(rt.read_bytes()).hexdigest() != SETTINGS['runtime_sha']:
        problems.append("runtime.py is not the system's runtime (.agents/skills/component-system/s1/runtime.py)")
    if problems:
        _mech(root, event='register_refused', problems=problems)
        raise RuntimeError('Program format (protocol): ' + '; '.join(problems))
    _mech(root, event='register_checked', source=str(source))


def with_stages(root, value):
    try:
        name = Path((value.get('artifacts') or {})['directory']).name
        lines = (Path(root) / 'published/runs' / name / 'stdout.log').read_text(errors='ignore').splitlines()
        keys = ('first_failed_subgoal', 'blocking_subgoal', 'gate_blocked', 'ladders', 'completed_steps', 'episode_over')
        events = [json.loads(l[6:]) for l in lines if l.startswith('S1LOG ')]
        ends = [e for e in events if e.get('s1') == 'end']
        runs = [{k: e.get(k) for k in keys} for e in ends]
        missed = value.get('task_complete') is False and bool(runs) and not any(
            r['first_failed_subgoal'] or r['episode_over'] for r in runs)
        record = {'time': time.time(), 'run': name, 'task_complete': value.get('task_complete'), 'runs': runs,
                  'checks_missed_failure': missed}
        memory = Path(root) / 'agent-workspace/memory'
        memory.mkdir(exist_ok=True)
        with open(memory / 'stage_log.jsonl', 'a') as f:
            f.write(json.dumps(record, default=str) + '\n')
        extra = _v1_records(root, name, runs, missed, value, ends) | _v7_records(root, name, events)
    except (KeyError, OSError, ValueError, TypeError):
        return value
    return value | {'stages': runs[-3:]} | ({'checks_missed_failure': True} if missed else {}) | extra


def _v1_records(root, name, runs, missed, value, ends):
    """What the reply of a failed whole run adds, and the gates it opens (RoboTwin V1/V2)."""
    extra = {}
    if SETTINGS.get('escalate') and value.get('task_complete') is False:
        tries = {}
        for r in runs:
            for l in r.get('ladders') or []:
                tries.setdefault(l.get('step'), []).append(bool(l.get('ok')))
        stuck = [s for s, oks in tries.items() if len(oks) >= ESCALATE_TRIES and not any(oks)]
        if stuck:
            esc = {'step': stuck[0], 'time': time.time(), 'run': name, 'tries': len(tries[stuck[0]])}
            (Path(root) / 'escalation.json').write_text(json.dumps(esc))
            _mech(root, event='escalated', **esc)
            extra['escalation'] = {'step': stuck[0], 'next': 'its in-place tries all failed: change its motion (write a '
                                   'second one and compare both with practice_cli trial from a kept start), not its '
                                   'parameters; the next rehearsal waits for that trial'}
    if SETTINGS.get('check_fix') and missed and _tried_last(root, name, ends[-1]):
        found = sorted((Path(root) / 'published/runs' / name).rglob('verify.py'))
        sha = hashlib.sha256(found[0].read_bytes()).hexdigest() if found else None
        (Path(root) / 'check-miss.json').write_text(json.dumps({'time': time.time(), 'run': name, 'verify_sha': sha}))
        _mech(root, event='check_miss', run=name, verify_found=bool(found))
        extra['check_miss'] = ('every check passed but the task failed: fix the lenient check in verify.py first; '
                               'register waits for a changed verify.py')
    return extra


def _demo_stage_frames(root):
    """Per stage, the longest demonstration's frames (brief.json: a stage ends at the release of its placement)."""
    brief = json.loads((Path(root) / 'agent-workspace/runtime/experts/brief.json').read_text())
    marks = brief['structure']['placements_at_boundaries']
    longest = []
    for demo in brief['demos'].values():
        releases = [e['frame'] for e in demo['events'] if e['kind'] == 'release']
        ends = [releases[m - 1] for m in marks if m - 1 < len(releases)]
        spans = [b - a for a, b in zip([0] + ends, ends)]
        longest = [max(x) for x in zip(longest, spans)] if longest else spans
    return longest


def _v7_records(root, name, events):
    """V7: check false alarms (and the register gate they open) and the steps per stage of the last run."""
    extra = {}
    alarms = [e for e in events if e.get('s1') == 'check_false_alarm']
    if SETTINGS.get('check_false_alarm') and alarms:
        found = sorted((Path(root) / 'published/runs' / name).rglob('verify.py'))
        sha = hashlib.sha256(found[0].read_bytes()).hexdigest() if found else None
        steps = sorted({a['step'] for a in alarms})
        (Path(root) / 'check-false-alarm.json').write_text(json.dumps({'time': time.time(), 'run': name,
                                                                       'verify_sha': sha, 'steps': steps}))
        _mech(root, event='check_false_alarm', run=name, steps=steps)
        extra['check_false_alarm'] = {
            'steps': [{k: a.get(k) for k in ('step', 'subgoal', 'target', 'progress', 'evidence')} for a in alarms],
            'next': 'the operator counted these stages done but their checks failed: a check is too strict (it '
                    'rejects a state that is done). Fix it in verify.py first (compare its evidence with the run\'s '
                    'images); register waits for a changed verify.py'}
    if SETTINGS.get('stage_time'):
        starts = [e for e in events if e.get('s1') == 'stage_start']
        ends = [e for e in events if e.get('s1') == 'stage_end']
        if starts and ends:
            try:
                demo = _demo_stage_frames(root)
            except (OSError, KeyError, ValueError, TypeError):
                demo = []
            order = starts[-1].get('stage_ends') or []
            rows, left = [], starts[-1].get('steps_left')
            for e in (e for e in ends if e['t'] >= starts[-1]['t']):
                used = left - e['steps_left'] if isinstance(left, int) and isinstance(e.get('steps_left'), int) else None
                i = order.index(e['step']) if e.get('step') in order else None
                d = demo[i] if i is not None and i < len(demo) else None
                rows.append({'stage': None if i is None else i + 1, 'target': e.get('target'), 'ok': e.get('ok'),
                             'steps': used, 'demo_max': d})
                left = e.get('steps_left', left)
            slow = [r['stage'] for r in rows if r['steps'] and r['demo_max'] and r['steps'] > 1.5 * r['demo_max']]
            extra['stage_steps'] = {'stages': rows, 'steps_left_at_end': left, 'slower_than_demos': slow}
    return extra


def _tried_last(root, name, end):
    """The run reached its strategy's last step: one cut by its step limit (max_executed_steps) with every check it
    ran passing is not a check miss."""
    found = sorted((Path(root) / 'published/runs' / name).rglob('strategy.json'))
    try:
        last = json.loads(found[0].read_text())['steps'][-1]['subgoal']
    except (IndexError, KeyError, OSError, ValueError, TypeError):
        return True
    return last in (end.get('attempted_subgoals') or [])


def check_fix_gate(source, root):
    """After a whole run that failed while every check passed, register waits for a changed verify.py (V7: also after
    a check false alarm)."""
    _false_alarm_gate(source, root)
    path = Path(root) / 'check-miss.json'
    if not path.is_file():
        return
    miss = json.loads(path.read_text())
    if miss.get('cleared'):
        return
    verify = Path(source) / 'verify.py'
    now = hashlib.sha256(verify.read_bytes()).hexdigest() if verify.is_file() else None
    if now is not None and now == miss.get('verify_sha'):
        _mech(root, event='register_refused', problems=['check miss not addressed'])
        raise RuntimeError(f"A whole run ({miss['run']}) failed while every check passed: a check is too lenient. Fix "
                           'the check in verify.py that should have caught it (compare the run\'s final images with what '
                           'the check reads), then register.')
    miss['cleared'] = time.time()
    path.write_text(json.dumps(miss))
    _mech(root, event='check_miss_cleared')


def _false_alarm_gate(source, root):
    path = Path(root) / 'check-false-alarm.json'
    if not (SETTINGS.get('check_false_alarm') and path.is_file()):
        return
    alarm = json.loads(path.read_text())
    if alarm.get('cleared'):
        return
    verify = Path(source) / 'verify.py'
    now = hashlib.sha256(verify.read_bytes()).hexdigest() if verify.is_file() else None
    if now is not None and now == alarm.get('verify_sha'):
        _mech(root, event='register_refused', problems=['check false alarm not addressed'])
        raise RuntimeError(f"In a whole run ({alarm['run']}) the operator counted stage(s) done whose checks failed "
                           f"(steps {alarm['steps']}): a check is too strict. Fix it in verify.py, then register.")
    alarm['cleared'] = time.time()
    path.write_text(json.dumps(alarm))
    _mech(root, event='check_false_alarm_cleared')


def escalation_gate(root):
    """The next rehearsal after an escalation waits until a segment was tried from a kept state (any restore since)."""
    path = Path(root) / 'escalation.json'
    if not SETTINGS.get('escalate') or not path.is_file():
        return
    esc = json.loads(path.read_text())
    if esc.get('cleared'):
        return
    mech = Path(root) / 'mechanism.jsonl'
    rows = [json.loads(l) for l in mech.read_text().splitlines() if l.strip()] if mech.is_file() else []
    if any(r.get('event') == 'restore' and r.get('time', 0) > esc['time'] for r in rows):
        esc['cleared'] = time.time()
        path.write_text(json.dumps(esc))
        _mech(root, event='escalation_cleared', step=esc['step'])
        return
    _mech(root, event='gate_refused', tool='rehearse', step=esc['step'])
    raise RuntimeError(f"Step {esc['step']} is escalated: in the last whole run its in-place tries all failed, so its "
                       'motion, not a parameter, is wrong. Before the next rehearsal, write a second motion for it and '
                       'compare both from a kept start before that step (practice_cli.py trial --rest <tag> --steps '
                       "<the segment's steps> --target <k> --repeat 3 --variants '[{...current}, {...new}]'); keep the "
                       'better one; then rehearse.')


def submit_gate(s, bundle):
    """While SUBMIT_OPEN or more exploration episodes remain, submit takes only a bundle whose last `submit_runs`
    whole runs (rehearsals, each on a new layout) all succeeded. `s` is the session's supervisor."""
    if not SETTINGS.get('submit_gate'):
        return
    root, need = s.config.root, int(SETTINGS.get('submit_runs', 3))
    left = len(s.config.exploration_seeds) - s.state['exploration_started']
    runs = [r.get('task_complete') is True for r in s.state.get('results', [])
            if r.get('mode') == 'rehearsal' and r.get('bundle') == bundle]
    if left >= SUBMIT_OPEN and not (len(runs) >= need and all(runs[-need:])):
        _mech(root, event='submit_refused', bundle=bundle, runs=len(runs), last=runs[-need:], episodes_left=left)
        raise RuntimeError(f'Not validated: bundle {bundle} has {len(runs)} rehearsal(s), last results {runs[-need:]}. '
                           f'While {SUBMIT_OPEN} or more exploration episodes remain ({left} now), submit only a bundle '
                           f'whose last {need} rehearsals all succeeded; rehearse it again, or fix it and validate the '
                           'new bundle.')
    _mech(root, event='submit_checked', bundle=bundle, runs=len(runs), passed=sum(runs), episodes_left=left)


def loop(root, update=None):
    """The system-triggered inner loop's state (inner-loop.json): due, active, after / of, interactive, episode."""
    path = Path(root) / 'inner-loop.json'
    state = json.loads(path.read_text()) if path.is_file() else {'due': False, 'active': False}
    if update:
        state.update(update)
        path.write_text(json.dumps(state))
    return state


def loop_gate(root, name):
    """While the inner loop is due, the agent's motion and evaluate in a later exploration episode (the episode the
    whole run happened in stays open) wait for practice_start; a rehearsal's motion never waits."""
    if not SETTINGS.get('inner_loop_trigger'):
        return
    state = loop(root)
    if state.get('due') and not state.get('active') and state.get('interactive') \
            and state.get('episode', 0) > state.get('due_episode', 0):
        _mech(root, event='gate_refused', tool=name)
        raise RuntimeError(f"The inner loop is due: the last whole run stopped after {state.get('after')} of "
                           f"{state.get('of')} sub-goals. Run `python3 .agents/skills/practice-and-adapt/"
                           'practice_cli.py practice` first (it runs without you, on the system\'s allowance); '
                           'then continue.')


def whole_run(s, value, evaluation):
    """A whole run's reply (the agent's evaluate, a rehearsal) with the operator's count of sub-goals; one that
    stopped inside the task while episode starts are kept makes the inner loop due in the next exploration episode."""
    done, of = (evaluation or {}).get('progress'), (evaluation or {}).get('of')
    if done is None or of is None:
        return value
    if not SETTINGS.get('inner_loop_trigger'):  # V7: the count alone
        return {**value, 'progress': done, 'of': of} if SETTINGS.get('progress_reply') else value
    root = s.config.root
    left = len(s.config.exploration_seeds) - s.state['exploration_started']
    store = Path(root) / 'native/results/rest_store'
    kept = len(list(store.glob('*s0.json'))) if store.is_dir() else 0
    due = bool(done < of and kept and left > 0)
    loop(root, {'due': due, 'active': False, 'after': done, 'of': of, 'due_episode': s.state['exploration_started']})
    _mech(root, event='whole_run', progress=done, of=of, due=due, starts_kept=kept, episodes_left=left)
    value = {**value, 'progress': done, 'of': of}
    if due:
        value['inner_loop'] = (f'due: the system runs the inner loop on the segment after sub-goal {done} at the start '
                               'of your next exploration episode (motion and evaluate wait for `practice_cli.py '
                               'practice`)')
    return value
