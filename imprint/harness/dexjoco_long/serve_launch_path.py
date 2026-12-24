#!/usr/bin/env python3
"""Operator-only: the launch path of bimanual_microwave_serve in a PRIVATE practice-harness copy.

    python3 -B serve_launch_path.py --dest <root>/retargeted/imprint

../microwave_serve/retarget_newstruct.py makes a copy of the practice harness whose ``newstruct`` package also
serves the task (judge, scenes, cap, stored stage record) and says "a launch needs the task added to the skill
builder and launchers; that is not done here". ../cook_pack/retarget_newstruct.py did exactly that for cook-and-pack,
the same kind of task (the official microwave scene, an operator-judged stage record, the three official microwave
experts mounted by RAX for sub-goals 1 to 4, a rendered goal image, the stacking task's zero-copy d3 route). This
script takes THAT table (``HARNESS_EDITS``, ``PACK_BLOCKS``: the same source anchors, the same counts) and writes
the entries for this task: every ``bimanual_cook_pack`` becomes ``bimanual_microwave_serve`` and the sentences that
describe the task are this task's (``WORDS`` below; each must be found exactly as often as stated). Nothing is
written unless every anchor and every sentence matches.

The eight sub-goals are listed in the task's own instruction (``../microwave_serve/task.py`` ``PROMPT``, so in
TASK.md for every launcher); the Drill skill refers to that list ("TASK.md lists the eight, in order") and has none
of its own, exactly as cook-and-pack's and cook-and-deliver's skills.
"""
import argparse
import importlib.util
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent
PACK, SERVE = 'bimanual_cook_pack', 'bimanual_microwave_serve'
SERVE_TEXT = ('\n## Task distribution\n\nThis custom task has {cap} control steps. Resets use the task\'s seeded distribution: the official '
              'microwave task\'s table height and food placement, with no appearance randomization or extra restore noise. Three expert '
              'demonstrations of sub-goals 1 to 4 are mounted at `runtime/experts` (recorded on the official microwave task, which ends '
              'at the start button); there is no demonstration of sub-goals 5 to 8.\n')
# (old sentence of the cook-and-pack entry, this task's sentence, how often it occurs over all derived edits)
WORDS = [
    ('harness/cook_pack/task.py", "build_pack_config"', 'harness/microwave_serve/task.py", "build_serve_config"', 1),
    ('D3_PACK_BLOCKS.md', 'D3_SERVE_BLOCKS.md', 1),
    ('services/dexjoco/cook_pack_env.py', 'services/dexjoco/microwave_serve_env.py', 1),
    ('cook-and-pack task', 'cook-and-serve task', 3),
    ('# Cook and pack: no demonstration copies in the skill; RAX mounts the three official microwave experts (sub-goals 1-4).',
     '# Cook and serve: no demonstration copies in the skill; RAX mounts the three official microwave experts (sub-goals 1-4).', 1),
    ("and none of the last two; besides them", "and none of the last four; besides them", 1),
    ("(`runtime/experts`; recorded on the official microwave task, from another camera position) and none of the last two. Do not invent one "
     "or extract actions from the goal image; keep demo-derived lessons for sub-goals 5 and 6 empty.",
     "(`runtime/experts`; recorded on the official microwave task, which ends at the start button) and none of the last four. Do not invent "
     "one or extract actions from the goal image; keep demo-derived lessons for sub-goals 5 to 8 empty.", 1),
    ('(they show sub-goals 1 to 4 only; there is none of sub-goals 5 and 6)', '(they show sub-goals 1 to 4 only; there is none of sub-goals 5 to 8)', 1),
]
# the d3 block text: (cook-and-pack's replacement sentence, this task's)
BLOCK_WORDS = [
    ('Every object (the door and the basket handle included) must be static and both hands clear of every object.',
     'Every object (the door included) must be static and both hands clear of every object.'),
    ('- Each later boundary declares `"after_stages": k`: the number of the task\'s sub-goals (TASK.md lists the six, in order) already done there, an integer 0..6 that must not decrease.',
     '- Each later boundary declares `"after_stages": k`: the number of the task\'s sub-goals (TASK.md lists the eight, in order) already done there, an integer 0..8 that must not decrease.'),
    ("Its target is the ending boundary's `after_stages`, or six at the program's end.", "Its target is the ending boundary's `after_stages`, or eight at the program's end."),
    ('`progress` counts the task\'s sub-goals done in order since the start of the episode (a sub-goal counts from the first moment it holds and is not taken back). It is `ok` when progress is at least the target, all objects (the door and the basket handle included) are static and both hands are clear; the last sub-goal ends the episode with the handle in the hand, and reaching it is enough.',
     '`progress` counts the task\'s sub-goals done in order since the start of the episode (a sub-goal counts from the first moment it holds and is not taken back). It is `ok` when progress is at least the target, all objects (the door included) are static and both hands are clear.'),
]
LEFT = ('cook_pack', 'cook-and-pack', 'basket', 'boxed', 'handle in the hand', 'sub-goals 5 and 6', 'last two')


def pack_tables():
    spec = importlib.util.spec_from_file_location('cook_pack_retarget_for_serve', HARNESS / 'cook_pack/retarget_newstruct.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def derive():
    """(edits per file, block replacements) for this task, from cook-and-pack's tables."""
    pack = pack_tables()
    found = {old: 0 for old, _, _ in WORDS}
    edits = {}
    for rel, rows in pack.HARNESS_EDITS.items():
        out = []
        for old, new, count in rows:
            assert pack.PACK_TEXT not in new or new.count(repr(pack.PACK_TEXT)) == 1
            new = new.replace(repr(pack.PACK_TEXT), repr(SERVE_TEXT))
            for a, b, _ in WORDS:
                found[a] += new.count(a)
                new = new.replace(a, b)
            new = new.replace(PACK, SERVE)
            assert not any(w in new for w in LEFT), (rel, [w for w in LEFT if w in new], new[:200])
            out.append((old, new, count))
        edits[rel] = out
    assert all(found[a] == n for a, _, n in WORDS), {a[:50]: (found[a], n) for a, _, n in WORDS if found[a] != n}
    blocks, words = [], dict(BLOCK_WORDS)
    for old, new, count in pack.PACK_BLOCKS:
        if new in words:
            new = words.pop(new)
        assert not any(w in new for w in LEFT), new
        blocks.append((old, new, count))
    assert not words, list(words)
    return edits, blocks


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dest', type=Path, required=True)
    dest = p.parse_args().dest.resolve()
    base = dest / 'harness/newstruct'
    assert not (dest / 'ARRANGE_PATCHED.txt').exists(), 'apply before the arranged-scene patches'
    assert SERVE in (dest / 'newstruct/judge.py').read_text(), 'not a microwave_serve harness copy'
    edits, block_rows = derive()
    new = {}
    for rel, rows in edits.items():
        text = (base / rel).read_text()
        assert SERVE not in text, rel
        for old, repl, count in rows:
            assert text.count(old) == count, (rel, old[:90], text.count(old))
            text = text.replace(old, repl)
        new[rel] = text
    blocks = (base / 'skill/D3_STACK_BLOCKS.md').read_text()
    for old, repl, count in block_rows:
        assert blocks.count(old) == count, ('D3_STACK_BLOCKS.md', old[:70], blocks.count(old))
        blocks = blocks.replace(old, repl)
    blocks = blocks.replace('after_layers', 'after_stages').replace('layers', 'sub-goals').replace('layer', 'sub-goal')
    assert 'layer' not in blocks and blocks.count('after_stages') >= 5 and 'TASK.md lists the eight, in order' in blocks
    new['skill/D3_SERVE_BLOCKS.md'] = blocks
    for rel, text in new.items():
        (base / rel).write_text(text)
    (dest / 'harness/microwave_serve').mkdir()
    shutil.copy2(HARNESS / 'microwave_serve/task.py', dest / 'harness/microwave_serve/task.py')   # build_skill.task_cap reads it
    print(json.dumps({'dest': str(dest), 'task': SERVE, 'launch_path_rewrites': sum(c for v in edits.values() for _, _, c in v),
                      'block_rewrites': len(block_rows)}))


if __name__ == '__main__':
    main()
