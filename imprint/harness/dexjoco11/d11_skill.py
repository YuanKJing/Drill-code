"""Operator-only: the learner-visible texts of the d3 skill for an official DexJoCo task of d11_tasks.SPECS.

Copied by retarget.py into the private copy as ``harness/newstruct/d11_skill.py`` and loaded by the copy's
build_skill.py. Two functions, both exact replacements that fail when the text they expect is not there once:

- ``blocks``: the d3 blocks of the task = the stacking task's blocks (skill/D3_STACK_BLOCKS.md: a judged segment runs
  to its end, ``ok`` needs a completed segment, ``static`` / ``hands_clear``) with ``after_stages`` / "sub-goals" as
  its words, as ../cook_pack/retarget_newstruct.py makes D3_PACK_BLOCKS.md, and with the task's sub-goal list where
  the cook-and-pack text points to TASK.md (the TASK.md of an official task is RAX's own and is not changed);
- ``final``: the last texts of SKILL.md (the scene camera's file name; the failure end of a task that has one; the
  words an official task must not inherit from the wide or the custom tasks).

Everything here is plain words from ``Spec.goals`` / ``rest_words`` / ``failure_words``; no simulator value.
"""
import re

NUMBER = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}


def _once(text, old, new, where):
    assert text.count(old) == 1, f"{where}: expected exactly one {old[:60]!r}, found {text.count(old)}"
    return text.replace(old, new)


def blocks(skill_dir, table, task):
    spec = table.SPECS[task]
    n = spec.n_goals
    rest = f" ({spec.rest_words})" if spec.rest_words else ""
    text = (skill_dir / "D3_STACK_BLOCKS.md").read_text()
    one = ("" if n > 1 else " This task has one sub-goal, its success: every rest boundary you declare before it has "
           "`\"after_stages\": 0`, and a segment that ends at such a boundary is judged on the scene being at rest.")
    pairs = [
        ('A task is a chain of layers, and a whole episode reaches a late layer only when every earlier layer worked, so whole\n'
         'episodes give the late layers the least practice.',
         'A task is a chain of sub-goals, and a whole episode reaches a late sub-goal only when every earlier sub-goal worked, so whole\n'
         'episodes give the late sub-goals the least practice.'),
        ("(how many of the task's layers are done and whether everything is at rest)",
         "(how many of the task's sub-goals are done and whether everything is at rest)"),
        ("and how many of the task's layers are done at each of them",
         "and how many of the task's sub-goals are done at each of them"),
        ('each with its `"after_layers": k`', 'each with its `"after_stages": k`'),
        ('Every object must be static and both hands clear of every object.',
         f'Every object{rest} must be static and both hands clear of every object.'),
        ('- Each later boundary declares `"after_layers": k`: the number of correctly ordered layers already standing in '
         'the marked target area there, an integer 0..6 that must not decrease.',
         f'- Each later boundary declares `"after_stages": k`: the number of the task\'s sub-goals already done there, an '
         f'integer 0..{n} that must not decrease. The sub-goals, in order: {table.goal_list(task)}.{one}'),
        ("Its target is the ending boundary's `after_layers`, or six at the program's end.",
         f"Its target is the ending boundary's `after_stages`, or {NUMBER[n]} at the program's end."),
        ('`progress` counts consecutive correctly ordered layers from the bottom, using the task\'s target, height, '
         'alignment and upright tolerances. It is `ok` when progress is at least the target, all objects are static and '
         'both hands are clear.',
         '`progress` counts the task\'s sub-goals done in order since the start of the episode (a sub-goal counts from '
         f'the first moment it holds and is not taken back). It is `ok` when progress is at least the target, all objects{rest} '
         'are static and both hands are clear; the last sub-goal is the task\'s success, which ends a real episode: '
         'reaching it is enough.'),
    ]
    if spec.failure is not None:
        pairs.append(('Exceptions and the environment step limit still stop execution.',
                      'Exceptions and the environment step limit still stop execution, and so does '
                      f'{spec.failure_words}: it ends a practice episode as it ends a real one, in whole runs and in '
                      'segment rollouts (the reply then has `episode_ended` instead of `time_limit`, the phases after it '
                      'do not run and nothing is stored).'))
    for old, new in pairs:
        text = _once(text, old, new, "D3_STACK_BLOCKS.md")
    # every remaining "layer" of the stacking text is this task's "sub-goal"
    text = text.replace("after_layers", "after_stages").replace("layers", "sub-goals").replace("layer", "sub-goal")
    assert "layer" not in text and text.count("after_stages") >= 5
    return text


def final(text, table, task, variant, cap, out, demos=True):
    """SKILL.md of an official task, after every other rewrite of the builder (and before the FAST line is put on top)."""
    spec = table.SPECS[task]
    assert variant == "d3", "the official tasks of harness/dexjoco11 are built for d3 only"
    # the scene camera of a rand_obj recording is ego (copy_demos copies videos/ego.mp4)
    if not demos:   # the task's experts are not installed: no demonstrations and no goal images in this session
        text = _once(text, "you have only the task text (`TASK.md`) and the goal images it names.", "you have only the task text (`TASK.md`): no goal image is supplied either.", "SKILL.md")
        text = _once(text, "Read `TASK.md` and look at the goal images; run `rm.py info`.", "Read `TASK.md`; run `rm.py info`.", "SKILL.md")
        text = _once(text, "Your success check must accept the final\n   states the goal images show.", "Your success check must accept the final\n   state the task text describes.", "SKILL.md")
        text = text.replace("built from the task text and goal images", "built from the task text")
        text += ("\n## No demonstrations\n\nThe expert demonstrations of this task are not installed for this session: there are no "
                 "demonstration files, no brief tool and no goal images. `TASK.md` is all the task information.\n")
        assert "goal image" not in text.replace("no goal image", ""), "the no-demonstration SKILL.md speaks of goal images"
        for name, pairs in (("SUCCESS_FIRST.md", (("public task, goal image and empty program template", "public task and empty program template"),)),
                            ("GENERAL_PRACTICE.md", (("Start with the task text, goal image and public observations.", "Start with the task text and public observations."),)),
                            ("experience/USE_DEMOS.md", ((" or extract actions from the goal image", ""),))):
            f = out / name
            if f.exists():
                t = f.read_text()
                for old, new in pairs:
                    t = _once(t, old, new, name)
                f.write_text(t)
    elif spec.dual_arm:
        text = _once(text, "`random_camera.mp4` (scene camera)", "`ego.mp4` (scene camera)", "SKILL.md")
    else:   # one arm: the two demonstration rows of the file table (the words elsewhere: ``finish``)
        a = text.index("| `demos/demo_k/trajectory.npz` | `state` (T, 46) proprio")
        b = text.index("| `demos/demo_k/frames/` |")
        text = text[:a] + SINGLE_DEMO_ROWS.format(camera=spec.base_camera) + text[b:]
    seconds = f"{cap * 0.02:g}"
    end = f"- **Nothing ends an episode for you.** It ends when your program returns or after {cap} control steps ({seconds} s).\n"
    assert text.count(end) == 1, "SKILL.md: the sentence about the end of an episode changed"
    if spec.failure is not None:
        text = text.replace(end, "- **Only a failure condition of the task ends an episode for you.** It ends when your program "
                                 f"returns, after {cap} control steps ({seconds} s), or on {spec.failure_words}, as a real "
                                 "episode does.\n")
    text = _once(text, "The operator sets a layout up with placement error, so repeating a\n  layout gives a similar scene, "
                       "not the same one.", "A repeated seed repeats the initial layout, without extra placement noise.", "SKILL.md")
    for bad in ("layer", "after_move", "after_layers", "placement error", "random_camera", "WIDE", "wide layouts",
                "rand_full", "custom task"):
        assert bad not in text, f"SKILL.md of {task} says {bad!r}"
    assert "after_stages" in text and table.goal_list(task) in text and f"{cap} control steps" in text
    for name in ("GATED_EXECUTION.md", "GENERAL_PRACTICE.md", "RETRY.md", "SUCCESS_FIRST.md"):
        f = out / name
        if f.exists():
            assert not re.search(r"\blayers?\b", f.read_text()), f"{name} of {task} speaks of layers"
    return text


SINGLE_DEMO_ROWS = (
    "| `demos/demo_k/trajectory.npz` | `state` (T, 23) proprio: 0:3 flange position, 3:7 flange quaternion wxyz, 7:23 hand joints "
    "(finger order ff mf rf th); `action` (T, 23): commanded flange position 3 + quaternion wxyz 4 + hand 16; `action_rotvec` "
    "(T, 22): the same with a rotation vector (the row format the robot takes); `timestamp` (T,): the teleoperation clock (30 Hz). "
    "One row = one control step (0.02 s of the recording's own clock) |\n"
    "| `demos/demo_k/videos/` | `{camera}.mp4` (scene camera), `wrist.mp4` |\n")
# one arm: words of the two-arm texts, wherever they stand in the built skill (old, new)
SINGLE_WORDS = (
    ("You learn a controller for a bimanual task", "You learn a controller for a single-arm task"),
    ("`robot.move(n, R=, L=, Rh=, Lh=, hold=)`, `robot.hold(n)`",
     "`robot.move(n, R=, Rh=, hold=)`, `robot.hold(n)` (this robot has one arm, `R`, with its hand `Rh`; `L=` and `Lh=` are rejected with an error)"),
    ("``robot.move(n, R=, L=, Rh=, Lh=, hold=)`` interpolates the commanded state over n steps of 0.02 s (an arm or hand not\n"
     "given keeps its command, so the two arms can act in one move);",
     "``robot.move(n, R=, Rh=, hold=)`` interpolates the commanded state over n steps of 0.02 s (the arm pose or the hand not\n"
     "given keeps its command; this robot has one arm, ``R``: ``L=`` / ``Lh=`` are rejected);"),
    ("both hands clear of every object", "the hand clear of every object"),
    ("both hands are clear", "the hand is clear"),
    ("static objects and hands clear", "static objects and the hand clear"),
    ("both hands off every object", "the hand off every object"),
    ("Both arms start at their initial pose", "The arm starts at its initial pose"),
    ("returns arms to their initial pose", "returns the arm to its initial pose"),
    ("with both hands free of task", "with the hand free of task"),
    ("which hand does what (and what can run in parallel), ", ""),
    ("which hand does what, ", ""),
    (" [--hand-object right=<name>] [--hand-object left=<name>]", " [--hand-object right=<name>]"),
    ("which object each hand moves (default\n   `right_object` / `left_object`)", "which object the hand moves (default\n   `right_object`; the one hand is called right)"),
    ("prints\n   and saves per hand the phases", "prints\n   and saves the hand's phases"),
    ("46-d proprio", "23-d proprio"), ("(46-d", "(23-d"), ("state46", "state23"),
    ("where its last phase leaves both hands", "where its last phase leaves the hand"),
    ("a hand still above or in front of the next object", "the hand still above or in front of the next object"),
    ("end with its hands clear of the next object", "end with the hand clear of the next object"),
    ("which hand does what, a parameter prefix per piece", "a parameter prefix per piece"),
    ("deeper, or with the other hand", "deeper"),
    ("hands clear", "the hand clear"),   # after the longer phrases above
)
SINGLE_BAD = ("both hands", "both arms", "two arms", "left hand", "left arm", "other hand", "bimanual", "L=,", "Lh=,", "46-d", "44-d",
              "(T, 46)", "(T,46)", "(T, 44)", "wrist_left", "wrist_right", "hands clear", "each hand", "per hand")


def finish(out, table, task):
    """Single-arm copies only (single_arm.py): the last word on every text file of the built skill."""
    spec = table.SPECS[task]
    assert not spec.dual_arm
    found = {old: 0 for old, _ in SINGLE_WORDS}
    problems = []
    for f in sorted(out.rglob("*")):
        if not f.is_file() or f.suffix not in (".md", ".py", ".json", ".txt") or "demos" in f.relative_to(out).parts[:1] and f.name != "MANIFEST.json":
            continue
        text = f.read_text()
        new = text
        for old, word in SINGLE_WORDS:
            found[old] += new.count(old)
            new = new.replace(old, word)
        rel = f.relative_to(out).as_posix()
        if rel == "SKILL.md" or rel.endswith(".md") and "experience" not in rel:
            new = new.replace("`hands_clear`", "`hands_clear` (the hand)") if "the hand is clear" in new else new
        for bad in SINGLE_BAD:
            # the brief tool's own files are code comments about hands in general: only the numbers are checked there
            if rel.startswith("template/newstruct/brief/") and bad not in ("46-d", "44-d", "(T, 46)", "(T,46)", "(T, 44)"):
                continue
            if bad in new.replace("`hands_clear`", "").replace("panda_allegro_bimanual.xml", ""):
                problems.append(f"{rel}: {bad!r}")
        if new != text:
            mode = f.stat().st_mode
            f.write_text(new)
            f.chmod(mode)
    assert not problems, f"two-arm words left in the skill of the single-arm task {task}: {problems}"
    for old in ("You learn a controller for a bimanual task", "`robot.move(n, R=, L=, Rh=, Lh=, hold=)`, `robot.hold(n)`",
                "both hands clear of every object", "both hands are clear"):
        assert found[old] >= 1, f"the two-arm text {old!r} was not found in the built skill"
    body = (out / "SKILL.md").read_text()
    assert "rejected with an error" in body
    if (out / "demos").exists():
        assert "(T, 23)" in body and f"`{spec.base_camera}.mp4` (scene camera), `wrist.mp4`" in body
    return found
