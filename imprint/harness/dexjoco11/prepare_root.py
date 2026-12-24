#!/usr/bin/env python3
"""A fresh PRIVATE root for one Drill session of an OFFICIAL DexJoCo task; no learner/model call, nothing shared is written.

    python3 -B prepare_root.py <root> --task bimanual_microwave_cook|bimanual_hanoi|bimanual_assembly
        [--harness-source <imprint tree of branch ywang>] [--source <RAX checkout>] [--demos <reference-demos/dexjoco>]
    ->  <root>/{checkout, runtime, retargeted/imprint}, <root>/PREPARED.json

Same recipe as ../cook_pack/prepare_checkout.py:
- ``checkout``: a copy of the pinned RAX checkout lineage without its runtime (no task is installed: the official
  names are RAX's own, ``services/dexjoco/tasks.py`` ``OFFICIAL_TASKS``);
- ``runtime``: private; its Python environments are a symbolic link to the shared ones (read-only use);
  ``runtime/reference-demos/dexjoco/<task>/`` = ``manifest.json`` byte for byte and ``experts/`` with EXACTLY the
  three expert episodes the manifest names, every file checked against the manifest's sha256 and copied unchanged.
  Nothing else of the shared experts dir is copied (bimanual_assembly's holds ``SUCCESS_SKETCH.md``, another
  condition's file; hammer_nail's the parameter sheets), and the copy is made read-only;
- ``retargeted/imprint``: the private practice-harness copy (retarget.py) that serves the task.

The goal images of an official task are the last keyframe of each of its three experts: RAX's own
``--demonstration-context terminal_state`` copies them from the experts dir into the workspace
(services/dexjoco/demonstrations.py); there is no separate goal file to install (only custom tasks have one).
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
# The four inputs of a root. The defaults are the paths of the host run 1 was made on; another machine sets the
# environment variables (ops/README.md, ops/check_host.sh) or passes --source / --harness-source / --demos.
SOURCE = Path(os.environ.get('D11_SOURCE_CHECKOUT') or '/home/ywang/assembly-manual-20261203/drill/checkout')   # the lineage of every session since 2026-12-03
ENVS = Path(os.environ.get('D11_ENVS') or '/home/ywang/rax/runtime-dexjoco/envs')
DEMOS = Path(os.environ.get('D11_DEMOS') or '/home/ywang/rax/runtime-dexjoco/reference-demos/dexjoco')
HARNESS = Path(os.environ.get('D11_HARNESS_SRC') or '/data/ywang/demo3-20261208/src/imprint')               # git archive of branch ywang at 0851104


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def table():
    spec = importlib.util.spec_from_file_location('d11_tasks_for_prepare', HERE / 'd11_tasks.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def install_demos(source, target, task):
    """The task's three official expert episodes and its manifest, unchanged; nothing else."""
    manifest = json.loads((source / 'manifest.json').read_text())
    assert manifest['schema'] == 'dexjoco_demos_v1' and manifest['task'] == task and manifest['regime'] == 'rand_obj', \
        {k: manifest.get(k) for k in ('schema', 'task', 'regime')}
    names = manifest['experts']
    assert len(names) == 3 and len(set(names)) == 3, names
    (target / 'experts').mkdir(parents=True)
    count = 0
    for name in names:
        src, dst = source / 'experts' / name, target / 'experts' / name
        listed = manifest['files'][name]
        present = {str(f.relative_to(src)) for f in src.rglob('*') if f.is_file()}
        assert present == set(listed), (name, sorted(present ^ set(listed)))      # nothing added to the episode
        assert all(sha(src / rel) == digest for rel, digest in listed.items()), name
        shutil.copytree(src, dst)
        assert {str(f.relative_to(dst)): sha(f) for f in dst.rglob('*') if f.is_file()} == listed, name
        count += len(listed)
    shutil.copyfile(source / 'manifest.json', target / 'manifest.json')
    left_out = sorted(p.name for p in (source / 'experts').iterdir() if p.name not in names)
    assert sorted(p.name for p in (target / 'experts').iterdir()) == sorted(names)
    for f in [target / 'experts', *(target / 'experts').rglob('*')]:
        f.chmod(0o555 if f.is_dir() else 0o444)
    (target / 'experts').chmod(0o755)   # apply_newstruct.sh checks and lists it; the marker goes next to manifest.json
    frames = [json.loads((target / 'experts' / n / 'frames/index.json').read_text())['frames'] for n in names]
    assert all(len(f) >= 1 for f in frames)
    return {'experts': names, 'files': count, 'source': str(source), 'manifest_sha256': sha(target / 'manifest.json'),
            'not_copied_from_the_shared_experts_dir': left_out,
            'goal_images': 'the last keyframe of each expert (RAX terminal_state context); no separate goal file'}


def no_demos(target, task, checkout):
    """A task folder WITHOUT experts (the rand_obj experts of the task are not installed on this machine): an empty
    experts dir and a manifest that names none. The private harness copy then builds the skill without demonstration
    copies and launches RAX with demonstration context ``none`` (no goal images either: RAX takes them from the
    experts). RAX's skill gate for the Drill skill looks the marker up through ``expert_root``, which refuses a
    task without three experts: in THIS private checkout the gate reads the task folder directly."""
    (target / 'experts').mkdir(parents=True)
    (target / 'manifest.json').write_text(json.dumps({
        'schema': 'dexjoco_demos_v1', 'task': task, 'regime': 'rand_obj', 'experts': [], 'files': {},
        'note': 'no rand_obj expert episodes are installed for this task on this machine (prepare_root.py --no-demos)'}, indent=2) + '\n')
    recipes = checkout / 'services/workspace/recipes.py'
    text = recipes.read_text()
    old = ('        from services.dexjoco.demonstrations import expert_root\n'
           '        return (expert_root(setup.task).parent / name).is_file()\n')
    new = ('        from services.dexjoco.demonstrations import demos_root  # dexjoco11 --no-demos root: no experts to validate\n'
           '        return (demos_root() / setup.task / name).is_file()\n')
    assert text.count(old) == 1, 'recipes.py: the task-marker helper is not the one patch_checkout.py writes'
    recipes.write_text(text.replace(old, new))
    return {'experts': [], 'files': 0, 'source': None, 'goal_images': 'none (RAX demonstration context none)',
            'checkout_change': 'services/workspace/recipes.py _imprint_task_marker reads the task folder without validating experts'}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('root', type=Path)
    p.add_argument('--task', required=True)
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--harness-source', type=Path, default=HARNESS)
    p.add_argument('--demos', type=Path, default=DEMOS)
    p.add_argument('--no-demos', action='store_true', help='the task has no rand_obj experts installed (pick_bucket today): a root for '
                   'a launch WITHOUT demonstrations and goal images; refused when the experts are installed')
    a = p.parse_args()
    tasks = table()
    if a.task not in tasks.SPECS:
        raise SystemExit(f'--task: one of {", ".join(tasks.NAMES)}')
    root = a.root.resolve()
    if any((d / '.git').exists() for d in [root, *root.parents]):
        raise SystemExit('Refuse a root inside a git tree')
    root.mkdir(parents=True, exist_ok=False)
    ck, rt = root / 'checkout', root / 'runtime'
    rt.mkdir()
    shutil.copytree(a.source, ck, symlinks=True,
                    ignore=shutil.ignore_patterns('runtime', '.git', '__pycache__', '*.pyc', 'learn-with-demo-structure-*'))
    (ck / 'runtime').symlink_to(rt)
    (rt / 'envs').symlink_to(ENVS)
    # the checkout must know the task under its official name, with the table's cap, and carry the wide-layout hook
    # apply_newstruct.sh asks for
    text = (ck / 'services/dexjoco/tasks.py').read_text()
    spec = tasks.SPECS[a.task]
    robot = 'dual_arm' if spec.dual_arm else 'single_arm'
    # RAX's table holds the env's own cap; the agent-visible limit is that minus RAX's pre-roll (click_mouse: 30)
    assert f'"{a.task}": ("{robot}", {spec.cap + spec.preroll})' in text and 'IMPRINT wide layouts' in text, a.task
    assert (f'"{a.task}": {spec.preroll}' in text) == bool(spec.preroll), 'pre-roll of the table and of RAX differ'
    assert (ck / 'DexJoCo/configs/rand_obj' / f'{a.task}.yaml').is_file()
    record = {'root': str(root), 'task': a.task, 'regime': 'rand_obj', 'cap': tasks.SPECS[a.task].cap, 'arms': 2 if spec.dual_arm else 1,
              'sub_goals': list(tasks.SPECS[a.task].goals), 'arranged_after': tasks.SPECS[a.task].top,
              'checkout': str(ck), 'runtime': str(rt), 'source': str(a.source)}
    installed = (a.demos / a.task / 'manifest.json').is_file()
    if installed and a.no_demos:
        raise SystemExit(f'{a.task} has its experts installed at {a.demos / a.task}: prepare the root without --no-demos')
    if not installed and not a.no_demos:
        raise SystemExit(f'{a.task}: no rand_obj experts at {a.demos / a.task}. Install them (in the RAX checkout: scripts/setup_dexjoco_demos.py '
                         f'--gpu <gpu> --task {a.task}; it downloads from Hugging Face and replays in the simulator), or prepare a root for '
                         'a launch without demonstrations: --no-demos')
    if installed:
        record['demonstrations'] = install_demos(a.demos / a.task, rt / 'reference-demos/dexjoco' / a.task, a.task)
    else:
        record['demonstrations'] = no_demos(rt / 'reference-demos/dexjoco' / a.task, a.task, ck)
    out = subprocess.run([sys.executable, '-B', str(HERE / 'retarget.py'), '--source', str(a.harness_source),
                          '--dest', str(root / 'retargeted'), '--arms', '2' if spec.dual_arm else '1'],
                         check=True, capture_output=True, text=True).stdout
    record['practice_harness_copy'] = json.loads(out.strip().splitlines()[-1])
    record['harness_source'] = str(a.harness_source)
    (root / 'PREPARED.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record, indent=2))


if __name__ == '__main__':
    main()
