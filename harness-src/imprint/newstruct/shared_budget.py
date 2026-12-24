"""Opt-in, crash-conservative shared native/practice budget (stdlib only).

The file lives outside the learner workspace. Every admission and settlement is
serialized by flock; unfinished reservations survive process/service restarts.
Native allocations are idempotent by the native exploration index. Formal
episodes never call this module. Fractions are persisted as exact strings.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from fractions import Fraction
import fcntl
import json
import os
from pathlib import Path
import threading
import uuid

MARKER = "shared_budget.json"


class Refused(RuntimeError):
    pass


class SharedBudget:
    def __init__(self, root):
        self.path = Path(root) / MARKER

    @contextmanager
    def transaction(self):
        with self.path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = json.loads(self.path.read_text()) if self.path.exists() else None
            yield data

    def write(self, data):
        tmp = self.path.with_suffix('.tmp')
        with tmp.open('w') as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)
        fd = os.open(self.path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def initialize(self, total=32):
        with self.transaction() as data:
            if data is not None:
                raise RuntimeError('shared budget already initialized')
            self.write(dict(version=1, total=str(Fraction(total)), native={},
                            practice={}, events=[]))

    @staticmethod
    def values(data):
        native = len(data['native'])
        used = sum((Fraction(r['charged']) for r in data['practice'].values()
                    if 'charged' in r), Fraction())
        reserved = sum((Fraction(r['bound']) for r in data['practice'].values()
                        if 'charged' not in r), Fraction())
        left = Fraction(data['total']) - native - used - reserved
        return native, used, reserved, left

    def event(self, data, kind, **fields):
        data['events'].append(dict(t=datetime.now(timezone.utc).isoformat(),
                                  event=kind, **fields))
        self.write(data)

    def state(self):
        with self.transaction() as data:
            n, u, r, left = self.values(data)
            def num(v):
                return int(v) if v.denominator == 1 else float(v)
            return dict(shared_total_units=num(Fraction(data['total'])),
                        total_units=num(Fraction(data['total'])), native_used=n,
                        used_units=num(u), reserved_units=num(r),
                        remaining_units=num(left), remaining_exact=str(left))

    def admit_native(self, index):
        with self.transaction() as data:
            key = str(index)
            if key in data['native']:
                return
            if self.values(data)[3] < 1:
                raise Refused('Shared 32-unit budget: fewer than one unreserved unit remains; no episode started')
            data['native'][key] = 1
            self.event(data, 'native_admission', index=index)

    def reserve(self, amount, cmd):
        amount = Fraction(amount)
        if amount < 0:
            raise ValueError('negative reservation')
        with self.transaction() as data:
            left = self.values(data)[3]
            if amount > left:
                raise Refused(f'Shared budget: request needs {amount}, {left} unreserved units remain; nothing ran')
            key = uuid.uuid4().hex
            data['practice'][key] = dict(bound=str(amount), cmd=cmd)
            self.event(data, 'practice_reserve', id=key, bound=str(amount), cmd=cmd)
            return key

    def settle(self, key, charged):
        charged = Fraction(charged)
        with self.transaction() as data:
            record = data['practice'][key]
            if 'charged' in record:
                raise RuntimeError('reservation already settled')
            if not 0 <= charged <= Fraction(record['bound']):
                raise ValueError('charge outside reserved bound; reservation retained')
            record['charged'] = str(charged)
            self.event(data, 'practice_settle', id=key, charged=str(charged))


class PracticeBudget:
    """Service UnitBudget interface; one reservation per request thread."""
    def __init__(self, ledger):
        self.shared = SharedBudget(Path(ledger).parent)
        self.local = threading.local()

    def left(self):
        return Fraction(self.shared.state()['remaining_exact'])

    def state(self):
        return self.shared.state()

    def reserve(self, n, cmd):
        from .service import BudgetRefused
        if getattr(self.local, 'key', None) is not None:
            raise RuntimeError('nested practice reservation')
        try:
            self.local.key = self.shared.reserve(n, cmd)
        except Refused as e:
            raise BudgetRefused(str(e)) from e

    def settle(self, reserved, charged):
        self.shared.settle(self.local.key, charged)
        self.local.key = None


def native_admission(root, index):
    if (Path(root) / MARKER).is_file():
        SharedBudget(root).admit_native(index)


def public_status(root, value):
    if (Path(root) / MARKER).is_file():
        state = SharedBudget(root).state()
        value['shared_episode_budget'] = state
        value['exploration_remaining'] = min(value['exploration_remaining'],
                                              int(Fraction(state['remaining_exact'])))
