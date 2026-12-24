#!/usr/bin/env python3
"""Operator-side no-progress guard; never edits a learner controller or calls the robot.

Only same-user, session-scoped bwrap process-group leaders running autonomous controllers
are eligible. Reads simulator step counters, not task labels/poses. Termination becomes an
ordinary failed rehearsal via the existing supervisor. Reports are copied with controller output.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import time


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def target(pid, root):
    p = Path('/proc') / str(pid)
    try:
        args = (p / 'cmdline').read_bytes().decode().split('\0')
        if p.stat().st_uid != os.getuid() or Path(args[0]).name != 'bwrap' or os.getpgid(pid) != pid:
            return None
        mode = args[-4] if args[-1] == '' else args[-3]
        if mode not in ('rehearsal', 'formal'):
            return None
        # An exact SDK mount identifies this sandbox, including a formal-worker root.
        for arg in args:
            f = Path(arg)
            if f.name == 'runtime.py' and f.parent.name.startswith('rax-controller-'):
                sandbox = f.parent
                if sandbox.is_relative_to(root) and f.is_file():
                    return sandbox
    except (OSError, ValueError):
        pass
    return None


def episode_state(sandbox, born):
    files = list((sandbox.parent / 'native/results').glob('*/sim/operator_state.json'))
    candidates = [f for f in files if f.stat().st_mtime >= born - 120]
    if not candidates:
        return None
    f = max(candidates, key=lambda p: p.stat().st_mtime)
    d = read(f)
    if not isinstance(d.get('step_id'), int):
        return None
    return d.get('episode_id'), d['step_id']


class Progress:
    def __init__(self, now):
        self.last = now
        self.value = None

    def expired(self, value, now, seconds):
        if value is not None and value != self.value:
            self.value, self.last = value, now
        return now - self.last >= seconds


def terminate(pid, sandbox, root, report, sig=signal.SIGTERM):
    if target(pid, root) != sandbox:
        return False
    out = sandbox / 'writable/output'
    out.mkdir(exist_ok=True, parents=True)
    (out / 'progress_watchdog.json').write_text(json.dumps(report, indent=2) + '\n')
    os.killpg(pid, sig)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('session', type=Path)
    ap.add_argument('--seconds', type=float, default=300)
    ap.add_argument('--poll', type=float, default=5)
    a = ap.parse_args()
    root = a.session.resolve()
    tracked = {}
    started = time.time()
    while True:
        now = time.monotonic()
        seen = set()
        for p in Path('/proc').iterdir():
            if not p.name.isdigit():
                continue
            pid = int(p.name)
            sandbox = target(pid, root)
            if sandbox is None:
                continue
            seen.add(pid)
            if pid not in tracked or tracked[pid]['sandbox'] != sandbox:
                tracked[pid] = dict(sandbox=sandbox, born=time.time(), progress=Progress(now), sent=None)
            t = tracked[pid]
            value = episode_state(sandbox, t['born'])
            if t['progress'].expired(value, now, a.seconds):
                if t['sent'] is not None and now - t['sent'] < 10:
                    continue
                report = dict(reason='no_simulation_progress', seconds=a.seconds,
                              last_episode_step=t['progress'].value, container=sandbox.name,
                              wall_time=time.time(), signal='SIGTERM' if t['sent'] is None else 'SIGKILL')
                sig = signal.SIGTERM if t['sent'] is None else signal.SIGKILL
                if terminate(pid, sandbox, root, report, sig):
                    with (root / 'progress_watchdog_events.jsonl').open('a') as f:
                        f.write(json.dumps(report) + '\n')
                    t['sent'] = now
        tracked = {p: t for p, t in tracked.items() if p in seen}
        life = read(root / 'agent-lifecycle.json')
        if life.get('status') in ('stopped', 'exited', 'failed') and not tracked:
            break
        if not life and time.time() - started > 600:
            break
        (root / 'progress_watchdog_status.json').write_text(json.dumps(dict(pid=os.getpid(), updated_at=time.time(), tracked=list(tracked), seconds=a.seconds)))
        time.sleep(a.poll)


if __name__ == '__main__':
    main()
