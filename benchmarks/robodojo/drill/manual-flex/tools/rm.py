"""Practice client of the manual-flex skill (arm YW on RoboDojo, jmy 12-23; after ywang's manual-flex32 v2.1 `rm.py`).

Runs inside your current exploration episode (start_episode first) and drives an S1 program (a copy of this skill's
template/s1) through the same robot tools as your scripts, with the skill's runtime (advisory-v2: a failed check
runs its declared retries, then the next phase). Every request asks the one shared budget first; a refused request
runs nothing. A whole run costs 1 unit; a segment of k of the program's N phases k/N, charged at the request even if
it fails early. Physical retries inside a request use its robot steps. Operator restores, observations and
judgements are recorded, not budgeted. States: each exploration episode's start is kept (ep<layout>s0); `stage`
and `trial` store the rest boundaries they reach. Paths are workspace-relative.

  info  [--program code/s1]                   budget, kept starts, stored states, commands
  run   --program code/s1 [--state S] [--params '{...}']
        restore kept episode start S (default: this episode's), run the whole program, operator whole-task label
  stage --program code/s1 --state S --upto PHASE [--params '{...}']
        from S run the phases up to PHASE (a phase with "rest_after") and store that boundary
  trial --program code/s1 --state ID --through segment|end|PHASE [--params '{...}'] [--variants '[{...}]']
        [--repeat n] [--no-store] [--log]
        restore ID and run its next segment (through the next "rest_after" phase), the suffix, or through PHASE, once
        per variant and repeat; program checks only (evidence, not an operator's task label)
  ledger --program code/s1                    stored states and prior outcomes of this program
  tune  --program code/s1 [--units U] [--wall S] [--whole]
        optional existing tool (practice_cli `practice`): parameter search over segments from kept starts, judged by
        the operator; needs "rest_after": k (the operator's sub-goal count at that boundary); every segment run is
        charged as above. Inspect its cost before calling it.
"""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import time
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import practice_cli as PC  # noqa: E402  (Replies; `practice` is tune)
from api.runtime import Context  # noqa: E402

RUNTIME = HERE.parent / 'template/s1/runtime.py'
REST = 'robodojo_rest'
BOOK = Path('memory/practice')


class Refused(Exception):
    pass


def load_runtime():
    spec = importlib.util.spec_from_file_location('manual_flex_rt', RUNTIME)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def value(reply):
    if isinstance(reply, dict) and 'content' in reply:
        text = next((b.get('text') for b in reply['content'] if b.get('type') == 'text'), None)
        return json.loads(text) if text else {}
    return reply or {}


def budget(raw):
    return value(raw.call('status')).get('shared_episode_budget')


def book(name, default):
    path = BOOK / name
    return json.loads(path.read_text()) if path.is_file() else default


def save_states(states):
    BOOK.mkdir(parents=True, exist_ok=True)
    (BOOK / 'states.json').write_text(json.dumps(states, indent=1))


def record(row):
    BOOK.mkdir(parents=True, exist_ok=True)
    with (BOOK / 'outcomes.jsonl').open('a') as f:
        f.write(json.dumps(row, default=str) + '\n')


class Program:
    def __init__(self, path):
        self.path = Path(path)
        if not (self.path / 'strategy.json').is_file():
            raise SystemExit(f'{path}: no strategy.json (copy .agents/skills/manual-flex/template/s1 to code/s1)')
        self.rel = os.path.relpath(self.path.resolve(), Path.cwd().resolve())
        if self.rel.startswith('..'):
            raise SystemExit('the program must be inside the workspace')
        self.phases = json.loads((self.path / 'strategy.json').read_text())['steps']
        self.ids = [s['id'] for s in self.phases]
        self.n = len(self.ids)

    def index(self, phase):
        if phase not in self.ids:
            raise SystemExit(f'unknown phase {phase!r}; phases: {self.ids}')
        return self.ids.index(phase)

    def boundary(self, q):
        """Last phase of the segment that starts at q: the next phase with "rest_after", else the last phase."""
        return next((i for i in range(q, self.n) if self.phases[i].get('rest_after')), self.n - 1)


class Session:
    def __init__(self, raw, program):
        self.raw, self.ctx, self.program = raw, PC.Replies(raw), program

    def charge(self, k, cmd):
        try:
            return self.ctx.call(REST, op='charge', steps=k, of=self.program.n, cmd=cmd, program=self.program.rel)
        except RuntimeError as error:
            raise Refused(str(error).replace('MCP tool failed: ', '')[:400]) from None

    def listing(self):
        return self.ctx.call(REST, op='list')

    def position(self, state, listing):
        """Phases already done in a state: 0 for a kept episode start, else from this program's stored states."""
        known = set(listing.get('rests', [])) | set(listing.get('kept_across_episodes', []))
        if state not in known:
            raise SystemExit(f'unknown state {state!r}; kept: {sorted(known)}')
        if re.fullmatch(r'ep\d+s0', state):
            return 0
        entry = book('states.json', {}).get(state)
        if not entry or entry['program'] != self.program.rel or entry['after'] not in self.program.ids:
            raise SystemExit(f'state {state!r} was not stored by `stage`/`trial` of {self.program.rel} at a phase it has')
        return self.program.index(entry['after']) + 1

    def execute(self, rt, state, q, stop, overrides, cmd, log=False):
        """Charge, restore, run phases q..stop; returns (summary, S1LOG lines)."""
        self.charge(stop + 1 - q, cmd)
        rt.rest_restore(self.ctx, state)  # RoboDojo: the program state stored with it comes back too (World.mem)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            summary = rt.run(self.ctx, self.program.path, only=self.program.ids[q:stop + 1], overrides=overrides or None)
        lines = [x for x in out.getvalue().splitlines() if x.startswith('S1LOG ')]
        if not log:
            BOOK.mkdir(parents=True, exist_ok=True)
            with (BOOK / 'trace.log').open('a') as f:
                f.write('\n'.join(lines) + '\n')
        return summary, lines

    def store(self, rt, after, origin):
        tag = re.sub(r'[^A-Za-z0-9_.-]', '_', after)[:24]
        name = f's{int(time.time() * 10) % 10_000_000}.{tag}'[:40]
        try:
            rt.rest_store(self.ctx, name)
        except RuntimeError as error:
            return None, str(error).replace('MCP tool failed: ', '')[:200]
        states = book('states.json', {})
        states[name] = {'program': self.program.rel, 'after': after, 'from': origin, 'time': time.time()}
        save_states(states)
        return name, None


def brief(summary):
    keys = ('completed_steps', 'first_failed_subgoal', 'blocking_subgoal', 'passed_subgoals', 'gate_blocked',
            'episode_over', 'robot_calls')
    return {**{k: summary.get(k) for k in keys}, 'retries': len(summary.get('ladders') or [])}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('command', choices=('info', 'run', 'stage', 'trial', 'ledger', 'tune'))
    p.add_argument('--program', default='code/s1')
    p.add_argument('--state')
    p.add_argument('--upto')
    p.add_argument('--through', default='segment')
    p.add_argument('--params', default='{}', help='{"P.name": value} for this request only')
    p.add_argument('--variants', help='trial: a JSON list of parameter overrides, one trial each (default [--params])')
    p.add_argument('--repeat', type=int, default=1)
    p.add_argument('--no-store', action='store_true')
    p.add_argument('--log', action='store_true', help='return the S1LOG lines (else appended to memory/practice/trace.log)')
    p.add_argument('--units', type=float); p.add_argument('--wall', type=float); p.add_argument('--whole', action='store_true')
    p.add_argument('--tag', default=''); p.add_argument('--ledger', default='memory/practice_ledger.json')
    a = p.parse_args()

    if a.command == 'ledger':
        program = Program(a.program)
        states = {k: v for k, v in book('states.json', {}).items() if v['program'] == program.rel}
        path = BOOK / 'outcomes.jsonl'
        rows = [json.loads(x) for x in path.read_text().splitlines() if x] if path.is_file() else []
        rows = [r for r in rows if r.get('program') == program.rel]
        print(json.dumps({'states': states, 'outcomes': rows[-40:]}, indent=1))
        return
    with Context() as raw:
        if a.command == 'info':
            out = {'shared_episode_budget': budget(raw),
                   'costs': 'whole run 1; segment of k of N phases k/N (charged at the request); refused: nothing ran',
                   'commands': ['run', 'stage', 'trial', 'ledger', 'tune'], 'help': 'python .agents/skills/manual-flex/tools/rm.py --help'}
            try:
                listing = PC.Replies(raw).call(REST, op='list')
                out.update(kept_starts=sorted(n for n in set(listing.get('kept_across_episodes', [])) | set(listing.get('rests', []))
                                              if re.fullmatch(r'ep\d+s0', n)), this_episode_start=listing.get('episode_start'))
            except RuntimeError as error:
                out['states'] = f'unavailable: {str(error)[:160]} (start an exploration episode)'
            if (Path(a.program) / 'strategy.json').is_file():
                program = Program(a.program)
                out.update(program=program.rel, phases=program.ids,
                           rest_boundaries=[s['id'] for s in program.phases if s.get('rest_after')],
                           stored_states=sorted(k for k, v in book('states.json', {}).items() if v['program'] == program.rel))
            print(json.dumps(out, indent=1))
            return
        program, rt = Program(a.program), load_runtime()
        s = Session(raw, program)
        overrides = json.loads(a.params)
        reply = {'command': a.command, 'program': program.rel}
        try:
            if a.command == 'tune':
                n = program.n
                run = rt.run

                def charged(ctx, root, only=None, overrides=None, advisory=False, **kw):
                    try:
                        s.charge(len(only) if only else n, 'tune')
                    except Refused as error:
                        raise PC._Out(f'shared budget: {error}') from None
                    return run(ctx, root, only=only, overrides=overrides, advisory=advisory, **kw)
                rt.run = charged
                PC.units_left = lambda _ctx: float(Fraction(budget(raw)['remaining_exact']))
                # RoboDojo's practice counts what a call spends in robot units; here: the shared units charged so far
                PC.robot_units = lambda _ctx: float(Fraction(str(budget(raw)['shared_total_units'])) - Fraction(budget(raw)['remaining_exact']))
                a.root = program.rel
                return PC.practice(s.ctx, rt, a)
            listing = s.listing()
            if a.command == 'run':
                state = a.state or listing.get('episode_start')
                if not state or not re.fullmatch(r'ep\d+s0', state):
                    raise SystemExit('run starts from a kept episode start ep<layout>s0 (see info)')
                s.position(state, listing)
                summary, lines = s.execute(rt, state, 0, program.n - 1, overrides, 'run', a.log)
                verdict = s.ctx.call(REST, op='judge', target=0)
                label = bool(verdict.get('of')) and verdict.get('progress') == verdict.get('of')
                reply.update(state=state, success=label, program_checks=brief(summary), **({'log': lines} if a.log else {}))
                record({**reply, 'overrides': overrides, 'time': time.time()})
            elif a.command == 'stage':
                if not (a.state and a.upto):
                    raise SystemExit('stage needs --state and --upto')
                q, stop = s.position(a.state, listing), program.index(a.upto)
                if stop < q or not program.phases[stop].get('rest_after'):
                    raise SystemExit(f'--upto must be a phase with "rest_after" at or after phase {q + 1}')
                summary, lines = s.execute(rt, a.state, q, stop, overrides, 'stage', a.log)
                reached = not summary.get('episode_over') and program.phases[stop]['subgoal'] in (summary.get('attempted_subgoals') or [])
                name, why = s.store(rt, a.upto, a.state) if reached else (None, 'the run did not reach this boundary')
                reply.update(state=a.state, upto=a.upto, stored=name, not_stored=why, program_checks=brief(summary),
                             **({'log': lines} if a.log else {}))
                record({**reply, 'overrides': overrides, 'time': time.time()})
            else:  # trial
                if not a.state:
                    raise SystemExit('trial needs --state')
                q = s.position(a.state, listing)
                if q >= program.n:
                    raise SystemExit('this state is after the last phase')
                stop = program.boundary(q) if a.through == 'segment' else program.n - 1 if a.through == 'end' \
                    else program.index(a.through)
                if stop < q:
                    raise SystemExit(f'--through {a.through} is before this state (phase {q + 1})')
                rows = reply['trials'] = []
                reply['state'] = a.state
                for variant in (json.loads(a.variants) if a.variants else [overrides]):
                    for _ in range(a.repeat):
                        summary, lines = s.execute(rt, a.state, q, stop, variant, 'trial', a.log)
                        row = {'overrides': variant, 'phases': [program.ids[q], program.ids[stop]],
                               'program_checks': brief(summary), **({'log': lines} if a.log else {})}
                        if a.through == 'segment' and program.phases[stop].get('rest_after') and stop < program.n - 1 \
                                and not a.no_store and not summary.get('episode_over') \
                                and program.phases[stop]['subgoal'] in (summary.get('attempted_subgoals') or []):
                            row['stored'], row['not_stored'] = s.store(rt, program.ids[stop], a.state)
                        rows.append(row)
                        record({'command': 'trial', 'program': program.rel, 'state': a.state, **row, 'time': time.time()})
        except Refused as error:
            reply.update(refused=str(error))
        finally:
            try:
                s.ctx.call(REST, op='practice_end')
            except RuntimeError:
                pass
        reply['shared_episode_budget'] = budget(raw)
        print(json.dumps(reply, indent=1, default=str))


if __name__ == '__main__':
    main()
