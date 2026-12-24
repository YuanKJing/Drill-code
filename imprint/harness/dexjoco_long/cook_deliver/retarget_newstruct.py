"""Operator-only: a PRIVATE copy of the practice harness that also serves bimanual_cook_deliver.

    python3 -B retarget_newstruct.py --source /private/src/imprint --dest /private/retargeted

The task is cook-and-pack's kind in every respect the harness cares about: the official microwave scene and reset
draw, the basket with its handle hinge, a stage record latched in the environment, the three official microwave
experts mounted by RAX for sub-goals 1 to 4, a rendered goal image, the stacking task's d3 route with
``after_stages``. So this script does not have a rewrite table of its own: it takes cook-and-pack's
(``../../cook_pack/retarget_newstruct.py``: ``EDITS``, ``HARNESS_EDITS``, ``PACK_BLOCKS``; the same source anchors
and the same counts) and writes this task's entries from it:

- every ``bimanual_cook_pack`` becomes ``bimanual_cook_deliver`` and the installed modules are this task's;
- the boxed food is taken out (scene truth, rest test, stored scene, the count of objects an operator moves);
- the stored stage record is ``deliver_progress``; the task has eight sub-goals;
- the sentences that describe the task to the learner are this task's (``WORDS``, ``BLOCK_WORDS``).
Each replacement must be found exactly as often as stated; nothing is written unless every anchor and every
replacement matches. The judge module is ``deliver_judge.py`` of this folder.
"""
import argparse
import importlib.util
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK_DIR = HERE.parent.parent / 'cook_pack'
PACK, DELIVER = 'bimanual_cook_pack', 'bimanual_cook_deliver'
STACK = 'bimanual_block_stack6'
DELIVER_TEXT = ('\n## Task distribution\n\nThis custom task has {cap} control steps. Resets use the task\'s seeded distribution: the official '
                'microwave task\'s table height and hot dog placement, plus this task\'s own placement of the basket, with no appearance '
                'randomization or extra restore noise. Three expert demonstrations of sub-goals 1 to 4 are mounted at `runtime/experts` '
                '(recorded on the official microwave task, without the side table and the basket, and with the head camera at another '
                'position); there is no demonstration of sub-goals 5 to 8.\n')
# newstruct: (cook-and-pack's text, this task's, how often over all derived edits)
CODE = [
    ('"cook_pack_cap"', '"cook_deliver_cap"', 1),
    ('services/dexjoco/cook_pack_config.py', 'services/dexjoco/cook_deliver_config.py', 1),
    ('"services.dexjoco.cook_pack_env"', '"services.dexjoco.cook_deliver_env"', 1),
    ('from services.dexjoco.cook_pack import', 'from services.dexjoco.cook_deliver import', 2),
    ('                    "boxed_food": pose("boxed_food_0"), "basket": pose("bucket"),\n', '                    "basket": pose("bucket"),\n', 1),
    ('                self.objects["boxed_food"] = (int(m.body("boxed_food_0").id), int(m.joint("boxed_food_0_freejoint").dofadr[0]))\n', '', 1),
    ('from .pack_judge import truth as pack_truth', 'from .deliver_judge import truth as pack_truth', 1),
    ('    return 6 if task in ("%s", "%s") else ' % (STACK, PACK), '    return 6 if task == "%s" else 8 if task == "%s" else ' % (STACK, PACK), 1),
    ('"%s": 5}' % PACK, '"%s": 4}' % PACK, 1),          # hot dog, basket, door, handle
    ('pack_progress', 'deliver_progress', 4),
    ('(("hot_dog", "hot_dog_free"), ("boxed_food", "boxed_food_0_freejoint"), ("basket", "bucket_root"))', '(("hot_dog", "hot_dog_free"), ("basket", "bucket_root"))', 1),
    ('"reaching the target, the hot dog, the boxed food, the basket, its handle and "', '"reaching the target, the hot dog, the basket, its handle and "', 1),
]
# harness/newstruct (skill builder, launcher)
WORDS = [
    ('harness/cook_pack/task.py", "build_pack_config"', 'harness/cook_deliver/task.py", "build_deliver_config"', 1),
    ('D3_PACK_BLOCKS.md', 'D3_DELIVER_BLOCKS.md', 1),
    ('services/dexjoco/cook_pack_env.py', 'services/dexjoco/cook_deliver_env.py', 1),
    ('cook-and-pack task', 'cook-and-deliver task', 3),
    ('# Cook and pack: no demonstration copies in the skill; RAX mounts the three official microwave experts (sub-goals 1-4).',
     '# Cook and deliver: no demonstration copies in the skill; RAX mounts the three official microwave experts (sub-goals 1-4).', 1),
    ("and none of the last two; besides them", "and none of the last four; besides them", 1),
    ("and none of the last two. Do not invent one or extract actions from the goal image; keep demo-derived lessons for sub-goals 5 and 6 empty.",
     "and none of the last four. Do not invent one or extract actions from the goal image; keep demo-derived lessons for sub-goals 5 to 8 empty.", 1),
    ('(they show sub-goals 1 to 4 only; there is none of sub-goals 5 and 6)', '(they show sub-goals 1 to 4 only; there is none of sub-goals 5 to 8)', 1),
]
BLOCK_WORDS = [
    ('- Each later boundary declares `"after_stages": k`: the number of the task\'s sub-goals (TASK.md lists the six, in order) already done there, an integer 0..6 that must not decrease.',
     '- Each later boundary declares `"after_stages": k`: the number of the task\'s sub-goals (TASK.md lists the eight, in order) already done there, an integer 0..8 that must not decrease.'),
    ("Its target is the ending boundary's `after_stages`, or six at the program's end.", "Its target is the ending boundary's `after_stages`, or eight at the program's end."),
]
LEFT = ('cook_pack', 'cook-and-pack', 'boxed', 'sub-goals 5 and 6', 'last two', 'pack_progress', '0..6', 'the six')
NAMES = None   # the counts of the two literal task names in the source are checked by cook-and-pack's own table (below)


def pack_tables():
    spec = importlib.util.spec_from_file_location('cook_pack_retarget_for_deliver', PACK_DIR / 'retarget_newstruct.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _derive(table, words, pack, what):
    found = {old: 0 for old, _, _ in words}
    out = {}
    for rel, rows in table.items():
        new_rows = []
        for old, new, count in rows:
            new = new.replace(repr(pack.PACK_TEXT), repr(DELIVER_TEXT))
            for a, b, _ in words:
                found[a] += new.count(a)
                new = new.replace(a, b)
            new = new.replace(PACK, DELIVER)
            assert not any(w in new for w in LEFT), (what, rel, [w for w in LEFT if w in new], new[:160])
            new_rows.append((old, new, count))
        out[rel] = new_rows
    assert all(found[a] == n for a, _, n in words), (what, {a[:60]: (found[a], n) for a, _, n in words if found[a] != n})
    return out


def derive():
    pack = pack_tables()
    edits = _derive(pack.EDITS, CODE, pack, 'newstruct')
    harness = _derive(pack.HARNESS_EDITS, WORDS, pack, 'harness')
    blocks, words = [], dict(BLOCK_WORDS)
    for old, new, count in pack.PACK_BLOCKS:
        new = words.pop(new, new)
        assert not any(w in new for w in LEFT), new
        blocks.append((old, new, count))
    assert not words, list(words)
    return pack, edits, harness, blocks


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--dest', type=Path, required=True)
    a = p.parse_args()
    dest = a.dest.resolve()
    if any((d / '.git').exists() for d in [dest, *dest.parents]):
        raise SystemExit('Refuse a destination inside a git tree')
    pack, EDITS, HARNESS_EDITS, BLOCKS = derive()
    texts = {}
    for f in sorted((a.source / 'newstruct').rglob('*.py')):  # every rewrite is checked before anything is written
        rel = str(f.relative_to(a.source / 'newstruct'))
        s = f.read_text()
        if rel not in pack.IGNORED:
            assert (s.count(pack.COOK), s.count(pack.STACK)) == pack.NAMES.get(rel, (0, 0)), (rel, 'task names', s.count(pack.COOK), s.count(pack.STACK))
        for old, new, count in EDITS.get(rel, []):
            assert s.count(old) == count, (rel, old, s.count(old))
            s = s.replace(old, new)
        texts[rel] = s
    harness = {}
    for rel, edits in HARNESS_EDITS.items():
        s = (a.source / 'harness/newstruct' / rel).read_text()
        assert DELIVER not in s, rel
        for old, new, count in edits:
            assert s.count(old) == count, (rel, old[:90], s.count(old))
            s = s.replace(old, new)
        harness[rel] = s
    blocks = (a.source / 'harness/newstruct/skill/D3_STACK_BLOCKS.md').read_text()
    for old, new, count in BLOCKS:
        assert blocks.count(old) == count, ('D3_STACK_BLOCKS.md', old[:70], blocks.count(old))
        blocks = blocks.replace(old, new)
    blocks = blocks.replace('after_layers', 'after_stages').replace('layers', 'sub-goals').replace('layer', 'sub-goal')
    assert 'layer' not in blocks and blocks.count('after_stages') >= 5
    harness['skill/D3_DELIVER_BLOCKS.md'] = blocks
    out = dest / 'imprint'
    out.mkdir(parents=True, exist_ok=False)
    for part in ('newstruct', 'harness', 'experience'):
        shutil.copytree(a.source / part, out / part, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for rel, text in texts.items():
        (out / 'newstruct' / rel).write_text(text)
    shutil.copy2(HERE / 'deliver_judge.py', out / 'newstruct/deliver_judge.py')
    for rel, text in harness.items():
        (out / 'harness/newstruct' / rel).write_text(text)
    (out / 'harness/cook_deliver').mkdir()
    shutil.copy2(HERE / 'task.py', out / 'harness/cook_deliver/task.py')          # build_skill.task_cap reads it
    record = {'task': DELIVER, 'source': str(a.source), 'derived_from': 'cook_pack/retarget_newstruct.py',
              'newstruct_rewrites': sum(c for v in EDITS.values() for _, _, c in v),
              'harness_rewrites': sum(c for v in HARNESS_EDITS.values() for _, _, c in v)}
    (out / 'RETARGETED.json').write_text(json.dumps(record, indent=1) + '\n')
    print(json.dumps({'dest': str(out), **record}))


if __name__ == '__main__':
    main()
