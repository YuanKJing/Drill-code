"""Fresh PRIVATE checkout with bimanual_cook_pack installed; no learner/model call, nothing shared is written.

Same recipe as imprint/analysis/block_stack_pilot_2026-12-04/prepare.py: copy the pinned RAX checkout lineage without
its runtime, give it a private runtime whose Python environments are a read-only symbolic link, run install.py.
Then, for this task:
- ``retargeted/``: the private practice-harness copy (retarget_newstruct.py) when ``--harness-source`` is given;
- ``runtime/reference-demos/dexjoco/bimanual_cook_pack/``: the three official demonstrations of
  ``bimanual_microwave_cook`` in the form learners of that task were given (``--demos``: a task folder with
  manifest.json and experts/, state cropped to the 46 public values), every file checked against that manifest's
  sha256 and copied unchanged, with a manifest that names this task (services/dexjoco/demonstrations.py accepts an
  expert folder only under the task's own name) and records where the episodes come from; ``--goal`` copies the
  rendered goal image next to it.

    python -B prepare_checkout.py /private/root [--cap N] [--harness-source DIR/imprint] [--goal goal.jpg]
        ->   /private/root/{checkout,runtime[,retargeted]}, PREPARED.json
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Configure via LONG_* (or DRILL_RAX_DEXJOCO / DRILL_DEXJOCO_*) environment variables; see ../dexjoco_long/host_paths.py
SOURCE = Path(os.environ.get('LONG_SOURCE_CHECKOUT') or os.environ.get('DRILL_RAX_DEXJOCO') or (Path.home() / 'rax/rax-dexjoco'))
ENVS = Path(os.environ.get('LONG_ENVS') or os.environ.get('DRILL_DEXJOCO_ENVS') or (SOURCE / 'runtime/envs'))
DEMOS = Path(os.environ.get('LONG_MICROWAVE_DEMOS') or (Path(os.environ.get('DRILL_DEXJOCO_DEMOS') or (Path.home() / 'rax/runtime-dexjoco/reference-demos/dexjoco')) / 'bimanual_microwave_cook'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install_demos(source, target, task):
    """The official task's public expert episodes, unchanged, under the new task's name."""
    original = json.loads((source / 'manifest.json').read_text())
    assert original['schema'] == 'dexjoco_demos_v1' and len(original['experts']) == 3, original.get('experts')
    (target / 'experts').mkdir(parents=True)
    files = {}
    for name in original['experts']:
        src, dst = source / 'experts' / name, target / 'experts' / name
        listed = original['files'][name]
        present = {str(f.relative_to(src)) for f in src.rglob('*') if f.is_file()}
        assert present == set(listed), (name, sorted(present ^ set(listed)))     # nothing added (markers, sheets)
        assert all(sha(src / rel) == digest for rel, digest in listed.items()), name
        shutil.copytree(src, dst)
        files[name] = {str(f.relative_to(dst)): sha(f) for f in sorted(dst.rglob('*')) if f.is_file()}
        assert files[name] == listed
        for f in [dst, *dst.rglob('*')]:
            f.chmod(0o555 if f.is_dir() else 0o444)
    manifest = {k: original[k] for k in ('schema', 'regime', 'dataset', 'revision', 'base_camera', 'experts')}
    manifest.update(task=task, recorded_task=original['task'], candidates=[], files=files,
                    source_manifest_sha256=sha(source / 'manifest.json'),
                    note='The three official bimanual_microwave_cook expert episodes (public form: state[..., :46]), '
                         'byte for byte; each episode.json names the task it was recorded on. They end after START.')
    (target / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return {'experts': original['experts'], 'files': sum(len(v) for v in files.values()), 'source': str(source)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('root', type=Path)
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--cap', type=int)
    p.add_argument('--harness-source', type=Path, help='imprint tree with newstruct, harness, experience (branch ywang)')
    p.add_argument('--demos', type=Path, default=DEMOS)
    p.add_argument('--goal', type=Path)
    a = p.parse_args()
    root = a.root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    ck, rt = root / 'checkout', root / 'runtime'
    rt.mkdir()
    shutil.copytree(a.source, ck, symlinks=True,
                    ignore=shutil.ignore_patterns('runtime', '.git', '__pycache__', '*.pyc', 'learn-with-demo-structure-*'))
    (ck / 'runtime').symlink_to(rt)
    (rt / 'envs').symlink_to(ENVS)
    cmd = [sys.executable, '-B', str(HERE / 'install.py'), str(ck)] + (['--cap', str(a.cap)] if a.cap else [])
    installed = json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.splitlines()[-1])
    record = installed | {'runtime': str(rt), 'source': str(a.source)}
    public = rt / 'reference-demos/dexjoco' / installed['task']
    record['demonstrations'] = install_demos(a.demos, public, installed['task'])
    if a.goal:
        shutil.copy2(a.goal, public / 'goal.jpg')
        record['goal_sha256'] = sha(public / 'goal.jpg')
    if a.harness_source:
        out = subprocess.run([sys.executable, '-B', str(HERE / 'retarget_newstruct.py'), '--source', str(a.harness_source),
                              '--dest', str(root / 'retargeted')], check=True, capture_output=True, text=True).stdout
        record['practice_harness_copy'] = out.strip()
    record['task_files'] = {str(f.relative_to(ck)): sha(f) for f in sorted((ck / 'services/dexjoco').glob('cook_pack*'))
                            if f.is_file()}
    record['scene_sha256'] = sha(ck / 'services/dexjoco/cook_pack_scene/arena_arm_hand_cook_pack.xml')
    record['box_copy_sha256'] = sha(ck / 'services/dexjoco/cook_pack_scene/boxed_food_0_cook_pack.xml')
    (root / 'PREPARED.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record, indent=2))


if __name__ == '__main__':
    main()
