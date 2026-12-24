#!/usr/bin/env python3
"""Operator-only: a PRIVATE copy of the practice harness that serves the official DexJoCo tasks of d11_tasks.SPECS.

    python3 -B retarget.py --source <imprint tree of branch ywang: newstruct/, harness/, experience/> --dest <root>/retargeted

The pattern is ../cook_pack/retarget_newstruct.py's (a copy of the source tree with count-asserted rewrites; the
source and every shared file stay as they are), with one difference: the copy gets two modules,
``newstruct/d11_tasks.py`` (the table: one entry and one judge function per task) and ``newstruct/d11.py`` (the generic
code), and each rewritten call site only DELEGATES to them for a task of the table:

- ``sim.py``: the task registry, regime rand_obj, the seed-only official reset draw, the latched sub-goal record;
- ``caps.py`` / ``build_skill.task_cap``: the step cap from the table;
- ``practice.RestTest``: the rest test from the table (free bodies, hinges, bodies and geoms a hand must not touch);
- ``judge.py`` / ``d3.py``: progress = the latched count, key ``after_stages``, a judged segment runs to its end and
  needs a completed segment (the custom tasks' contract);
- ``realmode.py``: stored scenes (free bodies, hinges, ``d11_state`` = the record and the env's own latched
  quantities), restore, no placement noise, a fresh env per episode, the restored episode clock, the ``info`` words,
  and the official failure end of a task that has one (it ends the practice episode as it ends the real one);
- ``bridge/ctx_shim.py``: a fresh env built with the layout's seed, as native RAX builds it;
- ``harness/newstruct``: the skill builder (d3 with the three official experts copied as for the microwave task, the
  custom tasks' d3 blocks with this task's sub-goal list), the checkout patch's task list, the launcher.

Then ../stage_arrange/patch_arrange.py, patch_arrange_v2.py and patch_arrange_v3.py are applied to the copy
(``stage --after k``, ``sweep``, the FAST texts) and extended to the tasks of the table that have arranged scenes.
Each rewrite asserts the number of places it expects; nothing is written unless all of the first set match.
"""
import argparse
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARRANGE = HERE.parent / 'stage_arrange'
COOK, STACK = 'bimanual_microwave_cook', 'bimanual_block_stack6'
PAIR = '"%s", "%s")' % (COOK, STACK)
PAIR_D11 = '"%s", "%s", *D11)' % (COOK, STACK)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TABLE = _load(HERE / 'd11_tasks.py', 'd11_tasks_for_retarget')

# file -> [(old, new, expected count)]
EDITS = {
    'caps.py': [
        ('    if task == "%s":\n        return 1100\n' % COOK,
         '    from .d11_tasks import SPECS as _d11  # official rand_obj tasks (harness/dexjoco11): the cap of the table\n'
         '    if task in _d11:\n'
         '        return _d11[task].cap\n'
         '    if task == "%s":\n        return 1100\n' % COOK, 1)],
    'sim.py': [
        ('CONTROL_DT = 0.02\n',
         'from . import d11  # noqa: E402  official rand_obj tasks (harness/dexjoco11)\n'
         'D11 = d11.NAMES\n'
         'TASKS.update(d11.sim_tasks())\n'
         'CONTROL_DT = 0.02\n', 1),
        (PAIR, PAIR_D11, 4),   # regime rand_obj; seed-only official draw; no other layout; draw_layout = a seed
        ('randomize_dynamics=False, dual_arm=True,',
         'randomize_dynamics=False, dual_arm=(d11.SPECS[task].dual_arm if task in D11 else True),', 1),
        ('        self.raw.reset = reset\n        self.steps = 0\n',
         '        self.raw.reset = reset\n'
         '        if task in D11:\n'
         '            d11.install(self)  # the operator\'s latched sub-goal record (d11.py)\n'
         '        self.steps = 0\n', 1)],
    'bridge/ctx_shim.py': [
        ('RAX = Path(os.environ.get("NEWSTRUCT_RAX") or os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco"))  # as newstruct.sim.RAX\n',
         'from newstruct.d11_tasks import NAMES as D11  # noqa: E402  official rand_obj tasks (harness/dexjoco11)\n'
         'RAX = Path(os.environ.get("NEWSTRUCT_RAX") or os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco"))  # as newstruct.sim.RAX\n', 1),
        (PAIR, PAIR_D11, 1)],
    'practice.py': [
        ('from .runtime import Params, Program, run, segments\n',
         'from .runtime import Params, Program, run, segments\nfrom . import d11\n', 1),
        ('        raw = sim.raw\n        self.body_hand = hand_bodies(raw._model)\n',
         '        self.d11 = d11.of(sim)  # a task of d11_tasks.SPECS: the rest test of its table entry (d11.rest)\n'
         '        if self.d11 is not None:\n'
         '            return\n'
         '        raw = sim.raw\n        self.body_hand = hand_bodies(raw._model)\n', 1),
        ('    def __call__(self, sim) -> dict:\n        m, d = sim.raw._model, sim.raw._data\n',
         '    def __call__(self, sim) -> dict:\n'
         '        if self.d11 is not None:\n'
         '            return d11.rest(sim)\n'
         '        m, d = sim.raw._model, sim.raw._data\n', 1)],
    'judge.py': [
        ('from .runtime import segments\n',
         'from .runtime import segments\nfrom .d11_tasks import SPECS as D11  # official rand_obj tasks (harness/dexjoco11)\n', 1),
        ('or task == "%s"\n' % STACK, 'or task == "%s" or task in D11\n' % STACK, 1),
        ("(*START, '%s')" % STACK, "(*START, '%s', *D11)" % STACK, 1),
        ('    return 6 if task == "%s" else ' % STACK,
         '    if task in D11:\n        return D11[task].n_goals\n'
         '    return 6 if task == "%s" else ' % STACK, 1),
        ('    raw = sim.raw\n    if getattr(sim, "env_name", None) == "%s":\n' % STACK,
         '    if getattr(sim, "task", None) in D11:\n'
         '        from . import d11\n'
         '        return d11.truth(sim, rest)\n'
         '    raw = sim.raw\n    if getattr(sim, "env_name", None) == "%s":\n' % STACK, 1),
        ('    if task == "%s":\n        return tr["layers"]\n' % STACK,
         '    if task == "%s":\n        return tr["layers"]\n'
         '    if task in D11:\n        return tr["stages"]\n' % STACK, 1),
        ('    key = "after_layers" if task == "%s" else "after_move"\n' % STACK,
         '    key = "after_layers" if task == "%s" else "after_stages" if task in D11 else "after_move"\n' % STACK, 1),
        ('k in spec.json, the number of the task\'s moves "\n',
         'k in spec.json, the number of the task\'s {\'sub-goals\' if task in D11 else \'moves\'} "\n', 1)],
    'd3.py': [
        ('if self.task == "%s":' % STACK, 'if self.task == "%s" or self.task in judge.D11:' % STACK, 2),
        # an episode the task's failure condition ended is never a completed segment, so never ok
        ('            complete = not res.get("error") and len(rows) == len(view.phases[start:stop])\n',
         '            complete = not res.get("error") and not res.get("failure_end") and len(rows) == len(view.phases[start:stop])\n', 1),
        ('        if res["ended"]:\n            out["time_limit"] = True\n',
         '        if res.get("failure_end"):  # the task\'s own failure condition ended the episode, as it ends a real one\n'
         '            out["episode_ended"] = "task failure condition"\n'
         '        elif res["ended"]:\n            out["time_limit"] = True\n', 1)],
    'realmode.py': [
        ('from .units import from_ledger, n_phases, num, parse_units, rollout_units\n',
         'from .units import from_ledger, n_phases, num, parse_units, rollout_units\n'
         'from . import d11  # official rand_obj tasks (harness/dexjoco11)\n'
         'D11 = d11.NAMES\n', 1),
        ('        first_done = None\n', '        first_done = None\n        failure_end = None\n', 1),
        ('            self.terminated = self.step_id >= self.step_limit\n            self.success = False\n',
         '            self.terminated = self.step_id >= self.step_limit\n'
         '            reason = d11.failure(self.task, info, raw)  # a task with an official failure end: it ends the episode\n'
         '            if reason and self.failure_end is None:\n'
         '                self.failure_end = reason\n'
         '                if self.first_done is None:\n'
         '                    self.first_done = {"step": self.step_id, "success": False, "failure": reason}\n'
         '            self.terminated = bool(self.terminated or self.failure_end)\n'
         '            self.success = False\n', 1),
        ('    raw = sim.raw\n    if sim.env_name == "bimanual_hanoi":\n'
         '        return {n: (int(raw._disk_qpos_adr[n]), int(raw._disk_qvel_adr[n])) for n in raw._disk_names}\n',
         '    if d11.of(sim) is not None:\n        return d11.addresses(sim)\n'
         '    raw = sim.raw\n    if sim.env_name == "bimanual_hanoi":\n'
         '        return {n: (int(raw._disk_qpos_adr[n]), int(raw._disk_qvel_adr[n])) for n in raw._disk_names}\n', 1),
        ('    d = sim.raw._data\n    out = {n: np.asarray(d.qpos[q:q + 7], float).tolist() for n, (q, _) in _objects(sim).items()}\n',
         '    if d11.of(sim) is not None:\n        return d11.scene(sim)\n'
         '    d = sim.raw._data\n    out = {n: np.asarray(d.qpos[q:q + 7], float).tolist() for n, (q, _) in _objects(sim).items()}\n', 1),
        ('    import mujoco\n    from .sim import hold_row\n    raw, d = sim.raw, sim.raw._data\n    base = _scene(sim).get("hanoi_base")\n',
         '    if d11.of(sim) is not None:\n        return d11.place(sim, session, objects)\n'
         '    import mujoco\n    from .sim import hold_row\n    raw, d = sim.raw, sim.raw._data\n    base = _scene(sim).get("hanoi_base")\n', 1),
        (PAIR, PAIR_D11, 3),   # a fresh RestTest per reset; no operator placement noise; a seed-only layout
        ('    if ctx.task == "%s":\n        sim.raw.env_step = steps0\n' % STACK,
         '    if ctx.task == "%s" or ctx.task in D11:\n        sim.raw.env_step = steps0\n' % STACK, 1),
        ('d3["task"] == "%s")))' % STACK, '(d3["task"] == "%s" or d3["task"] in D11))))' % STACK, 1),
        ('    out["ended"] = bool(rax.ended)\n',
         '    out["ended"] = bool(rax.ended)\n'
         '    if getattr(session, "failure_end", None):\n        out["failure_end"] = True\n', 1),
        ('        self.n_objects = N_OBJECTS[self.env_name]\n',
         '        self.n_objects = d11.n_objects(svc.task) if svc.task in D11 else N_OBJECTS[self.env_name]\n', 1),
        ('for n in placed if n != "hanoi_base")', 'for n in placed if n not in ("hanoi_base", d11.STATE))', 1),
        ('               "charged_steps": res["charged"], "time_limit": res["ended"]}\n',
         '               "charged_steps": res["charged"], "time_limit": bool(res["ended"] and not res.get("failure_end"))}\n'
         '        if res.get("failure_end"):  # the task\'s own failure condition ended the episode, as it ends a real one\n'
         '            row["episode_ended"] = "task failure condition"\n', 1),
        ('                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"\n'
         '        return info\n',
         '                info["charges"]["label"] = f"{self.label_cost} per labelled whole run or judged segment"\n'
         '            if self.svc.task in D11:\n'
         '                d11.info(self, info)\n'
         '        return info\n', 1)],
}
NEW = '|'.join(t for t in TABLE.NAMES if t != COOK)
HARNESS_EDITS = {
    'build_skill.py': [
        ('HERE = Path(__file__).resolve().parent\n',
         'HERE = Path(__file__).resolve().parent\n\n\n'
         'def _d11_load(path, name):\n'
         '    spec = importlib.util.spec_from_file_location(name, path)\n'
         '    mod = importlib.util.module_from_spec(spec)\n'
         '    spec.loader.exec_module(mod)\n'
         '    return mod\n\n\n'
         '# official rand_obj tasks (harness/dexjoco11): the table of the practice harness and their skill texts\n'
         'D11T = _d11_load(HERE.parent.parent / "newstruct/d11_tasks.py", "d11_tasks_for_build")\n'
         'D11S = _d11_load(HERE / "d11_skill.py", "d11_skill_for_build")\n'
         'D11 = D11T.NAMES\n'
         'D11_NO_DEMOS = set()  # tasks of the table whose (private) runtime holds no experts: no demonstrations, no goal images\n', 1),
        ('    return 0 if task == "%s" and variant == "d3" else N_DEMOS[variant]' % STACK,
         '    return 0 if (task == "%s" and variant == "d3") or task in D11_NO_DEMOS else N_DEMOS[variant]' % STACK, 1),
        ('    mode, _ = parse_sim(sim, variant)\n    cap = task_cap(imprint, task)\n',
         '    mode, _ = parse_sim(sim, variant)\n    cap = task_cap(imprint, task)\n'
         '    if task in D11 and not json.loads((runtime / "reference-demos" / "dexjoco" / task / "manifest.json").read_text())["experts"]:\n'
         '        D11_NO_DEMOS.add(task)\n', 1),
        ('        if task == "%s" and variant in ("d1r", "d3"):\n            text = "> **Manual exploration is enabled.**' % STACK,
         '        if (task == "%s" or task in D11_NO_DEMOS) and variant in ("d1r", "d3"):\n            text = "> **Manual exploration is enabled.**' % STACK, 1),
        ('            if task == "%s":\n                path = out / "SUCCESS_FIRST.md"\n' % STACK,
         '            if task == "%s" or task in D11_NO_DEMOS:\n                path = out / "SUCCESS_FIRST.md"\n' % STACK, 1),
        ('               "bimanual_hanoi7_wide": "bimanual_hanoi_random"}\n',
         '               "bimanual_hanoi7_wide": "bimanual_hanoi_random"}\n'
         'SOURCE_TASK.update({t: t for t in D11})  # an official rand_obj task: its own three experts\n', 1),
        ('            "bimanual_hanoi7_wide", "%s")' % STACK, '            "bimanual_hanoi7_wide", "%s", *D11)' % STACK, 1),
        ('    if task == "%s":\n        return 1100\n' % COOK,
         '    if task in D11:\n        return int(D11T.SPECS[task].cap)\n'
         '    if task == "%s":\n        return 1100\n' % COOK, 1),
        ('if task == "%s" else VIDEO_FILES)' % COOK, 'if task == "%s" or task in D11 else VIDEO_FILES)' % COOK, 1),
        ('if task == "%s" else "random_camera.mp4 (scene camera), wrist_left.mp4, wrist_right.mp4")' % COOK,
         'if task == "%s" or task in D11 else "random_camera.mp4 (scene camera), wrist_left.mp4, wrist_right.mp4")' % COOK, 1),
        (PAIR, PAIR_D11, 4),
        ('(HERE / "skill" / ("D3_STACK_BLOCKS.md" if task == "%s" else "D3_BLOCKS.md")).read_text()' % STACK,
         '(D11S.blocks(HERE / "skill", D11T, task) if task in D11 else '
         '(HERE / "skill" / ("D3_STACK_BLOCKS.md" if task == "%s" else "D3_BLOCKS.md")).read_text())' % STACK, 1),
        ('        text = text.replace("after_move", "after_layers").replace("task\'s moves", "task\'s layers")\n',
         '        text = text.replace("after_move", "after_layers").replace("task\'s moves", "task\'s layers")\n'
         '    if task in D11 and variant == "d3":\n'
         '        text = text.replace("after_move", "after_stages").replace("task\'s moves", "task\'s sub-goals")\n', 1),
        ('assert ("after_layers" if task == "%s" else "after_move") in out' % STACK,
         'assert ("after_layers" if task == "%s" else "after_stages" if task in D11 else "after_move") in out' % STACK, 1),
        ('not (task == "%s" and variant in ("d1r", "d3") and retry_guidance == "manual-general32-v1")' % STACK,
         'not ((task == "%s" or (task in D11 and variant == "d3")) and variant in ("d1r", "d3") and retry_guidance == "manual-general32-v1")' % STACK, 1),
        ('                text += "\\n## Official task distribution\\n\\nThis task uses rand_obj with 1100 control steps. Resets use the official seeded distribution.\\n"\n',
         '                text += f"\\n## Official task distribution\\n\\nThis task uses rand_obj with {cap} control steps. Resets use the official seeded distribution.\\n"\n', 1),
        ('    if task == "%s":\n        if variant == "d3":\n            text = text.replace("Its necessary-state gates supersede' % STACK,
         '    if task == "%s" or task in D11:\n        if variant == "d3":\n            text = text.replace("Its necessary-state gates supersede' % STACK, 1),
        # the stacking task's "there are no demonstrations" rewrites stay its own (these tasks have their three experts)
        ('        general = out / "GENERAL_PRACTICE.md"\n        if general.exists():\n',
         '        general = out / "GENERAL_PRACTICE.md"\n        if general.exists() and (task == "%s" or task in D11_NO_DEMOS):\n' % STACK, 1),
        ('        demo_doc = out / "experience/USE_DEMOS.md"\n        if demo_doc.exists():\n',
         '        demo_doc = out / "experience/USE_DEMOS.md"\n        if demo_doc.exists() and (task == "%s" or task in D11_NO_DEMOS):\n' % STACK, 1),
        ('"step limit can still end execution. The operator judges ordered layers, static objects and hands clear.\\n\\n" + g',
         '"step limit can still end execution. The operator judges " + ("the task\'s sub-goals done in order" if task in D11 else "ordered layers") + ", static objects and hands clear.\\n\\n" + g', 1),
        # the last texts of an official task (d11_skill.final), before the file is written
        ('    (out / "SKILL.md").write_text(text)\n    if variant in REAL:',
         '    if task in D11:\n'
         '        text = D11S.final(text, D11T, task, variant, cap, out, demos=task not in D11_NO_DEMOS)\n'
         '    (out / "SKILL.md").write_text(text)\n    if variant in REAL:', 1)],
    'apply_newstruct.sh': [
        ('bimanual_microwave_cook|bimanual_block_stack6) ;;', 'bimanual_microwave_cook|bimanual_block_stack6|%s) ;;' % NEW, 1)],
    'launch_newstruct.sh': [
        ('[ "$TASK" != bimanual_block_stack6 ] || DEMOS=0   # This custom task has zero experts, including its d3 variant.\n',
         '[ "$TASK" != bimanual_block_stack6 ] || DEMOS=0   # This custom task has zero experts, including its d3 variant.\n'
         '# dexjoco11: an official task whose experts are not installed in this (private) runtime (manifest with no experts):\n'
         '# no demonstration copies, no goal images (RAX demonstration context none)\n'
         'CONTEXT=terminal_state; NODEMO=0\n'
         'if python3 -c "import json,sys;sys.exit(0 if json.load(open(sys.argv[1]))[\'experts\'] == [] else 1)" "$RUNTIME/reference-demos/dexjoco/$TASK/manifest.json" 2>/dev/null; then\n'
         '  DEMOS=0; CONTEXT=none; NODEMO=1\nfi\n', 1),
        ('--demonstration-context terminal_state --expert-demonstrations 0', '--demonstration-context "$CONTEXT" --expert-demonstrations 0', 1),
        ('for p in $HIDE; do [ -e "$p" ] && echo "$p"; done | sort -u > "$D/imprint_hidden.txt"\n',
         'if [ "$NODEMO" = 1 ] && [ -f "$D/imprint_exec_prompt.txt" ]; then\n'
         '  python3 - "$D/imprint_exec_prompt.txt" <<\'PYNODEMO\'\n'
         'from pathlib import Path\n'
         'import sys\n'
         'p = Path(sys.argv[1])\n'
         's = p.read_text()\n'
         'assert s.count("from your public observations and supplied demos") == 1\n'
         'p.write_text(s.replace("from your public observations and supplied demos", "from your public observations (this session has no demonstrations and no goal image)"))\n'
         'PYNODEMO\nfi\n'
         'for p in $HIDE; do [ -e "$p" ] && echo "$p"; done | sort -u > "$D/imprint_hidden.txt"\n', 1),
        ('--config "$CFG" --non-interactive "${EXTRA[@]}" > "$D/launcher.log"',
         '--config "$CFG" --non-interactive "${EXTRA[@]}" ${NEWSTRUCT_CLAUDE_MODEL:+--claude-model "$NEWSTRUCT_CLAUDE_MODEL"} > "$D/launcher.log"', 1)],
}
# Occurrences of the two literal task names in the source the edits were written against (branch ywang, 0851104),
# as ../cook_pack/retarget_newstruct.py checks them: a source with another count has a call site this file does not know.
NAMES = {'caps.py': (1, 1), 'sim.py': (8, 10), 'bridge/ctx_shim.py': (1, 1), 'practice.py': (2, 1), 'judge.py': (0, 7),
         'd3.py': (0, 2), 'realmode.py': (7, 8)}
IGNORED = ('autodrill.py', 'autodrill_race.py', 'autolabel.py', 'autotune.py')  # not on the d3 launch path


def after_arrange(dest):
    """The arranged scenes of ../stage_arrange for the tasks of the table (after its three patches were applied)."""
    patch = _load(ARRANGE / 'patch_arrange.py', 'patch_arrange_for_retarget')
    top = {"bimanual_cook_pack": 5, "bimanual_hanoi7_wide": 6}
    assert not set(top) & set(TABLE.TOP)
    edits = {
        'newstruct/arrange.py': [
            ('TOP = ' + json.dumps(top) + '\n', 'TOP = ' + json.dumps({**top, **TABLE.TOP}) + '\n', 1),
            ('\n\n\ndef supports(task):\n',
             '\nfrom .d11_tasks import SPECS as _D11  # noqa: E402  official rand_obj tasks (harness/dexjoco11)\n'
             'MAKERS.update({t: s.arrange for t, s in _D11.items() if s.arrange})\n'
             'assert all(TOP.get(t, 0) == s.top for t, s in _D11.items()), "TOP is read as text by the skill builder"\n'
             '\n\ndef supports(task):\n', 1)],
        'harness/newstruct/build_skill.py': [
            ('        scenes = ' + repr(patch.SCENES) + '\n',
             '        scenes = ' + repr(patch.SCENES) + '\n'
             '        scenes.update({t: s.scenes for t, s in D11T.SPECS.items() if s.top})\n', 1),
            ('        doc = doc.replace("<<TOP>>", str(TOP[task])).replace("<<SCENES>>", scenes[task])\n',
             '        if TOP[task] == 1:  # "after 1 to 1 sub-goals"\n'
             '            assert doc.count("after 1 to <<TOP>> sub-goals") == 1\n'
             '            doc = doc.replace("after 1 to <<TOP>> sub-goals", "after 1 sub-goal")\n'
             '        doc = doc.replace("<<TOP>>", str(TOP[task])).replace("<<SCENES>>", scenes[task])\n', 1)],
        'newstruct/d3.py': [
            ('"not_at_rest", "time_limit", "error", "frames") if x in row},\n',
             '"not_at_rest", "time_limit", "episode_ended", "error", "frames") if x in row},\n', 1)],
        # a task of the table without arranged scenes gets the plain d3: no sweep command, the unpatched client
        'newstruct/realmode.py': [
            ('        self.svc, self.variant, self.allowed = svc, commands, COMMANDS[commands]\n',
             '        self.svc, self.variant, self.allowed = svc, commands, COMMANDS[commands]\n'
             '        if svc.task in D11 and not d11.SPECS[svc.task].top:\n'
             '            self.allowed = tuple(c for c in self.allowed if c != "sweep")\n', 1)],
    }
    edits['harness/newstruct/build_skill.py'] += [
        ('            shutil.copyfile(HERE / "tools" / "rm_d3.py", out / "tools" / "rm.py")\n'
         '            shutil.copymode(HERE / "tools" / "rm_d3.py", out / "tools" / "rm.py")\n',
         '            client = "rm_d3_plain.py" if task in D11 and not D11T.SPECS[task].top else "rm_d3.py"\n'
         '            shutil.copyfile(HERE / "tools" / client, out / "tools" / "rm.py")\n'
         '            shutil.copymode(HERE / "tools" / client, out / "tools" / "rm.py")\n', 1)]
    new = {}
    for rel, pairs in edits.items():
        text = (dest / rel).read_text()
        for old, repl, count in pairs:
            assert text.count(old) == count, (rel, old[:80], text.count(old))
            text = text.replace(old, repl)
        new[rel] = text
    for rel, text in new.items():
        (dest / rel).write_text(text)
    return sum(c for pairs in edits.values() for _, _, c in pairs)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--source', type=Path, required=True, help='imprint tree with newstruct, harness, experience')
    p.add_argument('--dest', type=Path, required=True)
    p.add_argument('--arms', type=int, choices=(1, 2), default=2, help='2: the copy serves the dual-arm tasks (as before); '
                   '1: the single-arm plumbing of single_arm.py is applied and the copy serves the single-arm tasks only')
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
            assert s.count(old) == count, (rel, old[:90], s.count(old))
            s = s.replace(old, new)
        texts[rel] = s
    assert set(EDITS) <= set(texts), set(EDITS) - set(texts)
    harness = {}
    for rel, edits in HARNESS_EDITS.items():
        s = (a.source / 'harness/newstruct' / rel).read_text()
        assert 'D11' not in s, rel
        for old, new, count in edits:
            assert s.count(old) == count, (rel, old[:90], s.count(old))
            s = s.replace(old, new)
        harness[rel] = s
    out = dest / 'imprint'
    out.mkdir(parents=True, exist_ok=False)
    for part in ('newstruct', 'harness', 'experience'):
        shutil.copytree(a.source / part, out / part, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for rel, text in texts.items():
        (out / 'newstruct' / rel).write_text(text)
    for name in ('d11.py', 'd11_tasks.py'):
        shutil.copy2(HERE / name, out / 'newstruct' / name)
    for rel, text in harness.items():
        (out / 'harness/newstruct' / rel).write_text(text)
    shutil.copy2(HERE / 'd11_skill.py', out / 'harness/newstruct/d11_skill.py')
    record = {'tasks': list(TABLE.NAMES), 'source': str(a.source.resolve()),
              'newstruct_rewrites': sum(c for v in EDITS.values() for _, _, c in v),
              'harness_rewrites': sum(c for v in HARNESS_EDITS.values() for _, _, c in v),
              'added': {n: sha(HERE / n) for n in ('d11.py', 'd11_tasks.py', 'd11_skill.py')}}
    (out / 'RETARGETED.json').write_text(json.dumps(record, indent=1) + '\n')
    # the d3 client as it is before the arranged-scene patches: shipped to a task that has no arranged scenes
    shutil.copy2(out / 'harness/newstruct/tools/rm_d3.py', out / 'harness/newstruct/tools/rm_d3_plain.py')
    # ../stage_arrange: stage --after, sweep, the FAST texts (v1, then v2, then v3), then the tasks of the table
    for script in ('patch_arrange.py', 'patch_arrange_v2.py', 'patch_arrange_v3.py'):
        subprocess.run([sys.executable, '-B', str(ARRANGE / script), '--dest', str(out)], check=True, capture_output=True, text=True)
        record.setdefault('stage_arrange', {})[script] = sha(ARRANGE / script)
    record['arrange_rewrites'] = after_arrange(out)
    record['arms'] = a.arms
    if a.arms == 1:   # only a copy made for a single-arm task is rewritten for one arm (single_arm.py)
        single = _load(HERE / 'single_arm.py', 'single_arm_for_retarget')
        record['single_arm_rewrites'] = single.apply(out)
        record['added']['single_arm.py'] = sha(HERE / 'single_arm.py')
    record['arranged'] = dict(TABLE.TOP)
    (out / 'RETARGETED.json').write_text(json.dumps(record, indent=1) + '\n')
    (out / 'D11_RETARGETED.txt').write_text('official rand_obj tasks: ' + ' '.join(TABLE.NAMES) + '\n')
    record['tasks'] = [t for t in TABLE.NAMES if TABLE.SPECS[t].dual_arm == (a.arms == 2)]   # the tasks this copy serves
    (out / 'RETARGETED.json').write_text(json.dumps(record, indent=1) + '\n')
    print(json.dumps({'dest': str(out), **{k: record[k] for k in ('tasks', 'arms', 'newstruct_rewrites', 'harness_rewrites', 'arrange_rewrites', 'arranged')}}))


if __name__ == '__main__':
    main()
