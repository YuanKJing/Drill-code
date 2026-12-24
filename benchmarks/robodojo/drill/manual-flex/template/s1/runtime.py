"""S1 runtime of the manual-flex skill (jmy 12-23, arm YW on RoboDojo: ywang's manual-flex v2.1 rules; our RoboDojo
component-system runtime with the advisory-v2 execution contract by default, as YW on RoboTwin).

Loads the five S1 parts from this folder: G `ground.py` (LOCATORS), V `spec.json` + `verify.py` (CHECKS),
P `primitives.py` (PRIMITIVES), S `strategy.json`, T `params.json`. Executes the strategy against `ctx`, refreshing the
world after every primitive, evaluating each step's subgoal check, following `on_fail`, then the success checks.
Every event is printed as one `S1LOG {json}` line and the summary is returned, so each episode leaves a
component-level trace (first failing subgoal, retries, primitive results).
"""
import importlib.util
import json
import pickle
import re
import shutil
import sys
import time
from pathlib import Path

ROBOT = {'observe': 'robodojo_observe', 'step': 'robodojo_step', 'hold': 'robodojo_step'}  # RoboDojo (jmy 12-02); hold is unused


LADDER = 6  # jmy 11-29 (final design): in-place tries of a failed step with a `search` list; 0 = off
LADDER_RUN = 12  # jmy 11-30: at most this many in-place tries per run, each step's ladder once per run (unbounded
# ladders ran 79 tries per formal episode on blocks_ranking_rgb and timed out 17 of 50)
KS = (0.5, -0.5, 1.0, -1.0, 1.5, -1.5)  # steps of the declared std, the preferred side first
ALTERNATIVES = False  # jmy 12-08 (V2): in-place tries first use the values segment practice validated
BOUNDARY = False  # jmy 12-08 (RoboDojo V2): a whole run keeps a rest state at each stage end it reaches
DEGRADE = False  # jmy 12-15 (V7): a stage that fails for good, or whose gate is not met, is skipped and the run goes on
# with the next stage (an explicit on_fail still rules), so one failed stage no longer ends the run
STAGE_REPORT = False  # jmy 12-15 (V7): whole runs log the steps left at every stage end, and in exploration ask the
# operator when a stage's check fails (a stage it counts done is a check false alarm)
REVISIT = False  # jmy 12-16 (V8): with DEGRADE, the stages skipped on the way are run once more, in order, after the
# last stage (diag-1216: pack V7 r1 never went back to a skipped object and ended with ~555 steps unused)
MEM = Path('memory/run_mem.pkl')  # jmy 12-08 (RoboDojo V2): the program state of the scene, see World.mem
# YW (v2.1 advisory-v2): after a false or unknown check (a failed gate too), the step's bounded retries run, then the
# run continues with the next step; only a step with "on_fail": "abort" (or "goto:<id>") or "hard": true stops (or
# jumps). Exceptions that end the episode and the step limit still end the run. strategy.json may set
# "execution_contract": "stop-v1" for the earlier rule (a failed check stops unless on_fail says otherwise).
CONTRACT = 'advisory-v2'
WRITE_PARAMS = False  # YW (v2.1 RETRY.md): the runtime never writes params.json; a value found in place is used for the run


ENDED = ('ended', 'not active', 'no active', 'terminated', 'finished', 'step limit', 'budget', 'closed')


class EpisodeOver(Exception):
    """The robot interface refused further actions (episode ended or step budget exhausted)."""


def log(event, **fields):
    line = json.dumps({'s1': event, 't': round(time.time(), 3), **fields}, default=str)
    print('S1LOG ' + line, flush=True)
    return line


class Robot:
    """Thin wrapper over the supplied ctx; primitives act only through it."""

    def __init__(self, ctx, names):
        self.ctx, self.names, self.calls = ctx, names, 0

    def call(self, name, **args):
        self.calls += 1
        try:
            return self.ctx.call(name, **args)
        except Exception as error:
            # api.runtime.Context raises RuntimeError for every tool error; only some mean the episode cannot act
            text = str(error).lower()
            if any(k in text for k in ENDED):
                raise EpisodeOver(f'{name}: {error}') from error
            raise

    def observe(self):
        return self.call(self.names['observe'])

    def step(self, rows):
        return self.call(self.names['step'], actions=rows)

    def hold(self, steps):
        return self.call(self.names['hold'], steps=steps)


class World:
    """Latest observation and the located state of every spec object (G output)."""

    def __init__(self, robot, spec, ground, params, decode, mem=None):
        self.robot, self.spec, self.ground, self.params, self.decode = robot, spec, ground, params, decode
        self.obs, self.objects, self.history = None, {}, []
        # What later steps need from earlier ones (which arm holds what, anchor poses): keep it in `mem` (or as an
        # attribute of the world). It follows the scene: a run that starts mid-strategy (`only`) gets the state the
        # last run left, and a rest state keeps the state it was stored with (rest_store / rest_restore).
        self.mem = mem if mem is not None else {}
        ground.mem = self.mem  # locators get no world: ground.py's module-level `mem` is this same dict

    def refresh(self):
        try:
            self.obs = self.decode(self.robot.observe())
        except EpisodeOver:
            raise
        except Exception as error:  # an observation that cannot be read ends this run of the strategy
            raise EpisodeOver(f'observe: {error!r}'[:300]) from error
        found = {}
        for name, obj in self.spec['objects'].items():
            locator = self.ground.LOCATORS[obj['locator']]
            try:
                found[name] = locator(self.obs, obj, self.params)
            except Exception as error:  # a locator failure is a G event, not a crash
                found[name] = None
                log('ground_error', object=name, error=repr(error)[:300])
        self.objects = found
        self.history.append({k: (v or {}).get('center') if isinstance(v, dict) else None for k, v in found.items()})
        return self


def _load_module(root, name):
    spec = importlib.util.spec_from_file_location(f's1_{name}', root / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load(root):
    root = Path(root)
    if str(root) not in sys.path:  # parts import each other (e.g. `import obs`) from this folder
        sys.path.insert(0, str(root))
    parts = {name: json.loads((root / f'{name}.json').read_text()) for name in ('spec', 'strategy', 'params')}
    for name in ('ground', 'verify', 'primitives', 'obs'):
        parts[name] = _load_module(root, name)
    return parts


def values(params):
    return {name: p['value'] for name, p in params.items() if isinstance(p, dict)}


def resolve(args, world, theta):
    """`$name` -> parameter value; `@object` -> located object state; containers resolved recursively."""
    if isinstance(args, str) and args.startswith('$'):
        return theta[args[1:]]
    if isinstance(args, str) and args.startswith('@'):
        return world.objects.get(args[1:])
    if isinstance(args, dict):
        return {k: resolve(v, world, theta) for k, v in args.items()}
    if isinstance(args, list):
        return [resolve(v, world, theta) for v in args]
    return args


def check(parts, world, theta, name):
    sub = parts['spec']['subgoals'][name]
    fn = parts['verify'].CHECKS[sub['check']]
    try:
        ok, evidence = fn(world, resolve(sub.get('args', {}), world, theta), theta)
    except Exception as error:  # a check that cannot decide counts as not holding, and is logged as a V event
        ok, evidence = False, {'error': repr(error)[:300]}
    return bool(ok), evidence


def run(ctx, root=None, max_steps=None, only=None, overrides=None, advisory=False):
    """Run the strategy. Development: `only` = list of step ids to run (in strategy order, no jumps outside it);
    `overrides` = {param: value} for this run only (logged; put tested values into params.json afterwards);
    `advisory` = checks are only recorded: a failed check does not stop the run or trigger on_fail (practice)."""
    root = Path(root or Path(__file__).resolve().parent)
    parts = load(root)
    theta = {**values(parts['params']), **(overrides or {})}
    robot = Robot(ctx, {**ROBOT, **parts['spec'].get('robot', {})})
    steps = [s for s in parts['strategy']['steps'] if only is None or s['id'] in only]
    first = parts['strategy']['steps'][0]['id'] if parts['strategy']['steps'] else None
    carried = _mem_load(MEM) if only is not None and first not in only else None  # mid-strategy: the scene's state
    world = World(robot, parts['spec'], parts['ground'], theta, parts['obs'].decode, (carried or {}).get('mem'))
    for k, v in ((carried or {}).get('extras') or {}).items():
        setattr(world, k, v)
    index = {s['id']: i for i, s in enumerate(steps)}
    starts = [j + 1 for j, s in enumerate(steps) if 'rest_after' in s and j + 1 < len(steps)]  # stage starts

    skipped, revisit = [], None  # REVISIT: (first, last) step index of each skipped stage; the ones still to run again

    def skip(i, reason):  # DEGRADE: the next stage's first step, or None (end of the strategy)
        if not DEGRADE or advisory:
            return None
        last = next((j for j in range(i, len(steps)) if 'rest_after' in steps[j]), len(steps) - 1)
        if revisit is not None:  # a revisited stage failed again: on to the next one to revisit
            log('stage_skipped', step=steps[i]['id'], reason=reason, to=None, revisit=True)
            _stage_end(robot, steps[last], False)
            return len(steps)
        j = next((j for j in starts if j > i), None)
        if REVISIT and only is None:
            stage = (max([0] + [s for s in starts if s <= i]), last)
            if stage not in skipped:
                skipped.append(stage)
            j = len(steps) if j is None else j
        if j is not None:
            log('stage_skipped', step=steps[i]['id'], reason=reason, to=steps[j]['id'] if j < len(steps) else None)
            _stage_end(robot, steps[last], False)
        return j
    attempts, trace, first_failed, i, executed, ladders = {}, [], None, 0, 0, []
    keep = {} if BOUNDARY and only is None and not advisory else {'off': True}  # stage-end rest states
    ended = False
    limit = max_steps or parts['strategy'].get('max_executed_steps', 4 * len(steps))
    flexible = parts['strategy'].get('execution_contract', CONTRACT) == 'advisory-v2'
    explicit = lambda s: s.get('hard') is True or s.get('on_fail') == 'abort' or str(s.get('on_fail', '')).startswith('goto:')
    log('start', mode='dev' if only or overrides else 'full', overrides=overrides or {}, parts={k: parts[k].get('version') for k in ('spec', 'strategy', 'params')},
        objects=list(parts['spec']['objects']), steps=[s['id'] for s in steps])
    try:
        world.refresh()
        log('ground', objects={k: _brief(v) for k, v in world.objects.items()})
        if STAGE_REPORT and only is None:
            log('stage_start', steps_left=_steps_left(robot), stage_ends=[s['id'] for s in steps if 'rest_after' in s])
        while executed < limit:
            if i >= len(steps) or (revisit and i > revisit[0][1]):  # the end of the strategy, or of a revisited stage
                if revisit:
                    revisit.pop(0)
                elif revisit is None and skipped:
                    revisit = list(skipped)
                if not revisit:
                    break
                i = revisit[0][0]
                log('stage_revisit', step=steps[i]['id'], steps_left=_steps_left(robot))
                continue
            step = steps[i]; executed += 1
            prim = parts['primitives'].PRIMITIVES[step['primitive']]
            started = time.time()
            if step.get('gate') and not advisory:  # a necessary condition, checked before the motion: not met -> stop
                g_ok, g_ev = check(parts, world, theta, step['gate'])
                if not g_ok and flexible and not explicit(step):  # YW: a prerequisite is evidence too; the step runs
                    log('advisory_check', step=step['id'], kind='prerequisite', gate=step['gate'], evidence=g_ev)
                    first_failed = first_failed or step['gate']
                elif not g_ok:
                    log('gate_blocked', step=step['id'], gate=step['gate'], evidence=g_ev)
                    trace.append({'step': step['id'], 'subgoal': step['gate'], 'ok': False, 'gate': True, 'evidence': g_ev})
                    first_failed = first_failed or step['gate']
                    j = skip(i, 'gate')
                    if j is None:
                        break
                    i = j; continue
            try:
                result = prim(robot, world, resolve(step.get('args', {}), world, theta), theta) or {}
            except EpisodeOver:
                raise
            except Exception as error:  # a primitive crash is a P event
                result = {'error': repr(error)[:300]}
            world.refresh()
            ok, evidence = check(parts, world, theta, step['subgoal'])
            attempts[step['id']] = attempts.get(step['id'], 0) + 1
            uses = sorted(_objects_in(step.get('args', {}), parts) | _objects_in(parts['spec']['subgoals'][step['subgoal']].get('args', {}), parts))
            entry = {'step': step['id'], 'primitive': step['primitive'], 'subgoal': step['subgoal'], 'ok': ok, 'uses': uses,
                     'attempt': attempts[step['id']], 'evidence': evidence, 'result': result,
                     'objects': {k: _brief(v) for k, v in world.objects.items()},
                     'seconds': round(time.time() - started, 2)}
            trace.append(entry); log('step', **entry)
            if ok:
                if 'rest_after' in step:
                    _boundary(ctx, world, step, keep)
                    _stage_end(robot, step, True)
                i += 1; continue
            if first_failed is None:
                first_failed = step['subgoal']
            if STAGE_REPORT and 'rest_after' in step and only is None and not advisory and attempts[step['id']] == 1:
                _false_alarm(ctx, step, evidence)
            if (step.get('search') and LADDER and not advisory and step['id'] not in {x['step'] for x in ladders}
                    and len(ladders) < LADDER_RUN and _ladder(parts, world, robot, theta, step, root, ladders)):
                trace.append({'step': step['id'], 'subgoal': step['subgoal'], 'ok': True, 'ladder': True})
                if 'rest_after' in step:
                    _boundary(ctx, world, step, keep)
                    _stage_end(robot, step, True)
                i += 1; continue  # an in-place try passed: its value is kept, the run goes on
            if attempts[step['id']] <= step.get('retries', 0):
                continue
            if advisory:
                i += 1; continue
            if flexible and not explicit(step):  # YW: retries done (or none declared): record and go on
                log('advisory_check', step=step['id'], subgoal=step['subgoal'], kind='retry_exhausted_or_refused'
                    if step.get('search') else 'outcome', evidence=evidence)
                i += 1; continue
            action = step.get('on_fail', 'next_stage' if DEGRADE else 'abort')
            if action.startswith('goto:') and action[5:] in index:
                i = index[action[5:]]; continue
            j = skip(i, 'failed') if action == 'next_stage' else None
            if j is not None:
                i = j; continue
            break
    except EpisodeOver as over:
        log('episode_over', reason=str(over)[:300])
        ended = True
    success = {}
    for name in parts['spec'].get('success', []):
        try:
            success[name] = check(parts, world, theta, name)[0] if world.obs is not None else False
        except Exception:
            success[name] = False
    passed = {t['subgoal'] for t in trace if t['ok']}
    order = [s['subgoal'] for s in steps]
    # blocking = earliest subgoal (strategy order) that was attempted and never held; first_failed may be transient
    blocking = next((g for g in order if g not in passed and any(t['subgoal'] == g for t in trace)), None)
    summary = {'completed_steps': sum(t['ok'] for t in trace), 'executed': executed, 'first_failed_subgoal': first_failed,
               'blocking_subgoal': blocking, 'passed_subgoals': [g for g in order if g in passed],
               'success_checks': success, 'robot_calls': robot.calls, 'episode_over': ended,
               'attempted_subgoals': [g for g in order if any(t['subgoal'] == g for t in trace)],
               'gate_blocked': next((t['step'] for t in trace if t.get('gate')), None), 'ladders': ladders}
    log('end', **summary)
    _mem_save(MEM, world)
    try:  # the stage record the agent reads (which stage, which part failed first, what the ladder did)
        with open('memory/stage_log.jsonl', 'a') as f:
            f.write(json.dumps({'time': time.time(), 'only': only, **{k: summary[k] for k in (
                'first_failed_subgoal', 'blocking_subgoal', 'gate_blocked', 'ladders', 'completed_steps', 'episode_over')}}, default=str) + '\n')
    except OSError:
        pass
    return summary


def _ladder(parts, world, robot, theta, step, root, ladders):
    """In-place tries of a failed step (jmy 11-29, after the real-robot Drill runtime and ywang's retry_policy): run the
    step's `recover` primitive (back to the step's start, e.g. put the object back and open), then the step again with
    the next value of its `search` parameters (current value +- 0.5, 1, 1.5 std, inside `range`, `prefer` side first),
    up to LADDER tries, no model call. The first value whose check passes is kept (and written to params.json)."""
    params, prims = parts['params'], parts['primitives'].PRIMITIVES
    lost = [o for o in sorted(_objects_in(step.get('args', {}), parts)) if world.objects.get(o) is None]
    if lost:  # jmy 12-08 (RoboDojo): no blind tries on an object that is not located (fallen, out of view)
        log('ladder_stop', step=step['id'], reason=f'not located: {lost}'); return False
    _, before = check(parts, world, theta, step['subgoal'])  # what still holds after the failure
    left, cost = _steps_left(robot), None
    tries = [(n, None, v) for n in step['search'] if ALTERNATIVES
             for v in (params.get(n) or {}).get('alternatives', []) if v != theta.get(n)]
    for n_try, (name, k, value) in enumerate(tries + [(n, k, None) for n in step['search'] for k in KS]):
        if n_try >= LADDER or len(ladders) >= LADDER_RUN:
            break
        if left is not None and cost and left < 1.2 * cost:  # jmy 12-08: a try the episode cannot finish
            log('ladder_stop', step=step['id'], reason=f'{left} steps left, a try took {cost}'); return False
        spec = params.get(name) or {}
        if not isinstance(spec.get('value'), (int, float)) or not spec.get('std'):
            continue
        if value is None:
            sign = -1 if spec.get('prefer') == 'lower' else 1
            lo, hi = (spec.get('range') or [float('-inf'), float('inf')])
            value = round(min(max(spec['value'] + sign * k * float(spec['std']), lo), hi), 5)
        if step.get('recover'):
            try:
                prims[step['recover']](robot, world, resolve(step.get('recover_args', step.get('args', {})), world, theta), theta)
            except EpisodeOver:
                raise
            except Exception as error:
                log('recover_error', step=step['id'], error=repr(error)[:300]); return False
            world.refresh()
        if step.get('gate') and not check(parts, world, theta, step['gate'])[0]:  # jmy 12-04: not recoverable here
            log('ladder_stop', step=step['id'], reason=f"gate {step['gate']} fails after recover"); return False
        trial = {**theta, name: value}
        try:
            result = prims[step['primitive']](robot, world, resolve(step.get('args', {}), world, trial), trial) or {}
        except EpisodeOver:
            raise
        except Exception as error:
            result = {'error': repr(error)[:300]}
        world.refresh()
        ok, evidence = check(parts, world, trial, step['subgoal'])
        now = _steps_left(robot)
        if left is not None and now is not None:
            cost, left = max(cost or 0, left - now), now
        ladders.append({'step': step['id'], 'param': name, 'value': value, 'ok': ok})
        log('ladder', step=step['id'], param=name, value=value, ok=ok, evidence=evidence, result=result)
        if not ok and _broke(before, evidence):  # jmy 12-04: a try undid a part that held (a placed shoe knocked off)
            log('ladder_stop', step=step['id'], reason='a try broke a part that held'); return False
        if ok:
            theta[name] = value
            if not WRITE_PARAMS:
                return True
            try:
                table = json.loads((root / 'params.json').read_text())
                table[name].setdefault('searched', {'from': table[name]['value']}); table[name]['value'] = value
                (root / 'params.json').write_text(json.dumps(table, indent=1))
            except (OSError, KeyError, ValueError):
                pass  # a frozen program keeps the value for this run only
            return True
    return False


def _value(reply):
    """The value of an MCP reply (its JSON text block), or the reply itself."""
    if isinstance(reply, dict) and 'content' in reply:
        text = next((b.get('text') for b in reply['content'] if b.get('type') == 'text'), None)
        try:
            return json.loads(text) if text else {}
        except ValueError:
            return {}
    return reply if isinstance(reply, dict) else {}


def _find(value, key):
    if isinstance(value, dict):
        if key in value:
            return value[key]
        for v in value.values():
            found = _find(v, key)
            if found is not None:
                return found
    return None


def _steps_left(robot):
    """Steps left in this episode (branch), from the status tool; None when it cannot tell."""
    try:
        st = _value(robot.ctx.call('robodojo_status'))
        limit, used = _find(st, 'episode_step_limit'), _find(st, 'current_episode_interaction_steps')
        return None if limit is None or used is None else int(limit) - int(used)
    except Exception:
        return None


def _boundary(ctx, world, step, keep):
    """At a stage end of a whole run (exploration): keep the scene as `<episode start>.b<target>` when the operator
    counts the stage's target done (no settling, so no steps) and the scene is at rest; segment practice starts that
    stage's successor there instead of replaying the stages before it."""
    if keep.get('off'):
        return
    try:
        if 'start' not in keep:
            names = _value(ctx.call(REST_TOOL, op='list')).get('rests') or []
            keep['start'] = next((n for n in names if re.fullmatch(r'ep\d+s0', n)), None)
        if not keep['start']:
            keep['off'] = True; return
        target = int(step['rest_after'])
        verdict = _value(ctx.call(REST_TOOL, op='judge', target=target, settle=False))
    except Exception as error:  # no rest tool here (a formal episode): nothing is kept
        keep['off'] = True; log('boundary_off', error=repr(error)[:200]); return
    if not (verdict.get('ok') and verdict.get('progress') == target):
        log('boundary_skipped', target=target, progress=verdict.get('progress'), rest=verdict.get('rest')); return
    name = f"{keep['start']}.b{target}"
    try:
        _mem_save(MEM, world)  # the program state at this point goes with the scene
        rest_store(ctx, name); log('boundary_kept', name=name)
        if not MEM.is_file():  # a rehearsal's sandbox: only output/ is writable, exported with the run's record
            _mem_save(EXPORTED / f'{name}.pkl', world)
    except Exception as error:  # not at rest after all, or the name is taken
        log('boundary_skipped', target=target, error=repr(error)[:200])


def _stage_end(robot, step, ok):
    """STAGE_REPORT: a stage ended (ok) or was given up (skipped); the steps left say what it cost."""
    if STAGE_REPORT:
        log('stage_end', step=step['id'], target=step.get('rest_after'), ok=ok, steps_left=_steps_left(robot))


def _false_alarm(ctx, step, evidence):
    """STAGE_REPORT: a stage's check failed; the operator (exploration only, no steps) counts the stage's target
    done -> the check is too strict. Logged only: the run goes on as it would in a formal episode."""
    target = int(step['rest_after'])
    if target <= 0:
        return
    try:
        verdict = _value(ctx.call(REST_TOOL, op='judge', target=target, settle=False))
    except Exception:  # a formal episode: no operator
        return
    if isinstance(verdict.get('progress'), int) and verdict['progress'] >= target:
        log('check_false_alarm', step=step['id'], subgoal=step['subgoal'], target=target,
            progress=verdict['progress'], evidence=evidence)


def _broke(before, after):
    """A part of the check that held before the try (True) and fails after it (False)."""
    return isinstance(before, dict) and isinstance(after, dict) and any(
        v is True and after.get(k) is False for k, v in before.items())


_BASE = ('robot', 'spec', 'ground', 'params', 'decode', 'obs', 'objects', 'history', 'mem')


def _mem_load(path):
    try:
        return pickle.loads(Path(path).read_bytes())
    except Exception:  # none yet (a run from the episode start), or unreadable: start empty
        return None


def _mem_save(path, world):
    extras = {}
    for k, v in vars(world).items():  # attributes a program set on the world; ones that cannot be kept are dropped
        if k not in _BASE:
            try:
                pickle.dumps(v); extras[k] = v
            except Exception:
                log('mem_dropped', attribute=k)
    try:
        blob = pickle.dumps({'mem': world.mem, 'extras': extras})
    except Exception as error:
        log('mem_dropped', attribute='mem', error=repr(error)[:200]); blob = pickle.dumps({'mem': {}, 'extras': extras})
    try:
        Path(path).parent.mkdir(exist_ok=True); Path(path).write_bytes(blob)
    except OSError:
        pass  # a frozen program in the formal sandbox: nothing follows it


REST_TOOL = 'robodojo_rest'
EXPORTED = Path('output/rest_mem')  # rehearsal sandbox -> runtime/autonomous_controller/runs/<run>/exports/rest_mem


def rest_store(ctx, name):
    """Keep the scene as rest state `name`, with the program state the last run left (World.mem)."""
    value = ctx.call(REST_TOOL, op='store', name=name)
    try:
        (MEM.parent / 'rest_mem').mkdir(parents=True, exist_ok=True)
        if MEM.is_file():
            shutil.copyfile(MEM, MEM.parent / 'rest_mem' / f'{name}.pkl')
    except OSError:
        pass
    return value


def rest_restore(ctx, name):
    """Put the scene back to rest state `name`, and the program state it was stored with (none: a start state)."""
    value = ctx.call(REST_TOOL, op='restore', name=name)
    kept = MEM.parent / 'rest_mem' / f'{name}.pkl'
    if not kept.is_file():  # kept by a rehearsal's whole run
        kept = next(Path('runtime/autonomous_controller/runs').glob(f'*/exports/rest_mem/{name}.pkl'), kept)
    try:
        shutil.copyfile(kept, MEM) if kept.is_file() else MEM.unlink(missing_ok=True)
    except OSError:
        pass
    return value


def practice(ctx, rest, steps, target, variants=None, repeats=3, root=None):
    """Segment trials without the agent (jmy 2026-11-24; contract as ywang's d3): for each parameter variant
    ({param: value}; None = the current params.json), `repeats` times: restore the stored rest state `rest`, run
    `steps` to their end with checks advisory, then ask the operator to judge the end scene (ok = at least `target`
    of the task's sub-goals done and the scene at rest). Returns one row per variant: trials, judged ok, and per check
    how often it held, raised a false alarm (failed on a judged-ok trial) or missed (held on a judged failure).
    Stops early, with what it has, when the robot refuses (episode or budget over)."""
    out = []
    for variant in variants or [None]:
        row, stopped = {'overrides': variant or {}, 'trials': 0, 'judged_ok': 0, 'progress': [], 'checks': {}}, None
        for _ in range(repeats):
            try:
                rest_restore(ctx, rest)
            except Exception as error:  # budget or episode over
                stopped = repr(error)[:200]; break
            summary = run(ctx, root, only=steps, overrides=variant, advisory=True)
            try:
                verdict = ctx.call(REST_TOOL, op='judge', target=int(target))
            except Exception as error:
                stopped = repr(error)[:200]; break
            ok = bool(verdict.get('ok'))
            row['trials'] += 1; row['judged_ok'] += ok; row['progress'].append(verdict.get('progress'))
            passed = set(summary['passed_subgoals'])
            for g in summary.get('attempted_subgoals', []):
                c = row['checks'].setdefault(g, {'held': 0, 'false_alarm': 0, 'miss': 0})
                c['held'] += g in passed
                c['false_alarm'] += ok and g not in passed
                c['miss'] += (not ok) and g in passed
            if summary.get('episode_over'):
                stopped = 'episode over'; break
        if stopped:
            row['stopped'] = stopped
        out.append(row)
        log('practice', rest=rest, steps=steps, target=target, **row)
        if stopped:
            break
    return out


def diagnose(ctx, rest='start', root=None, runs=2):
    """After a change of scene (jmy 2026-11-24): run the whole program `runs` times from the rest state `rest` (stored
    now if it does not exist yet), checks advisory, and after each run ask the operator how many of the task's
    sub-goals are done. Per run: the steps whose checks held, the first failed check, and the judged progress."""
    try:
        rest_store(ctx, rest)
    except Exception as error:
        log('diagnose', note=f'store failed: {error!r}'[:200])
    out = []
    for k in range(runs):
        if k:
            rest_restore(ctx, rest)
        summary = run(ctx, root, advisory=True)
        verdict = ctx.call(REST_TOOL, op='judge', target=0)
        out.append({'passed': summary['passed_subgoals'], 'first_failed': summary['first_failed_subgoal'],
                    'progress': verdict.get('progress'), 'of': verdict.get('of'), 'at_rest': verdict.get('rest')})
    log('diagnose', runs=out)
    return out


def _brief(state):
    if not isinstance(state, dict):
        return None
    return {k: v for k, v in state.items() if k in ('center', 'extent', 'confidence', 'yaw')}


def run_primitive(ctx, name, args, root=None, check_subgoal=None, overrides=None):
    """Development: run one primitive with explicit args (`$param`/`@object` allowed) through the same world refresh,
    check and logging as the strategy. Use this instead of ad hoc scripts so manual tests leave real S1 traces."""
    root = Path(root or Path(__file__).resolve().parent)
    parts = load(root); theta = {**values(parts['params']), **(overrides or {})}
    robot = Robot(ctx, {**ROBOT, **parts['spec'].get('robot', {})})
    world = World(robot, parts['spec'], parts['ground'], theta, parts['obs'].decode)
    log('start', mode='primitive', primitive=name, args=args, overrides=overrides or {})
    try:
        world.refresh()
        result = parts['primitives'].PRIMITIVES[name](robot, world, resolve(args, world, theta), theta) or {}
        world.refresh()
        ok, evidence = check(parts, world, theta, check_subgoal) if check_subgoal else (None, {})
    except EpisodeOver as over:
        log('episode_over', reason=str(over)[:300]); return {'episode_over': True}
    entry = {'step': None, 'primitive': name, 'subgoal': check_subgoal, 'ok': ok, 'evidence': evidence,
             'result': result, 'objects': {k: _brief(v) for k, v in world.objects.items()}}
    log('step', **entry); log('end', mode='primitive', first_failed_subgoal=None if ok is not False else check_subgoal)
    return entry


def _objects_in(args, parts):
    """Spec objects a step or check refers to (`@name`, or a string value equal to an object name)."""
    names = set(parts['spec']['objects'])
    if isinstance(args, str):
        return {args[1:]} if args.startswith('@') and args[1:] in names else ({args} if args in names else set())
    if isinstance(args, dict):
        return set().union(*[_objects_in(v, parts) for v in args.values()]) if args else set()
    if isinstance(args, list):
        return set().union(*[_objects_in(v, parts) for v in args]) if args else set()
    return set()
