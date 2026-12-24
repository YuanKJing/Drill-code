"""Install bimanual_cook_deliver into a PRIVATE RAX checkout; shared DexJoCo and the shared checkout stay read-only.
(../../cook_pack/install.py with this task's names and patch markers; both tasks can be installed in one checkout.)

    python -B install.py /absolute/private/checkout [--source $LONG_DEXJOCO_SRC] [--cap N]

Writes, inside the checkout only:
- services/dexjoco/cook_deliver_scene/: this task's scene file (scene.py: the official microwave scene text with the
  basket, the side table and the moved ego camera) next to symbolic links to every entry of the
  official ``xmls`` folder, so every include and asset path resolves as it does officially;
- services/dexjoco/cook_deliver_{config,env}.py and cook_deliver.py (task.py, env.py, registration.py);
- task-scoped hooks in services/dexjoco/{tasks,session,checks,demonstrations,benchmark,task_rules}.py, each behind a
  marker comment and each refusing an unexpected source anchor.
``--cap`` rewrites the line ``STEP_CAP = ...`` of the installed configuration and drops the check of the cap rule
(feasibility runs with no cap in the way); without it the installed configuration is task.py byte for byte.
"""
import argparse
import importlib.util
import json
import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = Path(__import__('os').environ.get('DRILL_RAX_DEXJOCO') or (Path.home() / 'rax/rax-dexjoco'))
import sys
sys.path.insert(0, str(HERE))


def load_config(path=HERE / 'task.py'):
    spec = importlib.util.spec_from_file_location('cook_deliver_cfg', path)
    cfg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cfg)
    return cfg


def generate(ck, source, cap=None):
    cfg = load_config()
    dest = ck / 'services/dexjoco'
    spec = importlib.util.spec_from_file_location('cook_deliver_scene_builder', HERE / 'scene.py')
    scene_builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scene_builder)
    scene_file = scene_builder.build(dest / 'cook_deliver_scene', source / 'dexjoco/dexjoco/sim/envs/xmls')
    text = (HERE / 'task.py').read_text()
    if cap is not None:
        text, n = re.subn(r'(?m)^STEP_CAP = \d+.*$', 'STEP_CAP = %d  # install.py --cap (feasibility)' % cap, text)
        text, m = re.subn(r'(?m)^assert STEP_CAP == .*$', '# (the cap rule is not checked under install.py --cap)', text)
        assert n == 1 and m == 1
    (dest / 'cook_deliver_config.py').write_text(text)
    shutil.copy2(HERE / 'env.py', dest / 'cook_deliver_env.py')
    shutil.copy2(HERE / 'registration.py', dest / 'cook_deliver.py')

    def patch(rel, old, new, marker):
        p = ck / rel
        s = p.read_text()
        if marker in s:
            return
        assert s.count(old) == 1, (rel, old)
        p.write_text(s.replace(old, new))

    hook = '    from services.dexjoco.cook_deliver import register_catalog as pack_catalog  # %s\n    pack_catalog(OFFICIAL_TASKS)\n'
    patch('services/dexjoco/tasks.py', 'def task_names():\n', 'def task_names():\n' + hook % 'COOK_DELIVER catalog',
          'COOK_DELIVER catalog')
    patch('services/dexjoco/tasks.py', '    name, regime = official_task(task)\n    robot_type, cap',
          hook % 'COOK_DELIVER info' + '    name, regime = official_task(task)\n    robot_type, cap',
          'COOK_DELIVER info')
    patch('services/dexjoco/tasks.py', '    import yaml\n',
          '    import yaml\n    from services.dexjoco.cook_deliver import config as pack_config  # COOK_DELIVER config\n'
          '    if task == pack_config()["env_name"]:\n        return pack_config()\n', 'COOK_DELIVER config')
    patch('services/dexjoco/tasks.py', '    if task in OFFICIAL_TASKS:\n',
          hook % 'COOK_DELIVER resolve' + '    if task in OFFICIAL_TASKS:\n', 'COOK_DELIVER resolve')
    for rel, anchor, indent in [
            ('services/dexjoco/session.py', '        from dexjoco_openpi_client.dexjoco_openpi_env import DexJoCoOpenPIEnv', '        '),
            ('services/dexjoco/checks.py', '    from dexjoco_openpi_client.dexjoco_openpi_env import DexJoCoOpenPIEnv', '    ')]:
        patch(rel, anchor, indent + 'from services.dexjoco.cook_deliver import register_env as pack_env  # COOK_DELIVER env\n'
              + indent + 'pack_env()\n' + anchor, 'COOK_DELIVER env')
    # Terminal-state context: the rendered goal of THIS task (the experts' last frames show the state after START).
    patch('services/dexjoco/demonstrations.py',
          '    demos = [keyframes(demo) for demo in cached_experts(cache_root, task)] if context_kind != "none" else []',
          '    from services.dexjoco.cook_deliver import TASK as PACK_TASK_NAME, provision_goal as pack_goal  # COOK_DELIVER goal\n'
          '    if task == PACK_TASK_NAME and context_kind != "none":\n'
          '        return pack_goal(cache_root, target, context_kind)\n'
          '    demos = [keyframes(demo) for demo in cached_experts(cache_root, task)] if context_kind != "none" else []',
          'COOK_DELIVER goal')
    # The expert episodes go through the unchanged generic path (cached_experts); only the goal image is added.
    patch('services/dexjoco/benchmark.py', 'def fetch_demonstration(demos_root, task, kind):\n',
          'def fetch_demonstration(demos_root, task, kind):\n'
          '    from services.dexjoco.cook_deliver import TASK as PACK_TASK_NAME  # COOK_DELIVER fetch\n'
          '    if task == PACK_TASK_NAME and kind != "none" and not (Path(demos_root)/"dexjoco"/PACK_TASK_NAME/"goal.jpg").is_file():\n'
          '        raise ValueError("Missing rendered cook-and-deliver goal")\n', 'COOK_DELIVER fetch')
    patch('services/dexjoco/task_rules.py', '    return "\\n".join(lines)',
          '    from services.dexjoco.cook_deliver import TASK as PACK_TASK_NAME, task_lines as pack_lines  # COOK_DELIVER public wording\n'
          '    if task == PACK_TASK_NAME:\n'
          '        lines = pack_lines(lines)\n'
          '    return "\\n".join(lines)', 'COOK_DELIVER public wording')
    out = {'checkout': str(ck), 'task': cfg.TASK, 'stages': cfg.N_STAGES, 'cap': cap or cfg.STEP_CAP, 'scene': str(scene_file)}
    print(json.dumps(out))
    return out


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('checkout', type=Path)
    p.add_argument('--source', type=Path, default=Path(__import__('os').environ.get('LONG_DEXJOCO_SRC') or __import__('os').environ.get('DRILL_DEXJOCO_SRC') or (Path.home() / 'rax/DexJoCo')))
    p.add_argument('--cap', type=int)
    a = p.parse_args()
    if a.checkout.resolve() == SHARED.resolve() or (a.checkout / '.git').exists():
        raise SystemExit('Refuse the shared checkout or a git working tree')
    generate(a.checkout.resolve(), a.source.resolve(), a.cap)
