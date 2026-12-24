"""Opt-in discovery budget; uses completed native results and already-paid labels only."""
import json
from pathlib import Path

GUIDANCE = 'manual-rest32-v1'
LIMIT = 12


def read(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def enabled(root):
    return read(Path(root) / 'newstruct_condition.json').get('retry_guidance') == GUIDANCE


def success_evidence(root):
    root = Path(root)
    state = read(root / 'state.json')
    manual = state.get('interactive_success')
    if isinstance(manual, dict) and manual.get('episode') is not None:
        return {'kind':'native_manual', 'episode':manual['episode'], 'time':manual.get('at')}
    for result in state.get('results', []):
        if result.get('mode') in ('interactive', 'rehearsal') and (result.get('task_complete') is True
                or result.get('evaluation', {}).get('task_complete') is True):
            return {'kind': 'native', 'episode': result.get('episode_id')}
    # This operator-only ledger includes private fields. Inspect only the paid
    # whole-run label flag and bookkeeping; never expose object state to learners.
    path = root / 'newstruct_ledger.jsonl.truth.jsonl'
    try:
        lines = path.read_text().splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if (row.get('labelled') is True and row.get('official') is True
                and row.get('start') == 0 and row.get('stop') is None):
            return {'kind': 'paid_whole_run_label', 'time': row.get('t')}
    return None
