#!/usr/bin/env python3
"""A fresh PRIVATE root for one session (Drill or native RAX) of a task of the extended long-horizon suite.
No learner/model call, nothing shared is written.

    python3 -B prepare_root.py <root> --task <task>
    ->  <root>/{checkout, runtime, retargeted/imprint}, <root>/PREPARED.json (the task's own recipe record),
        <root>/LONG_PREPARED.json (this script's record: task, cap, sub-goals, arranged scenes, hashes)

One recipe per task, each calling the task's OWN existing code (nothing of it is rewritten here):

- ``bimanual_cook_pack``: ``../cook_pack/prepare_checkout.py <root> --harness-source <src> --goal <goal.jpg>``, then
  ``../stage_arrange/patch_arrange.py``, ``patch_arrange_v2.py``, ``patch_arrange_v3.py`` on the root's private
  harness copy: exactly the root ``../stage_arrange/launch_fast_claude.sh`` asks for.
- ``bimanual_hanoi7_wide``: a private checkout and runtime, the three ``bimanual_hanoi_random`` experts,
  ``../hanoi_long/apply_hanoi_long.sh``, the base harness tree as it is, the three arranged-scene patches and
  ``long_patch.py`` (the FAST scene sentence and ``after_move``).
- ``bimanual_block_stack6``: a private checkout and runtime, ``block_stack/install.py`` (branch ywang, from the
  harness source tree), the approved rendered goal image and an empty experts dir, the base harness tree as it is,
  the three arranged-scene patches and ``long_patch.py`` (the tower maker of ``makers/block_stack.py``, the FAST
  scene sentence, ``after_layers``).
- ``bimanual_block_stack9``: ``../block_stack_tall/prepare_checkout.py``, its ``goal.jpg``, ``../block_stack_tall/
  retarget_newstruct.py``, ``stack9_launch_path.py`` (what that folder left undone: the skill builder and the
  launchers of the copy), the three arranged-scene patches and ``long_patch.py``.
- ``bimanual_microwave_serve``: ``../microwave_serve/prepare_checkout.py --harness-source --goal``,
  ``serve_launch_path.py`` (the skill builder and launchers, derived from cook-and-pack's table), the three
  arranged-scene patches and ``long_patch.py`` (the maker of ``makers/microwave_serve.py``, the FAST sentence, the
  rest limits of a food lying in the microwave).
- ``bimanual_cook_deliver`` (new): cook-and-pack's recipe with the files of ``cook_deliver/`` (install, the three
  official microwave experts, the rendered goal image, the retarget derived from cook-and-pack's table), the three
  arranged-scene patches and ``long_patch.py`` (the maker of ``makers/cook_deliver.py``, the FAST sentence, the rest
  limits of a hot dog lying in the microwave).

Roots are made on the solid-state disk for a launch (``/home/ywang/dexjoco-long-<task>-<run>``) and under
``/data/ywang/dexjoco-long-dev/`` for tests.

Every input path is ``host_paths.py``'s: an environment variable ``LONG_...`` or, unset, the path on the host the
suite was built on (``python3 -B host_paths.py show``; ``check_host.sh`` checks them on a new host).
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent
sys.path.insert(0, str(HERE))
import host_paths   # noqa: E402  every input: an environment variable (LONG_...), else the path on the host the suite was built on

host_paths.export()   # the per-task scripts called below read the same variables for their own defaults
SRC = host_paths.get('LONG_HARNESS_SRC')                # git archive of branch ywang at 0851104
COOK_PACK_GOAL = host_paths.get('LONG_COOK_PACK_GOAL')  # the rendered goal of every cook_pack session
MICROWAVE_DEMOS = host_paths.get('LONG_MICROWAVE_DEMOS')  # the three official microwave experts, public form
DEXJOCO_SRC = host_paths.get('LONG_DEXJOCO_SRC')
ARRANGE = HARNESS / 'stage_arrange'
SOURCE = host_paths.get('LONG_SOURCE_CHECKOUT')   # the checkout lineage of every session since 2026-12-03
ENVS = host_paths.get('LONG_ENVS')
HANOI_DEMOS = host_paths.get('LONG_HANOI_DEMOS')
# the approved goal image of the six-cube task (prepare.py of the pilot asserts this hash); a copy kept with a finished session
STACK6_GOAL = host_paths.get('LONG_STACK6_GOAL')
STACK6_GOAL_SHA = host_paths.STACK6_GOAL_SHA


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def table():
    spec = importlib.util.spec_from_file_location('long_tasks_for_prepare', HERE / 'long_tasks.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(*cmd):
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if done.returncode:
        sys.stderr.write(done.stdout[-4000:] + done.stderr[-6000:])
        raise SystemExit(f'FAILED: {" ".join(str(c) for c in cmd)}')
    return done.stdout


def arranged(root):
    """The three arranged-scene patches of ../stage_arrange on the root's private harness copy (v1, v2, v3)."""
    dest = root / 'retargeted/imprint'
    out = []
    for name in ('patch_arrange.py', 'patch_arrange_v2.py', 'patch_arrange_v3.py'):
        out.append(run(sys.executable, '-B', ARRANGE / name, '--dest', dest).strip().splitlines()[-1][:60])
    return out


def cook_pack(root, a):
    run(sys.executable, '-B', HARNESS / 'cook_pack/prepare_checkout.py', root, '--source', a.source, '--demos', MICROWAVE_DEMOS,
        '--harness-source', a.harness_source, '--goal', COOK_PACK_GOAL)
    return {'recipe': 'cook_pack/prepare_checkout.py --harness-source --goal; stage_arrange/patch_arrange{,_v2,_v3}.py',
            'goal_source': str(COOK_PACK_GOAL), 'arranged_patches': arranged(root)}


def private_checkout(root, source):
    """<root>/checkout = the pinned RAX checkout lineage without its runtime; <root>/runtime private, its Python
    environments a symbolic link to the shared ones (the recipe of ../cook_pack/prepare_checkout.py)."""
    root.mkdir(parents=True, exist_ok=False)
    ck, rt = root / 'checkout', root / 'runtime'
    rt.mkdir()
    shutil.copytree(source, ck, symlinks=True,
                    ignore=shutil.ignore_patterns('runtime', '.git', '__pycache__', '*.pyc', 'learn-with-demo-structure-*'))
    (ck / 'runtime').symlink_to(rt)
    (rt / 'envs').symlink_to(ENVS)
    return ck, rt


def official_experts(source, target):
    """A task's demo folder (manifest.json + the three expert episodes it names), every file checked against the
    manifest's sha256 and copied unchanged; nothing else of the shared folder (candidates, other conditions' files)."""
    manifest = json.loads((source / 'manifest.json').read_text())
    names = manifest['experts']
    assert manifest['schema'] == 'dexjoco_demos_v1' and len(names) == 3 and len(set(names)) == 3, names
    (target / 'experts').mkdir(parents=True)
    for name in names:
        src, dst = source / 'experts' / name, target / 'experts' / name
        listed = manifest['files'][name]
        present = {str(f.relative_to(src)) for f in src.rglob('*') if f.is_file()}
        assert present == set(listed), (name, sorted(present ^ set(listed)))
        assert all(sha(src / rel) == digest for rel, digest in listed.items()), name
        shutil.copytree(src, dst)
    shutil.copyfile(source / 'manifest.json', target / 'manifest.json')
    return {'experts': names, 'source': str(source), 'source_manifest_sha256': sha(source / 'manifest.json')}


def plain_harness_copy(root, a, task):
    """<root>/retargeted/imprint = the branch-ywang harness tree as it is (the task is one of its own)."""
    out = root / 'retargeted/imprint'
    out.mkdir(parents=True)
    for part in ('newstruct', 'harness', 'experience'):
        shutil.copytree(a.harness_source / part, out / part, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (out / 'RETARGETED.json').write_text(json.dumps({'task': task, 'source': str(a.harness_source), 'newstruct_rewrites': 0,
                                                     'harness_rewrites': 0, 'note': 'a plain copy: the base harness serves this task'}, indent=1) + '\n')


def long_patch(root, task):
    return run(sys.executable, '-B', HERE / 'long_patch.py', '--dest', root / 'retargeted/imprint', '--task', task).strip().splitlines()[-1][:300]


def hanoi7(root, a):
    """../hanoi_long/apply_hanoi_long.sh on a private checkout and runtime (it installs the wide-board Hanoi tasks
    and gives bimanual_hanoi7_wide the three bimanual_hanoi_random experts, as every earlier session of the task
    had them: prereg/2026-12-02_ywang_h7-claude-replicates.md, launch_main2_claude_long_cell.sh); the base harness
    as it is; the arranged-scene patches; long_patch.py."""
    task = 'bimanual_hanoi7_wide'
    ck, rt = private_checkout(root, a.source)
    demos = official_experts(HANOI_DEMOS, rt / 'reference-demos/dexjoco/bimanual_hanoi_random')
    env = {**os.environ, 'HANOI_LONG_RUNTIMES': str(rt)}
    done = subprocess.run(['bash', str(HARNESS / 'hanoi_long/apply_hanoi_long.sh'), str(ck), str(rt)], capture_output=True, text=True, env=env)
    if done.returncode:
        sys.stderr.write(done.stdout + done.stderr)
        raise SystemExit('FAILED: apply_hanoi_long.sh')
    plain_harness_copy(root, a, task)
    note = run(sys.executable, '-B', HERE / 'hanoi7_text.py', '--checkout', ck).strip().splitlines()[-1]   # TASK.md: what the demonstrations show
    record = {'recipe': 'private checkout + runtime; the bimanual_hanoi_random experts; hanoi_long/apply_hanoi_long.sh; hanoi7_text.py '
                        '(TASK.md demonstration line); the base harness; stage_arrange/patch_arrange{,_v2,_v3}.py; long_patch.py',
              'demonstrations': demos, 'apply_hanoi_long': done.stdout.strip().splitlines()[-1], 'task_md_demonstrations': note,
              'arranged_patches': arranged(root),
              'long_patch': long_patch(root, task)}
    (root / 'PREPARED.json').write_text(json.dumps({'task': task, 'checkout': str(ck), 'runtime': str(rt), 'source': str(a.source), **record}, indent=2) + '\n')
    return record


def stack6(root, a):
    """The recipe of imprint/analysis/block_stack_pilot_2026-12-04/prepare.py (branch ywang): the task installed into
    a private checkout by block_stack/install.py, the approved rendered goal image, an EMPTY experts dir (the task has
    no demonstrations); the base harness as it is (it knows the task); the arranged-scene patches; long_patch.py with
    the tower maker."""
    task = 'bimanual_block_stack6'
    ck, rt = private_checkout(root, a.source)
    installed = json.loads(run(sys.executable, '-B', a.harness_source / 'harness/block_stack/install.py', ck, '--source', DEXJOCO_SRC).strip().splitlines()[-1])
    assert installed['task'] == task and installed['N'] == 6 and installed['cap'] == 11000, installed
    public = rt / 'reference-demos/dexjoco' / task
    (public / 'experts').mkdir(parents=True)
    assert sha(STACK6_GOAL) == STACK6_GOAL_SHA, 'the approved goal image of the six-cube task changed'
    shutil.copy2(STACK6_GOAL, public / 'goal.jpg')
    plain_harness_copy(root, a, task)
    record = {'recipe': 'private checkout + runtime; block_stack/install.py; approved goal image, empty experts dir; the base harness; '
                        'stage_arrange/patch_arrange{,_v2,_v3}.py; long_patch.py (makers/block_stack.py)',
              'installed': installed, 'goal_source': str(STACK6_GOAL),
              'task_files': {str(f.relative_to(ck)): sha(f) for f in sorted((ck / 'services/dexjoco').glob('block_stack*')) if f.is_file()},
              'arranged_patches': arranged(root), 'long_patch': long_patch(root, task)}
    (root / 'PREPARED.json').write_text(json.dumps({'task': task, 'checkout': str(ck), 'runtime': str(rt), 'source': str(a.source), **record}, indent=2) + '\n')
    return record


def stack9(root, a):
    """../block_stack_tall/prepare_checkout.py (private checkout with the task installed, private runtime, empty
    experts dir), the task's rendered goal image (../block_stack_tall/goal.jpg), ../block_stack_tall/
    retarget_newstruct.py (the newstruct package serves this task instead of the six-cube one),
    stack9_launch_path.py (the skill builder and launchers too), the arranged-scene patches, long_patch.py."""
    task = 'bimanual_block_stack9'
    tall = HARNESS / 'block_stack_tall'
    run(sys.executable, '-B', tall / 'prepare_checkout.py', root, '--source', a.source)
    ck, rt = root / 'checkout', root / 'runtime'
    public = rt / 'reference-demos/dexjoco' / task
    assert public.is_dir() and not any((public / 'experts').iterdir())
    shutil.copy2(tall / 'goal.jpg', public / 'goal.jpg')
    made = run(sys.executable, '-B', tall / 'retarget_newstruct.py', '--source', a.harness_source, '--checkout', ck, '--dest', root / 'retargeted')
    im = root / 'retargeted/imprint'
    path = json.loads(run(sys.executable, '-B', HERE / 'stack9_launch_path.py', '--dest', im).strip().splitlines()[-1])
    (im / 'RETARGETED.json').write_text(json.dumps({'task': task, 'source': str(a.harness_source), 'newstruct': made.strip().splitlines()[-1],
                                                    'harness_rewrites': path['launch_path_rewrites']}, indent=1) + '\n')
    record = {'recipe': 'block_stack_tall/prepare_checkout.py; its goal.jpg; block_stack_tall/retarget_newstruct.py; stack9_launch_path.py; '
                        'stage_arrange/patch_arrange{,_v2,_v3}.py; long_patch.py (makers/block_stack.py)',
              'goal_source': str(tall / 'goal.jpg'), 'launch_path': path, 'arranged_patches': arranged(root), 'long_patch': long_patch(root, task)}
    return record


def serve(root, a):
    """../microwave_serve/prepare_checkout.py --harness-source --goal (private checkout with the task, private runtime
    with the three official microwave experts under this task's name and the task's rendered goal image, the harness
    copy whose newstruct package serves the task), serve_launch_path.py (what that folder left undone: the skill
    builder and launchers), the arranged-scene patches, long_patch.py (maker, FAST sentence, the lying-food rest limits)."""
    task = 'bimanual_microwave_serve'
    folder = HARNESS / 'microwave_serve'
    run(sys.executable, '-B', folder / 'prepare_checkout.py', root, '--source', a.source, '--demos', MICROWAVE_DEMOS,
        '--harness-source', a.harness_source, '--goal', folder / 'goal.jpg')
    im = root / 'retargeted/imprint'
    path = json.loads(run(sys.executable, '-B', HERE / 'serve_launch_path.py', '--dest', im).strip().splitlines()[-1])
    (im / 'RETARGETED.json').write_text(json.dumps({'task': task, 'source': str(a.harness_source), 'newstruct': 'microwave_serve/retarget_newstruct.py',
                                                    'harness_rewrites': path['launch_path_rewrites']}, indent=1) + '\n')
    return {'recipe': 'microwave_serve/prepare_checkout.py --harness-source --goal; serve_launch_path.py; '
                      'stage_arrange/patch_arrange{,_v2,_v3}.py; long_patch.py (makers/microwave_serve.py)',
            'goal_source': str(folder / 'goal.jpg'), 'launch_path': path, 'arranged_patches': arranged(root), 'long_patch': long_patch(root, task)}


def deliver(root, a):
    """The new task, by cook-and-pack's recipe (../cook_pack/prepare_checkout.py) with this directory's cook_deliver/
    files: a private checkout with the task installed (cook_deliver/install.py), a private runtime with the three
    official microwave experts under this task's name (cook-and-pack's own install_demos, unchanged) and the
    task's rendered goal image (cook_deliver/goal.jpg), the harness copy (cook_deliver/retarget_newstruct.py, derived
    from cook-and-pack's table), the arranged-scene patches, long_patch.py. ``--feasibility-cap N`` (operator
    reference development only): the installed cap is N, no goal image is needed, and no launcher accepts the root."""
    task = 'bimanual_cook_deliver'
    folder = HERE / 'cook_deliver'
    ck, rt = private_checkout(root, a.source)
    cmd = [sys.executable, '-B', folder / 'install.py', ck, '--source', DEXJOCO_SRC] + (['--cap', a.feasibility_cap] if a.feasibility_cap else [])
    installed = json.loads(run(*cmd).strip().splitlines()[-1])
    assert installed['task'] == task and installed['stages'] == 8, installed
    spec = importlib.util.spec_from_file_location('cook_pack_prepare_for_deliver', HARNESS / 'cook_pack/prepare_checkout.py')
    pack = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pack)
    public = rt / 'reference-demos/dexjoco' / task
    demos = pack.install_demos(MICROWAVE_DEMOS, public, task)
    if not a.feasibility_cap:
        shutil.copy2(folder / 'goal.jpg', public / 'goal.jpg')
    made = run(sys.executable, '-B', folder / 'retarget_newstruct.py', '--source', a.harness_source, '--dest', root / 'retargeted')
    record = {'recipe': 'private checkout + runtime; cook_deliver/install.py; the three official microwave experts (cook_pack install_demos); '
                        'cook_deliver/goal.jpg; cook_deliver/retarget_newstruct.py; stage_arrange/patch_arrange{,_v2,_v3}.py; long_patch.py',
              'installed': installed, 'demonstrations': demos, 'harness_copy': json.loads(made.strip().splitlines()[-1]),
              'task_files': {str(f.relative_to(ck)): sha(f) for f in sorted((ck / 'services/dexjoco').glob('cook_deliver*')) if f.is_file()},
              'arranged_patches': arranged(root), 'long_patch': long_patch(root, task)}
    if a.feasibility_cap:
        record['feasibility_cap'] = int(a.feasibility_cap)
    (root / 'PREPARED.json').write_text(json.dumps({'task': task, 'checkout': str(ck), 'runtime': str(rt), 'source': str(a.source), **record}, indent=2) + '\n')
    return record


RECIPES = {'bimanual_cook_pack': cook_pack, 'bimanual_hanoi7_wide': hanoi7, 'bimanual_block_stack6': stack6, 'bimanual_block_stack9': stack9,
           'bimanual_microwave_serve': serve, 'bimanual_cook_deliver': deliver}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('root', type=Path)
    p.add_argument('--task', required=True)
    p.add_argument('--harness-source', type=Path, default=SRC)
    p.add_argument('--source', type=Path, default=SOURCE, help='the RAX checkout to copy')
    p.add_argument('--feasibility-cap', help='bimanual_cook_deliver only: a root for the operator reference (installed cap N, no goal image); no launcher accepts it')
    a = p.parse_args()
    tasks = table()
    spec = tasks.spec(a.task)
    root = a.root.resolve()
    if any((d / '.git').exists() for d in [root, *root.parents]):
        raise SystemExit('Refuse a root inside a git tree')
    if root.exists():
        raise SystemExit(f'{root} exists already: a root is made fresh')
    if a.feasibility_cap and a.task != 'bimanual_cook_deliver':
        raise SystemExit('--feasibility-cap: bimanual_cook_deliver only')
    record = {'root': str(root), 'task': a.task, 'cap': int(a.feasibility_cap or spec['cap']), 'sub_goals': list(spec['goals']),
              'arranged_after': spec['top'], 'key': spec['key'], 'harness_source': str(a.harness_source)}
    record.update(RECIPES[a.task](root, a))
    ck, rt, im = root / 'checkout', root / 'runtime', root / 'retargeted/imprint'
    assert (ck / spec['installed']).is_file(), f'{a.task} is not installed in the private checkout'
    folder = rt / 'reference-demos/dexjoco' / a.task
    experts = sorted(p.name for p in (folder / 'experts').iterdir()) if (folder / 'experts').is_dir() else []
    assert len(experts) == max(spec['rax_experts'], spec['skill_demos']), (experts, spec['rax_experts'], spec['skill_demos'])
    assert (folder / 'goal.jpg').is_file() == (spec['goal'] == 'rendered') or a.feasibility_cap
    top = json.loads(__import__('re').search(r'^TOP = (\{.*\})', (im / 'newstruct/arrange.py').read_text(), __import__('re').M).group(1))
    assert top.get(a.task, 0) == spec['top'], (top, spec['top'])
    assert (im / 'ARRANGE_V3_PATCHED.txt').is_file()
    record.update(experts=experts, goal_sha256=sha(folder / 'goal.jpg') if (folder / 'goal.jpg').is_file() else None,
                  manifest_sha256=sha(folder / 'manifest.json') if (folder / 'manifest.json').is_file() else None,
                  arrange_py_sha256=sha(im / 'newstruct/arrange.py'))
    (root / 'LONG_PREPARED.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record, indent=2))


if __name__ == '__main__':
    main()
