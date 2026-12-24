#!/usr/bin/env python3
"""Operator-only: the learner-visible text of bimanual_hanoi7_wide that names what its demonstrations show, in ONE
place for both launchers: TASK.md of the PRIVATE checkout (2026-12-16).

    python3 -B hanoi7_text.py --checkout <root>/checkout

The task's instruction (``../hanoi_wide/wide_layouts.py`` ``PROMPT``, shared with other tasks and sessions, not
touched) lists the seven moves. What the three demonstrations show of them was said only in the Drill skill
(``skill/DEMO_BLOCKS.md`` ``FACTS_bimanual_hanoi7_wide``), so a native RAX learner was not told. This script adds one
line "**Demonstrations:** ..." to the task's TASK.md in the private checkout, after the instruction, the way
cook-and-pack's registration does (a task-scoped hook at the end of ``services/dexjoco/task_rules.py``, behind a
marker, refusing an unexpected source anchor). ``long_patch.py`` makes the Drill skill of the private harness copy
refer to that line instead of carrying the facts (``SKILL_FACTS``), and removes the other sentences of that skill
that said something of the task itself.

The sessions of this task of November and December 2026 (prereg 2026-11-27, 2026-11-28 .. 2026-12-02) had the old
texts: the facts paragraph, the "one disk at a time" paragraph and the measured 30 mm sentence in the Drill skill, no
demonstration line in TASK.md.
"""
import argparse
from pathlib import Path

TASK = 'bimanual_hanoi7_wide'
# Facts only: which moves are shown; nothing about how they are done.
DEMO_NOTE = ('The three expert demonstrations were recorded on the official two-move task bimanual_hanoi_random, on its '
             'own layouts: they show only the last two of the seven moves (the medium disk from the middle peg to the '
             'right peg, then the small disk from the left peg to the right peg), starting from the arrangement after '
             'the fifth move. There is no demonstration of the first five moves.')
# What the Drill skill says in place of its own facts paragraph (no task fact).
SKILL_FACTS = ('**What the demonstrations show of THIS task, and what they do not**: `TASK.md` says it ("Demonstrations"). '
               'They were recorded on a\nshorter task and show only a part of this one. For what they do not show you have '
               'only `TASK.md`, the goal images, your\ncameras and what your own episodes show.')
ANCHOR = '    return "\\n".join(lines)'
MARKER = 'DEXJOCO_LONG hanoi7 demonstrations'
HOOK = ('    if task == %r:  # %s\n'
        '        at = next(i for i, line in enumerate(lines) if line.startswith("**Instruction:**"))\n'
        '        lines = lines[:at + 1] + ["", "**Demonstrations:** " + %r] + lines[at + 1:]\n' % (TASK, MARKER, DEMO_NOTE)) + ANCHOR


def patch_checkout(checkout):
    path = Path(checkout) / 'services/dexjoco/task_rules.py'
    text = path.read_text()
    assert MARKER not in text, 'already patched'
    assert text.count(ANCHOR) == 1, 'task_rules.py: the end of the TASK.md text is not the one this hook expects'
    path.write_text(text.replace(ANCHOR, HOOK))
    return {'file': str(path), 'demo_note': DEMO_NOTE}


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--checkout', type=Path, required=True)
    print(patch_checkout(p.parse_args().checkout))
