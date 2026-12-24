"""Operator-only test scaffolding: a PRIVATE copy of the practice harness that also serves bimanual_microwave_serve.

imprint/newstruct names its tasks literally (reset, rest test, scene truth, judge, step cap). This script copies
``<source>/newstruct``, ``<source>/harness`` and ``<source>/experience`` (a tree that has the six-block support, e.g.
``git -C /home/ywang/rax archive ywang imprint/newstruct imprint/harness imprint/experience | tar -x -C <dir>``) to
``<dest>/imprint`` and ADDS the new task in the copy only (every other task keeps its code):

- wherever the harness treats ``bimanual_microwave_cook`` by scene (seed-only official reset draw, a fresh
  environment per episode, the food and the door as the task objects, the rest test with door and START button),
  the new task is treated the same;
- wherever it treats ``bimanual_block_stack6`` as a custom task with an operator-judged progress (registration from
  the private checkout, step cap from the task configuration, restored episode clock, judged segments that run to
  their end, ``after_layers``), the new task is treated the same, with ``after_stages`` / ``stages`` as its words;
- the stage record is latched in the environment, so a stored scene carries it (``serve_progress``, next to
  ``door_angle``) and the operator's restore puts it back; it is not counted as a moved object.
Each rewrite asserts the number of places it expects, and nothing is written unless all match. A launch needs the
task added to newstruct itself (and to the skill builder and launchers); that is not done here.

    python3 -B retarget_newstruct.py --source /private/src/imprint --dest /private/retargeted
"""
import argparse
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
COOK, STACK, SERVE = 'bimanual_microwave_cook', 'bimanual_block_stack6', 'bimanual_microwave_serve'
BOTH = '("%s", "%s")' % (STACK, SERVE)
SCENE = '("%s", "%s")' % (COOK, SERVE)
# file -> [(old, new, expected count)]
EDITS = {
    'caps.py': [
        ('    if task == "%s":\n        return 1100\n' % COOK,
         '    if task == "%s":\n        return 1100\n'
         '    if task == "%s":\n'
         '        spec = importlib.util.spec_from_file_location("microwave_serve_cap", Path(__import__("os").environ["NEWSTRUCT_RAX"]) / "services/dexjoco/microwave_serve_config.py")\n'
         '        config = importlib.util.module_from_spec(spec)\n'
         '        spec.loader.exec_module(config)\n'
         '        return config.STEP_CAP\n' % (COOK, SERVE), 1)],
    'sim.py': [
        ('    "%s": ("%s", "panda_bimanual_microwave_cook_env"),\n' % (COOK, COOK),
         '    "%s": ("%s", "panda_bimanual_microwave_cook_env"),\n'
         '    "%s": ("%s", "services.dexjoco.microwave_serve_env"),\n' % (COOK, COOK, SERVE, SERVE), 1),
        ('        self._envmod = importlib.import_module(',
         '        if task == "%s":\n'
         '            import sys\n'
         '            if str(RAX) not in sys.path:sys.path.insert(0,str(RAX))\n'
         '            from services.dexjoco.microwave_serve import register_env as serve_env\n'
         '            serve_env()\n'
         '        self._envmod = importlib.import_module(' % SERVE, 1),
        ('            cfg=config()\n        else:\n',
         '            cfg=config()\n'
         '        elif task == "%s":\n'
         '            from services.dexjoco.microwave_serve import config as serve_config\n'
         '            cfg=serve_config()\n        else:\n' % SERVE, 1),
        ('"%s", "%s")' % (COOK, STACK), '"%s", "%s", "%s")' % (COOK, STACK, SERVE), 4),
        ('self.env_name == "%s"' % COOK, 'self.env_name in ' + SCENE, 1)],
    'bridge/ctx_shim.py': [('"%s", "%s")' % (COOK, STACK), '"%s", "%s", "%s")' % (COOK, STACK, SERVE), 1)],
    'practice.py': [('sim.env_name == "%s"' % COOK, 'sim.env_name in ' + SCENE, 2)],
    'judge.py': [
        ('or task == "%s"\n' % STACK, 'or task in %s\n' % BOTH, 1),
        ("(*START, '%s')" % STACK, "(*START, '%s', '%s')" % (STACK, SERVE), 1),
        ('    return 6 if task == "%s" else ' % STACK,
         '    return 6 if task == "%s" else 8 if task == "%s" else ' % (STACK, SERVE), 1),
        ('    if getattr(sim, "env_name", None) == "%s":\n' % STACK,
         '    if getattr(sim, "env_name", None) == "%s":\n'
         '        from .serve_judge import truth as serve_truth\n'
         '        return serve_truth(sim, rest)\n'
         '    if getattr(sim, "env_name", None) == "%s":\n' % (SERVE, STACK), 1),
        ('    if task == "%s":\n        return tr["layers"]\n' % STACK,
         '    if task == "%s":\n        return tr["layers"]\n'
         '    if task == "%s":\n        return tr["stages"]\n' % (STACK, SERVE), 1),
        ('    key = "after_layers" if task == "%s" else "after_move"\n' % STACK,
         '    key = "after_layers" if task == "%s" else "after_stages" if task == "%s" else "after_move"\n'
         % (STACK, SERVE), 1)],
    'd3.py': [('if self.task == "%s":' % STACK, 'if self.task in %s:' % BOTH, 2)],
    'realmode.py': [
        ('"%s": 2}' % COOK, '"%s": 2, "%s": 2}' % (COOK, SERVE), 1),
        ('"%s", "%s")' % (COOK, STACK), '"%s", "%s", "%s")' % (COOK, STACK, SERVE), 3),
        ('    if sim.env_name == "%s":\n        out["door_angle"] = [float(d.joint("microjoint").qpos[0])]\n' % COOK,
         '    if sim.env_name in %s:\n        out["door_angle"] = [float(d.joint("microjoint").qpos[0])]\n'
         '    if sim.env_name == "%s":\n        out["serve_progress"] = [float(sim.raw._serve_progress)]\n'
         % (SCENE, SERVE), 1),
        ('    if sim.env_name == "%s" and "door_angle" in objects:\n'
         '        d.joint("microjoint").qpos[0] = float(objects["door_angle"][0])\n'
         '        d.joint("microjoint").qvel[0] = 0.0\n' % COOK,
         '    if sim.env_name in %s and "door_angle" in objects:\n'
         '        d.joint("microjoint").qpos[0] = float(objects["door_angle"][0])\n'
         '        d.joint("microjoint").qvel[0] = 0.0\n'
         '    if sim.env_name == "%s" and "serve_progress" in objects:\n'
         '        raw._serve_progress = int(round(float(objects["serve_progress"][0])))\n'
         '        raw._serve_cooked = raw._serve_progress >= 4\n'
         '        raw._serve_hold = 0\n' % (SCENE, SERVE), 1),
        ('    if sim.env_name == "%s":\n        joint = raw._model.joint("hot_dog_free")\n' % COOK,
         '    if sim.env_name in %s:\n        joint = raw._model.joint("hot_dog_free")\n' % SCENE, 1),
        ('    if ctx.task == "%s":\n        sim.raw.env_step = steps0\n' % STACK,
         '    if ctx.task in %s:\n        sim.raw.env_step = steps0\n' % BOTH, 1),
        ('d3["task"] == "%s")))' % STACK, 'd3["task"] in %s)))' % BOTH, 1),
        ('for n in placed if n != "hanoi_base")', 'for n in placed if n not in ("hanoi_base", "serve_progress"))', 1),
        ('                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"\n'
         '        return info\n',
         '                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"\n'
         '            if self.svc.task == "%s":\n'
         '                info["judgement"] = ("Segment rollouts run to their end with own checks as evidence. "\n'
         '                                     "Declare after_stages: k at each rest boundary. The operator counts the "\n'
         '                                     "task\'s stages done in order since the start of the episode; ok requires "\n'
         '                                     "reaching the target, the food and the door static, hands clear, and a "\n'
         '                                     "completed error-free segment. Whole/native/formal runs retain normal gates.")\n'
         '                info["stages"] = info.pop("moves")\n'
         '                info["budget_rule"] = info["budget_rule"].replace("tune sample", "practice trial")\n'
         '                info["layouts"] = ("Named by id L<seed>-<k>; registered seeded layouts of the task\'s own "\n'
         '                                   "reset, no extra placement noise on reset or restore.")\n'
         '                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"\n'
         '        return info\n' % SERVE, 1)],
}
# Occurrences of the two literal task names in the source the edits were written against (branch ywang, 0851104).
NAMES = {'caps.py': (1, 1), 'sim.py': (8, 10), 'bridge/ctx_shim.py': (1, 1), 'practice.py': (2, 1), 'judge.py': (0, 7),
         'd3.py': (0, 2), 'realmode.py': (7, 8)}
IGNORED = ('autodrill.py', 'autodrill_race.py', 'autolabel.py', 'autotune.py')  # not used by this folder's tests


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--dest', type=Path, required=True)
    a = p.parse_args()
    dest = a.dest.resolve()
    if any((d / '.git').exists() for d in [dest, *dest.parents]):
        raise SystemExit('Refuse a destination inside a git tree')
    texts = {}
    for f in sorted((a.source / 'newstruct').rglob('*.py')):  # every rewrite is checked before anything is written
        rel = str(f.relative_to(a.source / 'newstruct'))
        s = f.read_text()
        if rel not in IGNORED:
            assert (s.count(COOK), s.count(STACK)) == NAMES.get(rel, (0, 0)), (rel, 'task names', s.count(COOK), s.count(STACK))
        for old, new, count in EDITS.get(rel, []):
            assert s.count(old) == count, (rel, old, s.count(old))
            s = s.replace(old, new)
        texts[rel] = s
    out = dest / 'imprint'
    out.mkdir(parents=True, exist_ok=False)
    for part in ('newstruct', 'harness', 'experience'):
        shutil.copytree(a.source / part, out / part, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for rel, text in texts.items():
        (out / 'newstruct' / rel).write_text(text)
    shutil.copy2(HERE / 'serve_judge.py', out / 'newstruct/serve_judge.py')
    print({'dest': str(out), 'task': SERVE, 'files_rewritten': len(EDITS), 'rewrites': sum(c for v in EDITS.values() for _, _, c in v)})


if __name__ == '__main__':
    main()
