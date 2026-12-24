"""Install bimanual_microwave_serve into a PRIVATE RAX checkout; shared DexJoCo and the shared checkout stay read-only.

    python -B install.py /absolute/private/checkout [--source $LONG_DEXJOCO_SRC] [--cap N]

Writes, inside the checkout only:
- services/dexjoco/microwave_serve_scene/: the official scene file with the serving mark added (one site line after
  the official ``table_top`` site), next to symbolic links to every entry of the official ``xmls`` folder, so every
  include and asset path of the official text resolves as it does officially;
- services/dexjoco/microwave_serve_{config,env}.py and microwave_serve.py (task.py, env.py, registration.py);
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
SCENE = 'arena_arm_hand_microwave_cook.xml'
ANCHOR = '<site name="table_top" pos="0 0 0.92" size="0.002 0.002 0.002" rgba="0 0 0 0"/>'


def load_config(path=HERE / 'task.py'):
    spec = importlib.util.spec_from_file_location('microwave_serve_cfg', path)
    cfg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cfg)
    return cfg


def scene(cfg, xmls, dest):
    """The official scene text plus the mark. The table body sits at x -0.15, y 0 and its top at z 0.92 (official
    file); the site is given in that body's frame, so it follows the table height the official reset draws."""
    text = (xmls / SCENE).read_text()
    assert text.count(ANCHOR) == 1, 'official scene no longer has the table_top site this installer expects'
    assert '<body name="table" pos="-0.15 0 0">' in text
    x, y = cfg.MARK_XY[0] + 0.15, cfg.MARK_XY[1]
    mark = ('<site name="serve_mark_site" type="box" pos="%.4f %.4f 0.92" size="%.4f %.4f %.4f" rgba="%s"/>'
            % (x, y, cfg.MARK_HALF, cfg.MARK_HALF, cfg.MARK_HALF_THICKNESS, ' '.join(map(str, cfg.MARK_RGBA))))
    indent = text[text.rindex('\n', 0, text.index(ANCHOR)) + 1:text.index(ANCHOR)]
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for entry in sorted(xmls.iterdir()):
        (dest / entry.name).symlink_to(entry.resolve())
    (dest / 'arena_arm_hand_microwave_serve.xml').write_text(text.replace(ANCHOR, ANCHOR + '\n' + indent + mark))
    return mark


def generate(ck, source, cap=None):
    cfg = load_config()
    dest = ck / 'services/dexjoco'
    mark = scene(cfg, source / 'dexjoco/dexjoco/sim/envs/xmls', dest / 'microwave_serve_scene')
    text = (HERE / 'task.py').read_text()
    if cap is not None:
        text, n = re.subn(r'(?m)^STEP_CAP = \d+.*$', 'STEP_CAP = %d  # install.py --cap (feasibility)' % cap, text)
        text, m = re.subn(r'(?m)^assert STEP_CAP == .*$', '# (the cap rule is not checked under install.py --cap)', text)
        assert n == 1 and m == 1
    (dest / 'microwave_serve_config.py').write_text(text)
    shutil.copy2(HERE / 'env.py', dest / 'microwave_serve_env.py')
    shutil.copy2(HERE / 'registration.py', dest / 'microwave_serve.py')

    def patch(rel, old, new, marker):
        p = ck / rel
        s = p.read_text()
        if marker in s:
            return
        assert s.count(old) == 1, (rel, old)
        p.write_text(s.replace(old, new))

    hook = '    from services.dexjoco.microwave_serve import register_catalog as serve_catalog  # %s\n    serve_catalog(OFFICIAL_TASKS)\n'
    patch('services/dexjoco/tasks.py', 'def task_names():\n', 'def task_names():\n' + hook % 'MICROWAVE_SERVE catalog',
          'MICROWAVE_SERVE catalog')
    patch('services/dexjoco/tasks.py', '    name, regime = official_task(task)\n    robot_type, cap',
          hook % 'MICROWAVE_SERVE info' + '    name, regime = official_task(task)\n    robot_type, cap',
          'MICROWAVE_SERVE info')
    patch('services/dexjoco/tasks.py', '    import yaml\n',
          '    import yaml\n    from services.dexjoco.microwave_serve import config as serve_config  # MICROWAVE_SERVE config\n'
          '    if task == serve_config()["env_name"]:\n        return serve_config()\n', 'MICROWAVE_SERVE config')
    patch('services/dexjoco/tasks.py', '    if task in OFFICIAL_TASKS:\n',
          hook % 'MICROWAVE_SERVE resolve' + '    if task in OFFICIAL_TASKS:\n', 'MICROWAVE_SERVE resolve')
    for rel, anchor, indent in [
            ('services/dexjoco/session.py', '        from dexjoco_openpi_client.dexjoco_openpi_env import DexJoCoOpenPIEnv', '        '),
            ('services/dexjoco/checks.py', '    from dexjoco_openpi_client.dexjoco_openpi_env import DexJoCoOpenPIEnv', '    ')]:
        patch(rel, anchor, indent + 'from services.dexjoco.microwave_serve import register_env as serve_env  # MICROWAVE_SERVE env\n'
              + indent + 'serve_env()\n' + anchor, 'MICROWAVE_SERVE env')
    # Terminal-state context: the rendered goal of THIS task (the experts' last frames show the state after START).
    patch('services/dexjoco/demonstrations.py',
          '    demos = [keyframes(demo) for demo in cached_experts(cache_root, task)] if context_kind != "none" else []',
          '    from services.dexjoco.microwave_serve import TASK as SERVE_TASK, provision_goal as serve_goal  # MICROWAVE_SERVE goal\n'
          '    if task == SERVE_TASK and context_kind != "none":\n'
          '        return serve_goal(cache_root, target, context_kind)\n'
          '    demos = [keyframes(demo) for demo in cached_experts(cache_root, task)] if context_kind != "none" else []',
          'MICROWAVE_SERVE goal')
    # The expert episodes go through the unchanged generic path (cached_experts); only the goal image is added.
    patch('services/dexjoco/benchmark.py', 'def fetch_demonstration(demos_root, task, kind):\n',
          'def fetch_demonstration(demos_root, task, kind):\n'
          '    from services.dexjoco.microwave_serve import TASK as SERVE_TASK  # MICROWAVE_SERVE fetch\n'
          '    if task == SERVE_TASK and kind != "none" and not (Path(demos_root)/"dexjoco"/SERVE_TASK/"goal.jpg").is_file():\n'
          '        raise ValueError("Missing rendered microwave-serve goal")\n', 'MICROWAVE_SERVE fetch')
    patch('services/dexjoco/task_rules.py', '    return "\\n".join(lines)',
          '    from services.dexjoco.microwave_serve import TASK as SERVE_TASK, task_lines as serve_lines  # MICROWAVE_SERVE public wording\n'
          '    if task == SERVE_TASK:\n'
          '        lines = serve_lines(lines)\n'
          '    return "\\n".join(lines)', 'MICROWAVE_SERVE public wording')
    out = {'checkout': str(ck), 'task': cfg.TASK, 'stages': cfg.N_STAGES, 'cap': cap or cfg.STEP_CAP, 'mark_site': mark}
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
