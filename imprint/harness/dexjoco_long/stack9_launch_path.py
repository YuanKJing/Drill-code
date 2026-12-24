#!/usr/bin/env python3
"""Operator-only: the launch path of the nine-cube tower task in a PRIVATE practice-harness copy.

    python3 -B stack9_launch_path.py --dest <root>/retargeted/imprint

../block_stack_tall/retarget_newstruct.py makes a copy of the practice harness whose ``newstruct`` package serves
``bimanual_block_stack9`` INSTEAD of the six-cube task (judge, scenes, cap, layer count) and says "a launch needs the
task added to the skill builder and launchers, which is not done here". This script does that in the same way, in
the same copy: in ``harness/newstruct`` the six-cube task's literal name becomes the nine-cube task's (skill builder,
apply script, launcher: the zero-demonstration d3 route with the goal image), the cap is read from this task's
configuration, the installed-environment check names this task's module, and the two places of the d3 text that say
"6" / "six" layers say "9" / "nine". Each rewrite asserts the number of places it expects; nothing is written unless
all match. Everything else of the skill text is the six-cube task's, word for word.
"""
import argparse
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
TALL = HERE.parent / 'block_stack_tall'
OLD, NEW = 'bimanual_block_stack6', 'bimanual_block_stack9'
EDITS = {
    'build_skill.py': [(OLD, NEW, 17), ('imprint / "harness/block_stack/task.py"', 'imprint / "harness/block_stack_tall/task.py"', 1)],
    'apply_newstruct.sh': [(OLD, NEW, 3), ('services/dexjoco/block_stack_env.py', 'services/dexjoco/block_stack_tall_env.py', 1)],
    'launch_newstruct.sh': [(OLD, NEW, 2)],
    'skill/D3_STACK_BLOCKS.md': [('an integer 0..6 that must not decrease', 'an integer 0..9 that must not decrease', 1),
                                 ("or six at the program's end", "or nine at the program's end", 1)],
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dest', type=Path, required=True)
    dest = p.parse_args().dest.resolve()
    base = dest / 'harness/newstruct'
    assert not (dest / 'ARRANGE_PATCHED.txt').exists(), 'apply before the arranged-scene patches'
    assert NEW in (dest / 'newstruct/judge.py').read_text() and OLD not in (dest / 'newstruct/judge.py').read_text(), 'not a nine-cube harness copy'
    new = {}
    for rel, edits in EDITS.items():
        text = (base / rel).read_text()
        for old, repl, count in edits:
            assert text.count(old) == count, (rel, old, text.count(old))
            text = text.replace(old, repl)
        new[rel] = text
    for rel, text in new.items():
        (base / rel).write_text(text)
    (dest / 'harness/block_stack_tall').mkdir()
    shutil.copy2(TALL / 'task.py', dest / 'harness/block_stack_tall/task.py')   # build_skill.task_cap reads it
    print(json.dumps({'dest': str(dest), 'task': NEW, 'launch_path_rewrites': sum(c for v in EDITS.values() for _, _, c in v)}))


if __name__ == '__main__':
    main()
