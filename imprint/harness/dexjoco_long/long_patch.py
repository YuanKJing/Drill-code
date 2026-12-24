#!/usr/bin/env python3
"""Operator-only: what a task of the long suite other than bimanual_cook_pack needs ON TOP of the three arranged-scene
patches of ../stage_arrange (patch_arrange.py, _v2, _v3), in a PRIVATE practice-harness copy.

    python3 -B long_patch.py --dest <root>/retargeted/imprint --task <task>

../stage_arrange knows two tasks: bimanual_cook_pack (makers, FAST scene sentence) and bimanual_hanoi7_wide (makers
only). This script adds, for the ONE task the root is prepared for (table ``PATCH`` below):

- the sentence of FAST.md that says what the arranged scenes look like (``scenes`` of the skill builder's hook);
- the word the task's programs declare their count with, where it is not ``after_stages`` (the FAST texts name
  ``after_stages``; the Hanoi skill says ``after_move``, the stacking skill ``after_layers``);
- for a task ../stage_arrange has no arrangement for: the maker (``makers/<task>.py`` of this directory, appended to
  the copy's ``newstruct/arrange.py``), its entry in ``MAKERS`` and ``TOP``;
- further count-asserted rewrites the task needs (``extra``).
Nothing is written unless every rewrite finds the number of places it expects. bimanual_cook_pack is refused: its
copy is exactly what ../stage_arrange/launch_fast_claude.sh runs.
"""
import argparse
import hashlib
import importlib.util
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
COOK_SCENES = "        scenes = {'bimanual_cook_pack': "
DOC_READY = '        assert "<<" not in doc and "<this-skill>" not in doc\n'
TOP_LINE = re.compile(r'^TOP = (\{.*\})$', re.M)

# task -> {scenes: sentence of FAST.md, maker: file under makers/ or None (the copy's arrange.py has it), extra:
#          {relative file: [(old, new, count)]}}
def _hanoi7():
    spec = importlib.util.spec_from_file_location('hanoi7_text_for_patch', HERE / 'hanoi7_text.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# (the whole FACTS block of the copy's DEMO_BLOCKS.md, whatever it says, -> the reference to TASK.md; checked in main)
HANOI7_FACTS = ('<<BEGIN FACTS_bimanual_hanoi7_wide>>', _hanoi7().SKILL_FACTS, 'block')
PATCH = {
    'bimanual_hanoi7_wide': {
        'scenes': ('In this task a sub-goal is one move of the seven the instruction lists, and a rest boundary declares the '
                   'moves done with `after_move`. After k moves the three disks stand on the pegs as the instruction has them '
                   'after its first k moves, each within 2 mm of its peg\'s axis and turned about the peg by any angle.'),
        'maker': None,
        # The frozen Drill configuration (retry guidance manual-general32-v1 on d3) was written for the six-cube task;
        # the skill builder refuses it for every other d3 task. This task takes it with its own d3 text (after_move,
        # what the demonstrations show) unchanged: one condition of the builder.
        'extra': {'harness/newstruct/build_skill.py': [
            ('(task == "bimanual_block_stack6" and variant in ("d1r", "d3") and retry_guidance == "manual-general32-v1")',
             '(task in ("bimanual_block_stack6", "bimanual_hanoi7_wide") and variant in ("d1r", "d3") and retry_guidance == "manual-general32-v1")', 1),
            # 2026-12-16, fairness: the skill says nothing of the task itself that TASK.md does not (hanoi7_text.py).
            # The paragraph "the step limit ... allows moving one disk at a time. Put each disk down and let go ..." is
            # left out, as the builder leaves it out for the microwave and the six-cube task (the d3 text states the
            # rest-boundary rule in general words: "design the program so that the task comes to rest in between").
            ('paragraph=("" if task in ("bimanual_microwave_cook", "bimanual_block_stack6") else LONG_PARAGRAPH',
             'paragraph=("" if task in ("bimanual_microwave_cook", "bimanual_block_stack6", "bimanual_hanoi7_wide") else LONG_PARAGRAPH', 1)],
            # the d3 block text: the measured fact of an operator reference and two examples that name the task's objects
            'harness/newstruct/skill/D3_BLOCKS.md': [
                ("`null` when the scene is at none of the task's rest states: for example a disk on the table),",
                 "`null` when the scene is at none of the task's rest states),", 1),
                ('a check on a held object is computed from a partly hidden object (the fingers cover\n'
                 '  part of it, and on a measured reference program the perceived centre of a held disk was about 30 mm off, so a 20 mm check\n'
                 '  on it failed on 76 to 88 percent of the runs in which the move succeeded); a tolerance',
                 'a check on a held object is computed from a partly hidden object (the fingers cover\n'
                 '  part of it); a tolerance', 1),
                ('so a disk that `ground.locate` does not see at the survey must be reported as missing',
                 'so an object that `ground.locate` does not see at the survey must be reported as missing', 1)],
            # what the demonstrations show: TASK.md says it for both launchers; the skill refers to it
            'harness/newstruct/skill/DEMO_BLOCKS.md': [HANOI7_FACTS]}},
    'bimanual_block_stack6': {
        'scenes': ('In this task a sub-goal is one layer of the tower, and a rest boundary declares the layers standing with '
                   '`after_layers`. After k layers the first k cubes of the order stand on each other in the marked target area, '
                   'set there by hand: the tower within a few millimetres of the middle of the target, each cube level and turned '
                   'about the vertical by any angle up to 45 degrees. The other cubes are where the reset of the layout put them.'),
        'maker': 'block_stack.py', 'extra': {}},
}
PATCH['bimanual_block_stack9'] = dict(PATCH['bimanual_block_stack6'])   # the same tower, nine cubes
# The food lying on the microwave floor never gets below the rest test's usual speed limits in this simulator
# (../stage_arrange/patch_arrange.py REST: it jitters in place; inside the microwave the limits are 0.05 m/s and
# 3 rad/s). That correction names the official task and cook-and-pack; a task with the same scene gets it too, and its
# own judge module takes "static" from the rest test's reasons, as cook-and-pack's does (pack_judge.py), instead of
# the environment's strict flag for a food on the table.
LYING = ('sim.env_name in ("bimanual_microwave_cook", "bimanual_cook_pack")', 'sim.env_name in ("bimanual_microwave_cook", "bimanual_cook_pack", %r)')
PATCH['bimanual_microwave_serve'] = {
    'scenes': ('After sub-goals 1, 2, 5, 6 and 7 the door stands open at 57 to 72 degrees, after 3 and 4 it is closed; after sub-goals 2 to 5 '
               'the food lies somewhere on the microwave floor; after sub-goal 6 it lies on the table about where an episode starts with it; '
               'after sub-goal 7 it lies on the marked serving area.'),
    'maker': 'microwave_serve.py',
    'extra': {
        'newstruct/practice.py': [(LYING[0], LYING[1] % 'bimanual_microwave_serve', 1)],
        'newstruct/serve_judge.py': [
            ('    static = bool(m["food_still"] and door_speed < ANGULAR_TOL)\n    hands_clear = not m["hand_contacts"]\n    r = rest(sim)\n',
             '    hands_clear = not m["hand_contacts"]\n    r = rest(sim)\n'
             '    moving = [w for w in (r["reason"] or "").split("; ") if "moving" in w or "turning" in w]\n'
             '    static = bool(not moving and door_speed < ANGULAR_TOL)   # what the rest test calls moving (its limits for a food lying in the microwave)\n', 1)]}}
PATCH['bimanual_cook_deliver'] = {
    'scenes': ('After sub-goals 1, 2, 5, 6 and 7 the door stands open at 57 to 72 degrees, after 3 and 4 it is closed; after sub-goals 2 to 5 '
               'the hot dog lies somewhere on the microwave floor; after sub-goal 6 it lies on the table about where an episode starts with it; '
               'after sub-goal 7 it lies in the basket.'),
    'maker': 'cook_deliver.py',
    'extra': {'newstruct/practice.py': [(LYING[0], LYING[1] % 'bimanual_cook_deliver', 1)]}}


def table():
    spec = importlib.util.spec_from_file_location('long_tasks_for_patch', HERE / 'long_tasks.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dest', type=Path, required=True)
    p.add_argument('--task', required=True)
    a = p.parse_args()
    dest, task = a.dest.resolve(), a.task
    if task not in PATCH:
        raise SystemExit(f'long_patch.py: no entry for {task} (bimanual_cook_pack needs none)')
    spec, entry = table().TASKS[task], PATCH[task]
    assert (dest / 'ARRANGE_V3_PATCHED.txt').exists(), 'apply ../stage_arrange/patch_arrange.py, _v2 and _v3 first'
    marker = dest / 'LONG_PATCHED.txt'
    assert not marker.exists(), 'already patched'
    edits = {'harness/newstruct/build_skill.py': [(COOK_SCENES, '        scenes = {%r: %r, \'bimanual_cook_pack\': ' % (task, entry['scenes']), 1)]}
    if spec['key'] != 'after_stages':
        edits['harness/newstruct/build_skill.py'].append(
            (DOC_READY, DOC_READY + '        if task == %r:  # the word this task\'s programs declare their count with\n'
                                    '            assert doc.count("after_stages") >= 2\n'
                                    '            doc = doc.replace("after_stages", %r)\n' % (task, spec['key']), 1))
    for rel, more in entry['extra'].items():
        edits.setdefault(rel, []).extend(more)
    new = {}
    for rel, changes in edits.items():
        text = (dest / rel).read_text()
        for old, repl, count in changes:
            if count == 'block':     # a whole <<BEGIN name>> ... <<END>> block of a skill text file
                assert text.count(old) == 1, f'{rel}: expected one {old}'
                a = text.index(old) + len(old) + 1
                b = text.index('<<END>>', a)
                assert 'moves 6 and 7' in text[a:b], f'{rel}: the block {old} is not the one this rewrite was written for'
                text = text[:a] + repl + '\n' + text[b:]
                continue
            found = text.count(old)
            assert found == count, f'{rel}: expected {count} of {old[:80]!r}, found {found}'
            text = text.replace(old, repl)
        new[rel] = text
    arrange = new.get('newstruct/arrange.py') or (dest / 'newstruct/arrange.py').read_text()
    top = json.loads(TOP_LINE.search(arrange).group(1))
    if entry['maker']:
        assert task not in top, f'{task} already has an arrangement'
        source = (HERE / 'makers' / entry['maker']).read_text()
        assert 'def maker(' in source and 'MAKERS[' not in source
        top[task] = spec['top']
        line = 'TOP = ' + json.dumps(top)
        assert arrange.count('\n\n\ndef supports(task):\n') == 1
        arrange = TOP_LINE.sub(lambda m: line, arrange, count=1)
        arrange += ('\n\n# ---------------------------------------------------------------------------- %s (dexjoco_long/makers/%s)\n'
                    % (task, entry['maker'])) + source.replace('def maker(', 'def _long_maker(') + '\n\nMAKERS[%r] = _long_maker\n' % task
        new['newstruct/arrange.py'] = arrange
    assert top.get(task) == spec['top'], (top, spec['top'])
    for rel, text in new.items():
        (dest / rel).write_text(text)
    digest = {rel: hashlib.sha256((dest / rel).read_bytes()).hexdigest()[:16] for rel in new}
    marker.write_text(f'task {task}\n' + ''.join(f'{k} {v}\n' for k, v in digest.items()))
    print('long_patch', task, digest)


if __name__ == '__main__':
    main()
