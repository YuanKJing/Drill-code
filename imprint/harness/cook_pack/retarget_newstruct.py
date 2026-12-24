"""Operator-only: a PRIVATE copy of the practice harness that also serves bimanual_cook_pack.

imprint/newstruct names its tasks literally (reset, rest test, scene truth, judge, step cap). This script copies
``<source>/newstruct``, ``<source>/harness`` and ``<source>/experience`` (a tree that has the six-block support, e.g.
``git -C /home/ywang/rax archive ywang imprint/newstruct imprint/harness imprint/experience | tar -x -C <dir>``) to
``<dest>/imprint`` and ADDS the new task in the copy only (every other task keeps its code). The pattern and most
rewrites are ../microwave_serve/retarget_newstruct.py's:

- wherever the harness treats ``bimanual_microwave_cook`` by scene (seed-only official reset draw, a fresh
  environment per episode, the hot dog and the door as task objects, the rest test with door and START button), the
  new task is treated the same, and the boxed food, the basket and the basket's handle hinge are added: free bodies
  in the stored scene and in the rest test, the handle angle next to the door angle, a hand on the handle and a
  turning handle as reasons for "not at rest";
- wherever it treats ``bimanual_block_stack6`` as a custom task with an operator-judged progress (registration from
  the private checkout, step cap from the task configuration, restored episode clock, judged segments that run to
  their end, ``after_layers``), the new task is treated the same, with ``after_stages`` / ``stages`` as its words;
- the stage record is latched in the environment, so a stored scene carries it (``pack_progress``) and the operator's
  restore puts it back; it is not counted as a moved object.
Each rewrite asserts the number of places it expects, and nothing is written unless all match.

    python3 -B retarget_newstruct.py --source /private/src/imprint --dest /private/retargeted
"""
import argparse
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
COOK, STACK, PACK = 'bimanual_microwave_cook', 'bimanual_block_stack6', 'bimanual_cook_pack'
BOTH = '("%s", "%s")' % (STACK, PACK)
SCENE = '("%s", "%s")' % (COOK, PACK)
# file -> [(old, new, expected count)]
EDITS = {
    'caps.py': [
        ('    if task == "%s":\n        return 1100\n' % COOK,
         '    if task == "%s":\n        return 1100\n'
         '    if task == "%s":\n'
         '        spec = importlib.util.spec_from_file_location("cook_pack_cap", Path(__import__("os").environ["NEWSTRUCT_RAX"]) / "services/dexjoco/cook_pack_config.py")\n'
         '        config = importlib.util.module_from_spec(spec)\n'
         '        spec.loader.exec_module(config)\n'
         '        return config.STEP_CAP\n' % (COOK, PACK), 1)],
    'sim.py': [
        ('    "%s": ("%s", "panda_bimanual_microwave_cook_env"),\n' % (COOK, COOK),
         '    "%s": ("%s", "panda_bimanual_microwave_cook_env"),\n'
         '    "%s": ("%s", "services.dexjoco.cook_pack_env"),\n' % (COOK, COOK, PACK, PACK), 1),
        ('        self._envmod = importlib.import_module(',
         '        if task == "%s":\n'
         '            import sys\n'
         '            if str(RAX) not in sys.path:sys.path.insert(0,str(RAX))\n'
         '            from services.dexjoco.cook_pack import register_env as pack_env\n'
         '            pack_env()\n'
         '        self._envmod = importlib.import_module(' % PACK, 1),
        ('            cfg=config()\n        else:\n',
         '            cfg=config()\n'
         '        elif task == "%s":\n'
         '            from services.dexjoco.cook_pack import config as pack_config\n'
         '            cfg=pack_config()\n        else:\n' % PACK, 1),
        ('"%s", "%s")' % (COOK, STACK), '"%s", "%s", "%s")' % (COOK, STACK, PACK), 4),
        ('        if self.env_name == "%s":\n            return {"hot_dog": pose("hot_dog"), "door_angle": float(d.joint("microjoint").qpos[0])}\n' % COOK,
         '        if self.env_name == "%s":\n'
         '            return {"hot_dog": pose("hot_dog"), "door_angle": float(d.joint("microjoint").qpos[0]),\n'
         '                    "boxed_food": pose("boxed_food_0"), "basket": pose("bucket"),\n'
         '                    "handle_angle": float(d.joint("bucket_joint_0").qpos[0])}\n'
         '        if self.env_name == "%s":\n            return {"hot_dog": pose("hot_dog"), "door_angle": float(d.joint("microjoint").qpos[0])}\n' % (PACK, COOK), 1)],
    'bridge/ctx_shim.py': [('"%s", "%s")' % (COOK, STACK), '"%s", "%s", "%s")' % (COOK, STACK, PACK), 1)],
    'practice.py': [
        ('sim.env_name == "%s"' % COOK, 'sim.env_name in ' + SCENE, 2),
        ('                if ancestor == door:\n                    self.contact_bodies[body] = "door"\n',
         '                if ancestor == door:\n                    self.contact_bodies[body] = "door"\n'
         '            if sim.env_name == "%s":\n'
         '                self.objects["boxed_food"] = (int(m.body("boxed_food_0").id), int(m.joint("boxed_food_0_freejoint").dofadr[0]))\n'
         '                self.objects["basket"] = (int(m.body("bucket").id), int(m.joint("bucket_root").dofadr[0]))\n'
         '                self.contact_bodies[int(m.body("bucket_link_0").id)] = "basket handle"\n'
         '                self.handle_dof = int(m.joint("bucket_joint_0").dofadr[0])\n' % PACK, 1),
        ('                        why.append("button is touched by a hand")\n',
         '                        why.append("button is touched by a hand")\n'
         '            if sim.env_name == "%s" and abs(float(d.qvel[self.handle_dof])) >= REST_ANG:\n'
         '                why.append("basket handle is turning (%%.2f rad/s)" %% abs(float(d.qvel[self.handle_dof])))\n' % PACK, 1)],
    'judge.py': [
        ('or task == "%s"\n' % STACK, 'or task in %s\n' % BOTH, 1),
        ("(*START, '%s')" % STACK, "(*START, '%s', '%s')" % (STACK, PACK), 1),
        ('    return 6 if task == "%s" else ' % STACK,
         '    return 6 if task in ("%s", "%s") else ' % (STACK, PACK), 1),
        ('    if getattr(sim, "env_name", None) == "%s":\n' % STACK,
         '    if getattr(sim, "env_name", None) == "%s":\n'
         '        from .pack_judge import truth as pack_truth\n'
         '        return pack_truth(sim, rest)\n'
         '    if getattr(sim, "env_name", None) == "%s":\n' % (PACK, STACK), 1),
        ('    if task == "%s":\n        return tr["layers"]\n' % STACK,
         '    if task == "%s":\n        return tr["layers"]\n'
         '    if task == "%s":\n        return tr["stages"]\n' % (STACK, PACK), 1),
        ('    key = "after_layers" if task == "%s" else "after_move"\n' % STACK,
         '    key = "after_layers" if task == "%s" else "after_stages" if task == "%s" else "after_move"\n'
         % (STACK, PACK), 1)],
    'd3.py': [('if self.task == "%s":' % STACK, 'if self.task in %s:' % BOTH, 2)],
    'realmode.py': [
        ('"%s": 2}' % COOK, '"%s": 2, "%s": 5}' % (COOK, PACK), 1),   # hot dog, box, basket, door, handle
        ('"%s", "%s")' % (COOK, STACK), '"%s", "%s", "%s")' % (COOK, STACK, PACK), 3),
        ('    if sim.env_name == "%s":\n        out["door_angle"] = [float(d.joint("microjoint").qpos[0])]\n' % COOK,
         '    if sim.env_name in %s:\n        out["door_angle"] = [float(d.joint("microjoint").qpos[0])]\n'
         '    if sim.env_name == "%s":\n        out["pack_progress"] = [float(sim.raw._progress)]\n'
         '        out["handle_angle"] = [float(d.joint("bucket_joint_0").qpos[0])]\n'
         % (SCENE, PACK), 1),
        ('    if sim.env_name == "%s" and "door_angle" in objects:\n'
         '        d.joint("microjoint").qpos[0] = float(objects["door_angle"][0])\n'
         '        d.joint("microjoint").qvel[0] = 0.0\n' % COOK,
         '    if sim.env_name in %s and "door_angle" in objects:\n'
         '        d.joint("microjoint").qpos[0] = float(objects["door_angle"][0])\n'
         '        d.joint("microjoint").qvel[0] = 0.0\n'
         '    if sim.env_name == "%s" and "pack_progress" in objects:\n'
         '        raw._progress = int(round(float(objects["pack_progress"][0])))\n'
         '    if sim.env_name == "%s" and "handle_angle" in objects:\n'
         '        d.joint("bucket_joint_0").qpos[0] = float(objects["handle_angle"][0])\n'
         '        d.joint("bucket_joint_0").qvel[0] = 0.0\n' % (SCENE, PACK, PACK), 1),
        ('    if sim.env_name == "%s":\n        joint = raw._model.joint("hot_dog_free")\n' % COOK,
         '    if sim.env_name == "%s":\n'
         '        m = raw._model\n'
         '        return {n: (int(m.joint(j).qposadr[0]), int(m.joint(j).dofadr[0])) for n, j in\n'
         '                (("hot_dog", "hot_dog_free"), ("boxed_food", "boxed_food_0_freejoint"), ("basket", "bucket_root"))}\n'
         '    if sim.env_name == "%s":\n        joint = raw._model.joint("hot_dog_free")\n' % (PACK, COOK), 1),
        ('    if ctx.task == "%s":\n        sim.raw.env_step = steps0\n' % STACK,
         '    if ctx.task in %s:\n        sim.raw.env_step = steps0\n' % BOTH, 1),
        ('d3["task"] == "%s")))' % STACK, 'd3["task"] in %s)))' % BOTH, 1),
        ('for n in placed if n != "hanoi_base")', 'for n in placed if n not in ("hanoi_base", "pack_progress"))', 1),
        ('                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"\n'
         '        return info\n',
         '                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"\n'
         '            if self.svc.task == "%s":\n'
         '                info["judgement"] = ("Segment rollouts run to their end with own checks as evidence. "\n'
         '                                     "Declare after_stages: k at each rest boundary. The operator counts the "\n'
         '                                     "task\'s sub-goals done in order since the start of the episode; ok requires "\n'
         '                                     "reaching the target, the hot dog, the boxed food, the basket, its handle and "\n'
         '                                     "the door static, hands clear, and a completed error-free segment (at the "\n'
         '                                     "last sub-goal the episode ends with the handle in the hand: reaching it is "\n'
         '                                     "enough). Whole/native/formal runs retain normal gates.")\n'
         '                info["stages"] = info.pop("moves")\n'
         '                info["budget_rule"] = info["budget_rule"].replace("tune sample", "practice trial")\n'
         '                info["layouts"] = ("Named by id L<seed>-<k>; registered seeded layouts of the task\'s own "\n'
         '                                   "reset, no extra placement noise on reset or restore.")\n'
         '                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"\n'
         '        return info\n' % PACK, 1)],
}
# ---------------------------------------------------------------------------- harness/newstruct (skill builder, launcher)
# The launch path: launch_newstruct.sh -> apply_newstruct.sh -> patch_checkout.py + build_skill.py. The new task takes
# the stacking task's route (a custom task in a private checkout, d3 with the manual-general32-v1 guidance, no
# demonstration copies inside the skill) with two differences: RAX mounts the three official microwave expert
# episodes (--expert-demonstrations 3, sub-goals 1-4 only), and the words are after_stages / sub-goals.
PACK_TEXT = ('\n## Task distribution\n\nThis custom task has {cap} control steps. Resets use the task\'s seeded distribution: the official '
             'microwave task\'s table height and hot dog placement, plus this task\'s own placement of the basket and the boxed food, '
             'with no appearance randomization or extra restore noise. Three expert demonstrations of sub-goals 1 to 4 are mounted '
             'at `runtime/experts` (recorded on the official microwave task, without the side table, the basket and the boxed '
             'food, and with the head camera at another position); there is no demonstration of sub-goals 5 and 6.\n')
HARNESS_EDITS = {
    'build_skill.py': [
        ('SOURCE_TASK = {"%s": None, ' % STACK, 'SOURCE_TASK = {"%s": None, "%s": None, ' % (STACK, PACK), 1),
        ('            "bimanual_hanoi7_wide", "%s")' % STACK, '            "bimanual_hanoi7_wide", "%s", "%s")' % (STACK, PACK), 1),
        ('    return 0 if task == "%s" and variant == "d3" else N_DEMOS[variant]' % STACK,
         '    return 0 if task in %s and variant == "d3" else N_DEMOS[variant]' % BOTH, 1),
        ('    if task == "%s":\n        return 1100\n' % COOK,
         '    if task == "%s":\n        return 1100\n'
         '    if task == "%s":\n        return int(_load(imprint / "harness/cook_pack/task.py", "build_pack_config").STEP_CAP)\n' % (COOK, PACK), 1),
        ('"%s", "%s")' % (COOK, STACK), '"%s", "%s", "%s")' % (COOK, STACK, PACK), 4),
        ('("D3_STACK_BLOCKS.md" if task == "%s" else "D3_BLOCKS.md")' % STACK,
         '("D3_STACK_BLOCKS.md" if task == "%s" else "D3_PACK_BLOCKS.md" if task == "%s" else "D3_BLOCKS.md")' % (STACK, PACK), 1),
        ('        text = text.replace("after_move", "after_layers").replace("task\'s moves", "task\'s layers")\n',
         '        text = text.replace("after_move", "after_layers").replace("task\'s moves", "task\'s layers")\n'
         '    if task == "%s" and variant == "d3":\n'
         '        text = text.replace("after_move", "after_stages").replace("task\'s moves", "task\'s sub-goals")\n' % PACK, 1),
        ('assert ("after_layers" if task == "%s" else "after_move") in out' % STACK,
         'assert ("after_layers" if task == "%s" else "after_stages" if task == "%s" else "after_move") in out' % (STACK, PACK), 1),
        ('not (task == "%s" and variant in ("d1r", "d3") and retry_guidance == "manual-general32-v1")' % STACK,
         'not (task in %s and variant in ("d1r", "d3") and retry_guidance == "manual-general32-v1")' % BOTH, 1),
        ('        if task == "%s" and variant in ("d1r", "d3"):\n            text = "> **Manual exploration is enabled.**' % STACK,
         '        if task in %s and variant in ("d1r", "d3"):\n            text = "> **Manual exploration is enabled.**' % BOTH, 1),
        ('            if task == "%s":\n                text = text.replace("The operator sets a layout up with placement error, so repeating a\\n  layout gives a similar scene, not the same one.", "A repeated seed repeats the initial layout, without extra placement noise.")\n' % STACK,
         '            if task == "%s":\n'
         '                text = text.replace("The operator sets a layout up with placement error, so repeating a\\n  layout gives a similar scene, not the same one.", "A repeated seed repeats the initial layout, without extra placement noise.")\n'
         '                text = text.replace("official original distribution", "registered distribution").replace("official seeded distribution", "registered seeded distribution")\n'
         '                text += %r.format(cap=cap)\n'
         '                old = "This session has no\\ndemonstrations: you have only the task text (`TASK.md`) and the goal images it names."\n'
         '                assert text.count(old) == 1, "the no-demonstration sentence of the skill changed"\n'
         '                text = text.replace(old, "This session has expert\\ndemonstrations of the task\'s first four sub-goals only (`runtime/experts`; see `TASK.md`) and none of the last two; besides them you have the task text (`TASK.md`) and the goal image it names.")\n'
         '            elif task == "%s":\n                text = text.replace("The operator sets a layout up with placement error, so repeating a\\n  layout gives a similar scene, not the same one.", "A repeated seed repeats the initial layout, without extra placement noise.")\n' % (PACK, PACK_TEXT, STACK), 1),
        ('    if task == "%s":\n        if variant == "d3":\n            text = text.replace("Its necessary-state gates supersede' % STACK,
         '    if task in %s:\n        if variant == "d3":\n            text = text.replace("Its necessary-state gates supersede' % BOTH, 1),
        # the stacking task's "there are no demonstrations" rewrites of GENERAL_PRACTICE.md and experience/USE_DEMOS.md stay its own
        ('        general = out / "GENERAL_PRACTICE.md"\n        if general.exists():\n',
         '        general = out / "GENERAL_PRACTICE.md"\n        if general.exists() and task == "%s":\n' % STACK, 1),
        ('        demo_doc = out / "experience/USE_DEMOS.md"\n        if demo_doc.exists():\n',
         '        demo_doc = out / "experience/USE_DEMOS.md"\n'
         '        if demo_doc.exists() and task == "%s":\n'
         '            demo_doc.write_text(demo_doc.read_text().replace("# How to use demonstrations", "# How to use demonstrations\\n\\nThis session provides three expert demonstrations of the task\'s first four sub-goals only (`runtime/experts`; recorded on the official microwave task, from another camera position) and none of the last two. Do not invent one or extract actions from the goal image; keep demo-derived lessons for sub-goals 5 and 6 empty."))\n'
         '        elif demo_doc.exists():\n' % PACK, 1),
        ('"step limit can still end execution. The operator judges ordered layers, static objects and hands clear.\\n\\n" + g',
         '"step limit can still end execution. The operator judges " + ("the task\'s sub-goals done in order" if task == "%s" else "ordered layers") + ", static objects and hands clear.\\n\\n" + g' % PACK, 1)],
    'apply_newstruct.sh': [
        ('bimanual_microwave_cook|bimanual_block_stack6) ;;', 'bimanual_microwave_cook|bimanual_block_stack6|bimanual_cook_pack) ;;', 1),
        ('test -d "$EXP" || { echo "no experts dir at $EXP"; exit 1; }\n',
         'if [ "$TASK" = bimanual_cook_pack ]; then\n'
         '  [ "$VAR" = d3 ] || { echo "cook-and-pack task: judged d3 only"; exit 1; }\n'
         '  test -f "$CHECKOUT/services/dexjoco/cook_pack_env.py" && test -f "$(dirname "$EXP")/goal.jpg" || { echo "install the cook-and-pack task and its goal image first"; exit 1; }\n'
         'fi\n'
         'test -d "$EXP" || { echo "no experts dir at $EXP"; exit 1; }\n', 1)],
    'patch_checkout.py': [
        ('            + f"    SkillRule(\'learn-with-demo-structure-{variant}\', lambda s: not (not s.expert_demonstrations\\n"\n'
         '            + f"                                                            and _imprint_task_marker(s, \'NEWSTRUCT_{v}\'))),\\n")',
         '            + f"    SkillRule(\'learn-with-demo-structure-{variant}\', lambda s: not (s.expert_demonstrations in {(0, 3) if variant == \'d3\' else (0,)}\\n"\n'
         '            + f"                                                            and _imprint_task_marker(s, \'NEWSTRUCT_{v}\'))),\\n")', 1)],
    'launch_newstruct.sh': [
        ('[ "$TASK" != bimanual_block_stack6 ] || DEMOS=0   # This custom task has zero experts, including its d3 variant.\n',
         '[ "$TASK" != bimanual_block_stack6 ] || DEMOS=0   # This custom task has zero experts, including its d3 variant.\n'
         'EXPERTS=0\n'
         '# Cook and pack: no demonstration copies in the skill; RAX mounts the three official microwave experts (sub-goals 1-4).\n'
         'if [ "$TASK" = bimanual_cook_pack ]; then DEMOS=0; EXPERTS=3; fi\n', 1),
        ('--expert-demonstrations 0 --external-perception off', '--expert-demonstrations "$EXPERTS" --external-perception off', 1),
        ('if [ "$TASK" = bimanual_block_stack6 ]; then\n  [ "${NEWSTRUCT_PROTOCOL_FIRST:-0}" = 1 ]',
         'if [ "$TASK" = bimanual_cook_pack ]; then\n'
         '  [ "${NEWSTRUCT_PROTOCOL_FIRST:-0}" = 1 ] && [ "${NEWSTRUCT_RETRY_GUIDANCE:-}" = manual-general32-v1 ] && [ "$VAR" = d3 ] || { echo "CONFIGURE FAILED: cook-and-pack task requires d3 with generic manual exploration"; exit 1; }\n'
         '  python3 - "$D/imprint_exec_prompt.txt" <<\'PYPACK\'\n'
         'from pathlib import Path\n'
         'import sys\n'
         'p = Path(sys.argv[1])\n'
         's = p.read_text()\n'
         'assert s.count("supplied demos") == 1\n'
         'p.write_text(s.replace("supplied demos", "the supplied goal image and expert demonstrations (they show sub-goals 1 to 4 only; there is none of sub-goals 5 and 6)"))\n'
         'PYPACK\n'
         'fi\n'
         'if [ "$TASK" = bimanual_block_stack6 ]; then\n  [ "${NEWSTRUCT_PROTOCOL_FIRST:-0}" = 1 ]', 1),
        ('--config "$CFG" --non-interactive "${EXTRA[@]}" > "$D/launcher.log"',
         '--config "$CFG" --non-interactive "${EXTRA[@]}" ${NEWSTRUCT_CLAUDE_MODEL:+--claude-model "$NEWSTRUCT_CLAUDE_MODEL"} > "$D/launcher.log"', 1),
        ("sed 's/^/other demo or imprint skills (expect 0): /'",
         "sed \"s/^/other demo or imprint skills (expect $([ \"$EXPERTS\" = 3 ] && echo '1: RAX learn-from-experts, for the three mounted experts' || echo 0)): /\"", 1),
        ('[ -e "$WS/runtime/experts" ] && echo "WARNING: RAX expert episodes mounted" || echo "no expert mount (good)"',
         'if [ "$EXPERTS" = 3 ]; then [ "$(ls "$WS/runtime/experts" 2>/dev/null | wc -l)" = 3 ] && echo "3 RAX expert episodes mounted (as intended for $TASK)" || { echo "EXPERTS WRONG: $TASK needs its three expert episodes at runtime/experts"; exit 1; }\n'
         'else [ -e "$WS/runtime/experts" ] && echo "WARNING: RAX expert episodes mounted" || echo "no expert mount (good)"; fi', 1)],
}
# skill/D3_PACK_BLOCKS.md = skill/D3_STACK_BLOCKS.md with these replacements (old, new, count); nothing else differs.
PACK_BLOCKS = [
    ('A task is a chain of layers, and a whole episode reaches a late layer only when every earlier layer worked, so whole\nepisodes give the late layers the least practice.',
     'A task is a chain of sub-goals, and a whole episode reaches a late sub-goal only when every earlier sub-goal worked, so whole\nepisodes give the late sub-goals the least practice.', 1),
    ("(how many of the task's layers are done and whether everything is at rest)", "(how many of the task's sub-goals are done and whether everything is at rest)", 1),
    ("and how many of the task's layers are done at each of them", "and how many of the task's sub-goals are done at each of them", 1),
    ('each with its `"after_layers": k`', 'each with its `"after_stages": k`', 1),
    ('Every object must be static and both hands clear of every object.',
     'Every object (the door and the basket handle included) must be static and both hands clear of every object.', 1),
    ('- Each later boundary declares `"after_layers": k`: the number of correctly ordered layers already standing in the marked target area there, an integer 0..6 that must not decrease.',
     '- Each later boundary declares `"after_stages": k`: the number of the task\'s sub-goals (TASK.md lists the six, in order) already done there, an integer 0..6 that must not decrease.', 1),
    ("Its target is the ending boundary's `after_layers`, or six at the program's end.", "Its target is the ending boundary's `after_stages`, or six at the program's end.", 1),
    ('`progress` counts consecutive correctly ordered layers from the bottom, using the task\'s target, height, alignment and upright tolerances. It is `ok` when progress is at least the target, all objects are static and both hands are clear.',
     '`progress` counts the task\'s sub-goals done in order since the start of the episode (a sub-goal counts from the first moment it holds and is not taken back). It is `ok` when progress is at least the target, all objects (the door and the basket handle included) are static and both hands are clear; the last sub-goal ends the episode with the handle in the hand, and reaching it is enough.', 1),
]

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
    harness = {}
    for rel, edits in HARNESS_EDITS.items():
        s = (a.source / 'harness/newstruct' / rel).read_text()
        assert PACK not in s, rel
        for old, new, count in edits:
            assert s.count(old) == count, (rel, old[:90], s.count(old))
            s = s.replace(old, new)
        harness[rel] = s
    blocks = (a.source / 'harness/newstruct/skill/D3_STACK_BLOCKS.md').read_text()
    for old, new, count in PACK_BLOCKS:
        assert blocks.count(old) == count, ('D3_STACK_BLOCKS.md', old[:70], blocks.count(old))
        blocks = blocks.replace(old, new)
    # every remaining "layer" of the stacking text is this task's "sub-goal" (six of each)
    blocks = blocks.replace('after_layers', 'after_stages').replace('layers', 'sub-goals').replace('layer', 'sub-goal')
    assert 'layer' not in blocks and blocks.count('after_stages') >= 5
    harness['skill/D3_PACK_BLOCKS.md'] = blocks
    out = dest / 'imprint'
    out.mkdir(parents=True, exist_ok=False)
    for part in ('newstruct', 'harness', 'experience'):
        shutil.copytree(a.source / part, out / part, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for rel, text in texts.items():
        (out / 'newstruct' / rel).write_text(text)
    shutil.copy2(HERE / 'pack_judge.py', out / 'newstruct/pack_judge.py')
    for rel, text in harness.items():
        (out / 'harness/newstruct' / rel).write_text(text)
    (out / 'harness/cook_pack').mkdir()
    for name in ('task.py', 'pack_judge.py'):          # build_skill.task_cap reads harness/cook_pack/task.py
        shutil.copy2(HERE / name, out / 'harness/cook_pack' / name)
    (out / 'RETARGETED.json').write_text(__import__('json').dumps({'task': PACK, 'source': str(a.source), 'newstruct_rewrites': sum(c for v in EDITS.values() for _, _, c in v),
                                                                'harness_rewrites': sum(c for v in HARNESS_EDITS.values() for _, _, c in v)}, indent=1) + '\n')
    print({'dest': str(out), 'task': PACK, 'files_rewritten': len(EDITS), 'rewrites': sum(c for v in EDITS.values() for _, _, c in v)})


if __name__ == '__main__':
    main()
