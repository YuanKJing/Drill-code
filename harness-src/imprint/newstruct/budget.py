"""Persistent conservative trial reservations; no refunds after admission."""
import json
import os
import threading
from pathlib import Path


class Budget:
    def __init__(self, path, limit):
        self.path, self.limit = Path(path), int(limit)
        self.lock = threading.Lock()
        if self.limit <= 0:
            raise ValueError('positive trial limit required')
        self.used = json.loads(self.path.read_text())['used'] if self.path.exists() else 0

    def reserve(self, n):
        if not isinstance(n, int) or n < 0:
            raise ValueError('invalid trial count')
        with self.lock:
            if n > self.limit - self.used:
                raise ValueError(f'Trial budget exceeded: requested {n}, remaining {self.limit-self.used}. Reduce batch or submit.')
            new = self.used + n
            tmp = self.path.with_suffix('.tmp')
            with tmp.open('w') as f:
                json.dump({'limit': self.limit, 'used': new}, f)
                f.flush(); os.fsync(f.fileno())
            os.replace(tmp, self.path)
            self.used = new
            return {'limit': self.limit, 'reserved': new, 'remaining': self.limit-new}


def trial_count(service, req):
    cmd = req.get('cmd')
    if cmd in ('solve', 'sens'):
        raise ValueError('solve/sens unavailable under fixed trial budget; use run/batch/deploy')
    if cmd == 'run': return 1
    if cmd == 'deploy': return max(1, int(req.get('draws', 4)))
    if cmd != 'batch': return 0
    jobs = req.get('jobs')
    if isinstance(jobs, str): jobs = json.loads(service.path(jobs).read_text())
    if jobs is not None: return len(jobs)
    lays = req.get('layouts')
    if req.get('layouts_file'): lays = json.loads(service.path(req['layouts_file']).read_text())
    n = len(lays) if lays else int(req.get('draw', 8))
    return len(req.get('programs') or [req['program']]) * len(req.get('variants') or [{}]) * n
