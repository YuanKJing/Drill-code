"""Build one skill variant of the new-structure condition (DESIGN.md M4) for one task.

    python build_skill.py --runtime <RAX runtime root> \
        --task bimanual_hanoi_wide|bimanual_assembly_wide|bimanual_hanoi3_wide|bimanual_hanoi4_wide|bimanual_hanoi7_wide \
        --variant n0|n1|n3|d0|d1|w0|d0r|d1r|w3|d1r3|d3 --out <skills dir> [--sim full|budget:<N>|none|steps:<N>] [--imprint <imprint dir>] \
        [--manifest-dir <dir>]
        (--sim of w0 d0r d1r w3 d1r3: steps:<N> | units:<U>; of d3: units:<U>)

writes ``<skills dir>/learn-with-demo-structure-<variant>/``:

    SKILL.md                 skill/SKILL.md with the variant's paragraphs (demo blocks *_DEMOS/*_NODEMOS, simulator blocks
                             *_SIM_FULL/*_SIM_BUDGET/*_SIM_NONE; a missing *_SIM_BUDGET block falls back to *_SIM_FULL),
                             the skill path, the dexjoco Python and the budget filled in
    tools/ns.py              client of the inner-loop simulator service (stdlib); not with --sim none
    tools/brief.py           n1/n3: runs the brief tool with the dexjoco Python (one plain command, no env prefix)
    template/ns/             empty five-block program (spec.json, ground.py, verify.py, primitives.py, costs.py, params.json)
    template/example/        a one-phase format example (generic, not a solution of any task)
    template/newstruct/      the fixed runtime the blocks import (motion, robot, runtime, library, deploy) and the bundle
                             export (bridge/export.py, bridge/rax_robot.py); n1/n3 also the brief tools
                             (brief/{demo,events,relative,priors,make_brief}.py + hand_kinematics.xml: the task-generic
                             tools; no validate.py / OPERATOR.md, and no task tables or truth-measured widths -- checked)
    demos/                   n1/n3: copies of the first 1 / 3 official expert demos of the task's narrow source task,
                             real-robot information only (state[:, :46], action, action_rotvec, timestamp, videos,
                             keyframes); MANIFEST.json with hashes. n0: none.

--sim: full (default; the simulator service, unlimited), budget:<N> (the service with at most N simulated episodes for
the session), none (no simulator service: no tools/ns.py, no simulator text in SKILL.md or template/ns).

--variant d0 (Drill v1, newstruct/PRACTICE.md): no demonstrations; segment practice with the service in practice mode.
Its text is skill/SKILL_D0.md (same block syntax; the n0/n1/n3 text in skill/SKILL.md is not touched), it also ships
tools/drill.py (the stage / trial / ledger client, next to the unchanged tools/ns.py), and its --sim is full (the
service started with --practice) or steps:<N> (--step-budget N: at most N simulated control steps for the session).
The d0 client is tools/drill_v1.py (the client as d0 was first built, kept so that d0 stays byte-identical).

--variant d1 (Drill v1b, PRACTICE.md "tune"): d0 plus the automatic inner loop: text skill/SKILL_D1.md, client
tools/drill.py (stage / trial / ledger / tune). Same --sim values and the same service options as d0.

--variant w0 | d0r | d1r (Drill v2, real mode: newstruct/realmode.py, PRACTICE.md "Real mode"): no demonstrations; the
service gives cameras and proprioception only. One template, skill/SKILL_REAL.md (blocks KEY_W0 / KEY_D0R / KEY_D1R; d1r
falls back to a D0R block, a missing block is empty), so the three texts differ only in the commands offered: w0 whole
episodes, d0r + stage / trial / ledger, d1r + tune. They ship tools/rm.py (no ns.py, no drill.py) and their --sim is
steps:<N> (the service runs with --real-mode --step-budget N --commands <variant>).

--sim units:<U> (w0 d0r d1r w3 d1r3 only; Drill v2 with a budget in whole-episode rollout units, PRACTICE.md "Unit budget"): the
budget is U rollout units (a whole run 1, a rollout of one segment its share of the phases; resets and operator time are
recorded, not budgeted) instead of control steps. skill/UNIT_BLOCKS.md holds the replaced paragraphs; the text of the
service section, the description line, the restore bullet and the tune lines is replaced (exact texts, checked), and
tools/rm.py takes ``tune --allowance-units`` (four exact replacements, checked). A build with ``steps:<N>`` is unchanged.

--variant w3 | d1r3 (real mode WITH the three official demonstrations, 2026-11-22): the text of w0 / d1r (SKILL_REAL.md) with the
demonstration blocks of skill/DEMO_BLOCKS.md (intro, file table, brief step, what the demonstrations show of the task), the n3
demo copies and brief tools (tools/brief.py, template/newstruct/brief/), tools/rm.py, and a paragraph at the top that says this
protocol replaces step 1 of RAX's AGENTS.md (no manual success needed). n3 with --sim none on a task with its own episode gets the
same paragraph. The service of w3 / d1r3 runs --commands w0 / d1r.

--variant d3 (Drill v3, judged segment practice, 2026-11-24; newstruct/PRACTICE.md "Drill v3 (d3)"): real mode with the three official
demonstrations and a budget in rollout units (--sim units:<U> only), as d1r3 but with a segment contract in which the outcome of a
trial is the operator's judgement of the end state (not the program's checks), the commands ``practice`` and ``digest`` and no ``tune`` /
``ledger``. Its text is skill/SKILL_REAL.md with the blocks of skill/D3_BLOCKS.md and the demonstration blocks of skill/DEMO_BLOCKS.md; it
ships tools/rm_d3.py as tools/rm.py. Only tasks with a task-level definition of progress (newstruct/judge.py): ``D3_TASKS``. Every other
variant is built exactly as before.

--task bimanual_hanoi3_wide | bimanual_hanoi4_wide (the longer Hanoi: harness/hanoi_long/, 3 or 4 disk moves, its own
episode cap from harness/hanoi_wide/wide_layouts.py): the real-mode variants only. Their SKILL.md says the task's own
step limit where the template says 1500 steps / 30 s and has one more paragraph (``LONG_PARAGRAPH``: one disk at a
time, each put down before the next move), and the shipped runtime core says the task's cap in the two lines that
hold 1500 (newstruct/cap_lines.py). Every other task builds exactly what it built before.

--task bimanual_hanoi7_wide (2026-11-27: the full three-disk Hanoi, 7 moves, cap 7350 steps): built exactly as the two tasks
above (the same rules, the paragraph with its own step limit); it has a progress definition (``D3_TASKS``) and a statement of
what the demonstrations show of it (skill/DEMO_BLOCKS.md ``FACTS_bimanual_hanoi7_wide``: moves 6 and 7), so the demonstration
variants build for it: w3 (also with NEWSTRUCT_SKILL_EXTRA=k1), d1r3, d3, n3 without a simulator.

The operator manifest (source paths, source hashes checked against the official manifest, output hashes) is written to
``--manifest-dir`` (default harness/newstruct/manifests/) as ``<task>_<variant>.json``. Needs numpy only.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import importlib.util
import json
import re
import shutil
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
NAME = "learn-with-demo-structure-{}"
SOURCE_TASK = {"bimanual_block_stack6": None, "bimanual_hanoi_wide": "bimanual_hanoi_random", "bimanual_assembly_wide": "bimanual_assembly_random",
               "bimanual_assembly_random": "bimanual_assembly_random",
               "bimanual_microwave_cook": "bimanual_microwave_cook",
               "bimanual_hanoi3_wide": "bimanual_hanoi_random", "bimanual_hanoi4_wide": "bimanual_hanoi_random",
               "bimanual_hanoi7_wide": "bimanual_hanoi_random"}
OFFICIAL_CAP = 1500  # control steps of an official dual-arm episode; a task with its own cap: task_cap()
# A task with a longer episode (real-mode variants only): the template's sentences that say 1500 steps / 30 s, and
# the paragraph added after the list of what the practice robot is like. Exact texts, each must occur once.
LONG_TEXT = (
    ("- **Nothing ends an episode for you.** It ends when your program returns or after 1500 control steps (30 s).\n",
     "- **Nothing ends an episode for you.** It ends when your program returns or after {cap} control steps "
     "({seconds} s).\n"),
    ("The whole task must fit in the episode (30 s).", "The whole task must fit in the episode ({seconds} s)."),
    ("\n<<INTROEND>>\n", "\n{paragraph}\n\n<<INTROEND>>\n"),
)
# the same for n0 without the simulator (skill/SKILL.md): every occurrence of each text
LONG_TEXT_N0 = (("The whole task must fit in the episode (30 s)", "The whole task must fit in the episode ({seconds} s)"),
                ("after 1500 steps (30 s)", "after {cap} steps ({seconds} s)"))
LONG_PARAGRAPH = (
    "**The step limit of this task ({cap} control steps, {seconds} s) allows moving one disk at a time.** Put each "
    "disk down\nand let go of it before starting the next move, so that the state between moves is a rest state "
    "that can be stored\nand restored.")
LONG_TEMPLATE = {"ns/primitives.py": ("``robot.remaining`` (steps left of the 1500)",
                                      "``robot.remaining`` (steps left of the {cap})")}
N_DEMOS = {"n0": 0, "n1": 1, "n3": 3, "d0": 0, "d1": 0}
DRILL = ("d0", "d1")  # variants of segment practice: skill/SKILL_<V>.md, tools/drill.py, --sim full | steps:<N>
DRILL_CLIENT = {"d0": "drill_v1.py", "d1": "drill.py"}  # the source of the shipped tools/drill.py
REAL = ("w0", "d0r", "d1r")  # real-mode variants: skill/SKILL_REAL.md, tools/rm.py, --sim steps:<N>
N_DEMOS.update({v: 0 for v in REAL})
# real mode WITH the three official demonstrations (the n3 demo copies and brief tools, real-robot information only):
# w3 = w0's commands, d1r3 = d1r's commands; their text is SKILL_REAL.md with the demonstration blocks of
# skill/DEMO_BLOCKS.md; markers NEWSTRUCT_W3 / NEWSTRUCT_D1R3; the service runs --commands w0 / d1r
REAL_DEMO = {"w3": "w0", "d1r3": "d1r", "d3": "d3"}
D3_TASKS = ("bimanual_hanoi_wide", "bimanual_hanoi3_wide", "bimanual_hanoi4_wide",
            "bimanual_hanoi7_wide", "bimanual_block_stack6")  # newstruct/judge.py START (checked by test_d3.py)
REAL = REAL + tuple(REAL_DEMO)
N_DEMOS.update({v: 3 for v in REAL_DEMO})

def demo_count(variant, task):
    return 0 if task == "bimanual_block_stack6" and variant == "d3" else N_DEMOS[variant]

# real mode: template/ns files whose docstrings speak of true poses or a cost search, rewritten (exact, checked)
REAL_TEMPLATE = {
    "ns/ground.py": ((" In the simulator service the inner loop gives your blocks the true poses instead, under the "
                      "names\n``ns.py info`` lists; return the same names here so verify.py and primitives.py run "
                      "unchanged in both places.\n"),
                     (" The practice robot's service calls it in every run too: it is the only source of object "
                      "poses.\nReturn the names your verify.py and primitives.py use.\n")),
    "ns/costs.py": ((Path(__file__).resolve().parent / "skill/template/ns/costs.py").read_text(),
                    '"""Costs for a parameter search on simulator truth; none runs in this session: leave ``COSTS`` empty."""\n\nCOSTS = {}\n')}
# --sim none: template/ns files whose docstrings speak of the simulator, rewritten (exact replacements, checked)
NONE_TEMPLATE = {
    "ns/ground.py": ((" In the simulator service the inner loop gives your blocks the true poses instead, under the "
                      "names\n``ns.py info`` lists; return the same names here so verify.py and primitives.py run "
                      "unchanged in both places.\n"),
                     (" Return the names your verify.py and primitives.py use.\n")),
    "ns/costs.py": ((Path(__file__).resolve().parent / "skill/template/ns/costs.py").read_text(),
                    '"""Costs for a parameter search; none runs in this session: leave ``COSTS`` empty."""\n\nCOSTS = {}\n')}
CORE = ("__init__.py", "motion.py", "robot.py", "runtime.py", "library.py", "deploy.py")
BRIDGE = ("export.py", "rax_robot.py")
BRIEF = ("__init__.py", "demo.py", "events.py", "relative.py", "priors.py", "make_brief.py")
# operator knowledge that must never reach a shipped brief file (task tables, truth-measured widths, validation)
BRIEF_FORBIDDEN = (re.compile(r"\b(EST_ERR|TABLE|TRUTH_OBJECT|OBJECTS|objects_for|extra_err=est_err)\b"),
                   re.compile(r"\b(validate|calibrated|truth|hanoi|assembly|disks?|pegs?|trays?|post_[abc]|board)\b",
                              re.IGNORECASE))
BRIDGE_INIT = '"""Bundle export of a newstruct program (export.py) and the robot interface it runs on (rax_robot.py)."""\n'
VIDEO_FILES = ("videos/random_camera.mp4", "videos/wrist_left.mp4", "videos/wrist_right.mp4")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def demo_blocks() -> dict:
    """The blocks of skill/DEMO_BLOCKS.md (``<<BEGIN KEY>>`` ... ``<<END>>``)."""
    parts = {}
    for block in (HERE / "skill" / "DEMO_BLOCKS.md").read_text().split("<<BEGIN ")[1:]:
        key, body = block.split(">>\n", 1)
        parts[key] = body.split("<<END>>\n", 1)[0].rstrip("\n")
    return parts


def nogate_paragraph(variant: str) -> str:
    """The paragraph that says this protocol replaces step 1 of RAX's AGENTS.md (no manual success needed)."""
    b = demo_blocks()
    return b["NOGATE"].replace("<<PRACTISE>>", b[f"PRACTISE_{variant.upper()}"])


def demo_facts(task: str) -> str:
    """What the demonstrations show of a task whose own episode differs from the demonstrated one (else empty)."""
    return demo_blocks().get(f"FACTS_{task}", "")


def task_cap(imprint: Path, task: str) -> int:
    """The task's episode cap in control steps (harness/hanoi_wide/wide_layouts.py; 1500 unless it has its own)."""
    if task == "bimanual_block_stack6":
        return int(_load(imprint / "harness/block_stack/task.py", "build_stack_config").STEP_CAP)
    if task == "bimanual_microwave_cook":
        return 1100
    return int(_load(imprint / "harness/hanoi_wide/wide_layouts.py", "build_skill_wide").step_limit(task, OFFICIAL_CAP))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def array_sha(a) -> str:
    a = np.ascontiguousarray(a)
    return hashlib.sha256(str((a.dtype.str, a.shape)).encode() + a.tobytes()).hexdigest()


def copy_demos(runtime: Path, task: str, n: int, out: Path) -> dict:
    """The first ``n`` experts of the source task (official manifest order) -> ``out/demo_k``."""
    src_root = runtime / "reference-demos" / "dexjoco" / SOURCE_TASK[task]
    official = json.loads((src_root / "manifest.json").read_text())
    videos = (("videos/ego.mp4", *VIDEO_FILES[1:]) if task == "bimanual_microwave_cook" else VIDEO_FILES)
    names = official["experts"][:n]
    if len(names) < n:
        raise SystemExit(f"{src_root}: only {len(names)} experts")
    out.mkdir(parents=True)
    visible, operator = [], []
    for k, name in enumerate(names, 1):
        src, dst = src_root / "experts" / name, out / f"demo_{k}"
        expected = official["files"][name]
        # the source files we read must be the ones the official setup verified
        frames_index = json.loads((src / "frames" / "index.json").read_text())
        used = ["trajectory.npz", *videos, "frames/index.json", *(f["file"] for f in frames_index["frames"])]
        checked = {}
        for rel in used:
            got = sha256(src / rel)
            if expected.get(rel) != got:
                raise SystemExit(f"{src / rel}: sha256 {got} does not match the official manifest")
            checked[rel] = got
        with np.load(src / "trajectory.npz") as z:
            state = np.asarray(z["state"])
            T = len(state)
            arrays = {"state": state.reshape(T, -1)[:, :46].copy(),  # proprio only; columns 46: are simulator state
                      "action": np.asarray(z["action"]), "action_rotvec": np.asarray(z["action_rotvec"]),
                      "timestamp": np.asarray(z["timestamp"])}
            assert set(z.files) == {"state", "action", "action_rotvec", "timestamp"}, z.files
        dst.mkdir()
        np.savez_compressed(dst / "trajectory.npz", **arrays)
        for rel in [*videos, *(f["file"] for f in frames_index["frames"])]:
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / rel, dst / rel)
        (dst / "frames" / "index.json").write_text(json.dumps(
            {"camera": frames_index.get("camera"), "frames": frames_index["frames"]}, indent=2) + "\n")
        files = {p.relative_to(dst).as_posix(): sha256(p) for p in sorted(dst.rglob("*")) if p.is_file()}
        source_id = json.loads((src / "episode.json").read_text()).get("source", name)
        row = {"name": dst.name, "steps": T, "source": source_id,
               "arrays": {k: {"shape": list(v.shape), "dtype": str(v.dtype), "sha256": array_sha(v)}
                          for k, v in arrays.items()},
               "files": files}
        visible.append(row)
        operator.append({**row, "source_dir": str(src), "source_sha256_checked": checked,
                         "source_state_shape": list(state.shape)})
    common = {"schema": "newstruct_demos_v1", "task": task,
              "recorded_on": f"{SOURCE_TASK[task]} (the official, narrow layouts)",
              "dataset": official.get("dataset"), "revision": official.get("revision"),
              "contents": {
                  "trajectory.npz": "state (T,46) proprio, action (T,46), action_rotvec (T,44), timestamp (T,)",
                  "videos/": ("ego.mp4 (scene camera), wrist_left.mp4, wrist_right.mp4" if task == "bimanual_microwave_cook" else "random_camera.mp4 (scene camera), wrist_left.mp4, wrist_right.mp4"),
                  "frames/": "keyframes of the scene camera; index.json gives each one's step"},
              "camera_calibration": "none: the source recordings carry no camera calibration"}
    (out / "MANIFEST.json").write_text(json.dumps({**common, "demos": visible}, indent=1) + "\n")
    return {**common, "source_task_dir": str(src_root), "source_manifest_sha256": sha256(src_root / "manifest.json"),
            "dropped": ["trajectory.npz state columns 46: (simulator object/scene state)",
                        "replay.zarr (simulator replay arrays)", "episode.json (replay verification)"],
            "demos": operator}


def parse_sim(sim: str, variant: str = "n0"):
    """'full' | 'none' | 'budget:<N>' -> (mode, N or None); a drill variant: 'full' | 'steps:<N>'; a real-mode
    variant: 'steps:<N>'."""
    if variant in REAL:
        if sim.startswith("steps:") and sim[6:].isdigit() and variant != "d3":
            return "steps", int(sim[6:])
        if sim.startswith("units:") and re.fullmatch(r"[0-9]+(\.[0-9]+)?", sim[6:]) and re.search(r"[1-9]", sim[6:]):
            return "units", sim[6:]  # kept as written: "24" stays 24
        raise SystemExit(f"--sim of variant {variant} must be {'units:<U>' if variant == 'd3' else 'steps:<N> or units:<U>'} (got {sim!r})")
    if variant in DRILL:
        if sim == "full":
            return sim, None
        if sim.startswith("steps:") and sim[6:].isdigit():
            return "steps", int(sim[6:])
        raise SystemExit(f"--sim of variant {variant} must be full or steps:<N> (got {sim!r})")
    if sim in ("full", "none"):
        return sim, None
    if sim.startswith("budget:") and sim[7:].isdigit():
        return "budget", int(sim[7:])
    raise SystemExit(f"--sim must be full, none or budget:<N> (got {sim!r})")


# --sim units:<U>: the exact texts of skill/SKILL_REAL.md that speak of a budget in control steps (each must occur once);
# the new texts are the blocks of skill/UNIT_BLOCKS.md
UNIT_OLD = {
    "DESC": ("under a budget of <<BUDGET>> control steps<<DESC>>.", "under a budget of <<BUDGET>> whole-episode rollout units<<DESC>>."),
    "SERVICE": ("It runs your program on layouts of the task's training range and answers in JSON. Every command is charged in\n"
                "control steps:\n\n| what | charged |\n|---|---|\n| motion | 1 per control step your program ran |\n"
                "| scene reset or restore by the operator | 500 + 300 per object moved (a new layout moves every object) |\n"
                "| `robot.observe()` (each call of your program; `ground.locate` usually makes one) | 15, at most 40 calls per episode |\n"
                "| operator label of a whole run (`--label`) | 150 |\n\n"
                "**Budget: at most <<BUDGET>> control steps for the whole session**, all charges included. Every reply carries its\n"
                "`charge` (`motion`, `operator`, `observe`, `label`), `charged_steps`, and `budget` (`total_steps`, `used_steps`,\n"
                "`remaining_steps`); `rm.py ping` shows what is left without spending anything. A request is admitted only when its\n"
                "upper bound fits in what is left; a refused request costs nothing. Plan the budget: the whole episodes of the last\n"
                "workflow steps must still fit.\n", None),
    "RESTORE": ("- A restore costs what a reset costs (500 + 300 per object moved). A segment trial saves the motion steps of the\n"
                "  phases before it, not the operator's time.\n", None),
    "CMD": ("rm.py tune --program code/ns --steps 30000 [--segments", "rm.py tune --program code/ns --allowance-units 5 [--segments"),
    "TUNE_HEAD": ("`rm.py tune --program code/ns --steps N` spends at most N control steps (operator, observation and label charges\n"
                  "included, and never more than is left of the budget) on trials that it chooses itself:\n", None),
    "TUNE_LABELS": ("- **Labels and the `checks` table.** `tune` asks the operator for labels by itself (150 steps each, plus the run):\n", None),
    "TUNE_REPLY": ("  `labels`, `checks`, `advisory`, `stopped` (`allowance`, `threshold`, `nothing left to try`).\n", None),
    "SEARCH_UNITS": ("- **Units.** With rest boundaries", "- **Search units.** With rest boundaries"),
}
# tools/rm.py with ``tune --allowance-units``: exact replacements (each must occur once)
UNIT_RM = (
    ("    python3 rm.py tune   --program code/ns --steps 30000 [--segments", "    python3 rm.py tune   --program code/ns --allowance-units 5 [--segments"),
    ('    ap.add_argument("--steps", type=int, help="tune: the allowance of this call in control steps")\n',
     '    ap.add_argument("--steps", type=int, help="tune: a second limit of this call in control steps (optional)")\n'
     '    ap.add_argument("--allowance-units", type=float, help="tune: the allowance of this call in rollout units")\n'),
    ('        if not a.steps:\n            ap.error("tune needs --steps <control steps>")\n        req.update(steps=a.steps, ',
     '        if not a.allowance_units:\n            ap.error("tune needs --allowance-units <rollout units>")\n'
     '        req.update(allowance_units=a.allowance_units, steps=a.steps, '),
)


def unit_blocks() -> dict:
    """The blocks of skill/UNIT_BLOCKS.md (``<<BEGIN KEY>>`` ... ``<<END>>``)."""
    parts = {}
    for block in (HERE / "skill" / "UNIT_BLOCKS.md").read_text().split("<<BEGIN ")[1:]:
        key, body = block.split(">>\n", 1)
        parts[key] = body.split("<<END>>\n", 1)[0]
    return parts


def d3_blocks() -> dict:
    """The blocks of skill/D3_BLOCKS.md (``<<BEGIN KEY>>`` ... ``<<END>>``)."""
    parts = {}
    for block in (HERE / "skill" / "D3_BLOCKS.md").read_text().split("<<BEGIN ")[1:]:
        key, body = block.split(">>\n", 1)
        parts[key] = body.split("<<END>>\n", 1)[0]
    return parts


# variant d3: the spec row of the program table (exact text, once); every other text of the segment contract is a block
D3_OLD = (("ordered phases `{name, primitive, args, check, rest, retries, on_fail}`; final `success` check",
           "ordered phases `{name, primitive, args, check, rest, after_move, hard, retries, on_fail}`; final `success` check"),
          ("- **Nothing tells you whether the task was done**, except an operator's label that you ask for and pay for.",
           "- **Nothing tells you whether the task was done**, except an operator's label of a whole run that you ask for and pay for,\n"
           "  and the operator's judgement of how many of the task's moves are done (`progress`), which comes with every whole\n"
           "  run and every segment rollout."))


def unit_real_text(text: str, variant: str) -> str:
    """skill/SKILL_REAL.md for a budget in rollout units: every text of UNIT_OLD replaced (exact, once)."""
    b, base = {**unit_blocks(), **d3_blocks()}, REAL_DEMO.get(variant, variant)
    key = {"w0": "W0", "d0r": "D0R", "d1r": "D1R", "d3": "D3"}[base]
    new = {"SERVICE": b[f"SERVICE_{key}"], "RESTORE": b["RESTORE_D0R"], "TUNE_HEAD": b["TUNE_HEAD_D1R"],
           "TUNE_LABELS": b["TUNE_LABELS_D1R"], "TUNE_REPLY": b["TUNE_REPLY_D1R"]}
    for name, (old, repl) in UNIT_OLD.items():
        assert text.count(old) == 1, f"SKILL_REAL.md: the text for a unit budget changed ({name}: {old[:50]!r})"
        text = text.replace(old, repl if repl is not None else new[name])
    return text


def unit_rm_text(text: str) -> str:
    for old, new in UNIT_RM:
        assert text.count(old) == 1, f"tools/rm.py: the text for a unit budget changed ({old[:50]!r})"
        text = text.replace(old, new)
    return text


def demo_real_text(text: str, variant: str, task: str) -> str:
    """skill/SKILL_REAL.md for a real-mode variant WITH demonstrations: exact replacements (each text must occur once)
    of the sentence that says there are none, the file table, the brief step, the description, plus the no-gate
    paragraph at the top (skill/DEMO_BLOCKS.md)."""
    b = demo_blocks()
    facts = demo_facts(task)
    old_title = "# Learning on a robot you can only see through its cameras\n\n"
    old_intro = ("You learn a controller for a bimanual task that must work on a WIDE range of object layouts. This session has no\n"
                 "demonstrations: you have only the task text (`TASK.md`) and the goal images it names. Your motions are generated by\n"
                 "your own object-relative program for the layout at hand.\n")
    old_desc = "A five-block object-relative program built from the task text and goal images, practised"
    old_have = "| `template/ns/` | an empty five-block program |\n"
    old_step = ("1. **Before episode 1: the brief.** Read `TASK.md` and look at the goal images; run `rm.py info`. Write\n"
                "   `memory/BRIEF.md`: the sub-goals in order, which hand does what, what \"done\" looks like in the cameras, the\n"
                "   checks<<BRIEFREST>>, and a parameter table (hand-set values with a wide `std` and a `range`).\n")
    new_intro = ("You learn a controller for a bimanual task that must work on a WIDE range of object layouts (positions and\n"
                 "orientations far beyond the demonstrations).\n\n" + b["REAL_INTRO"] + "\n" + (("\n" + facts + "\n") if facts else ""))
    for old, new in ((old_title, old_title + nogate_paragraph(variant) + "\n\n"), (old_intro, new_intro),
                     (old_desc, b["REAL_DESC"] + ", practised"), (old_have, b["REAL_HAVE_ROWS"] + "\n" + old_have),
                     (old_step, b["REAL_BRIEF"] + "\n")):
        assert text.count(old) == 1, f"SKILL_REAL.md: the text for a demo variant changed ({old[:50]!r})"
        text = text.replace(old, new)
    return text


def real_skill_text(variant: str, skill_dir: str, sim: str, cap: int = OFFICIAL_CAP, task: str = "",
                    python: str = "") -> str:
    """SKILL.md of a real-mode variant from skill/SKILL_REAL.md: every token <<KEY>> is the block KEY_<VARIANT>
    (d1r: else KEY_D0R), or nothing. ``cap``: the task's episode cap; another one than 1500: ``LONG_TEXT``."""
    mode, budget = parse_sim(sim, variant)
    text = (HERE / "skill" / "SKILL_REAL.md").read_text()
    if mode == "units":  # a budget in whole-episode rollout units (skill/UNIT_BLOCKS.md)
        text = unit_real_text(text, variant)
    if cap != OFFICIAL_CAP:
        seconds = f"{cap * 0.02:g}"
        for old, new in LONG_TEXT:
            assert text.count(old) == 1, f"SKILL_REAL.md: the text of a longer task changed ({old[:50]!r})"
            text = text.replace(old, new.format(cap=cap, seconds=seconds,
                                                paragraph=("" if task in ("bimanual_microwave_cook", "bimanual_block_stack6") else LONG_PARAGRAPH.format(cap=cap, seconds=seconds))))
    if variant in REAL_DEMO and demo_count(variant, task):  # with demonstrations: the intro, the file table, the brief step and the no-gate paragraph
        text = demo_real_text(text, variant, task)
    if variant == "d3":  # the segment contract of Drill v3: the spec row, and the blocks of skill/D3_BLOCKS.md
        for old, new in D3_OLD:
            assert text.count(old) == 1, f"SKILL_REAL.md: the text for d3 changed ({old[:50]!r})"
            text = text.replace(old, new)
        text = text.rstrip("\n") + "\n" + (HERE / "skill" / ("D3_STACK_BLOCKS.md" if task == "bimanual_block_stack6" else "D3_BLOCKS.md")).read_text()
    if task == "bimanual_block_stack6" and variant == "d3":
        text = text.replace("after_move", "after_layers").replace("task's moves", "task's layers")
    parts = {}
    for block in text.split("<<BEGIN ")[1:]:
        key, body = block.split(">>\n", 1)
        parts[key] = body.split("<<END>>\n", 1)[0].rstrip("\n")
    out = text.split("<<BEGIN ", 1)[0]
    fill = {"NAME": NAME.format(variant), "SKILLDIR": skill_dir, "BUDGET": str(budget)}
    if variant in REAL_DEMO and demo_count(variant, task):
        fill.update({"PY": python, "DEMOLIST": " ".join(f"{skill_dir}/demos/demo_{k}/" for k in range(1, 4))})
    base = REAL_DEMO.get(variant, variant)
    order = {"w0": ("W0",), "d0r": ("D0R",), "d1r": ("D1R", "D0R"), "d3": ("D3",)}[base]
    for key in sorted({k.rsplit("_", 1)[0] for k in parts}):
        fill[key] = next((parts[f"{key}_{v}"] for v in order if f"{key}_{v}" in parts), "")
    for _ in range(3):
        for key, value in fill.items():
            if value:
                out = out.replace(f"<<{key}>>", value)
            else:
                out = out.replace(f"<<{key}>>\n\n", "").replace(f"<<{key}>>\n", "").replace(f"<<{key}>>", "")
    assert "<<" not in out, out[out.index("<<"):][:80]
    for bad in ("{{", "{%", "{#"):  # RAX renders skill markdown with Jinja
        assert bad not in out, bad
    for bad in ("ns.py", "drill.py", "official_success"):
        assert bad not in out, f"real-mode SKILL.md mentions {bad!r}"
    if cap != OFFICIAL_CAP:
        for bad in ("1500", "(30 s)"):
            assert bad not in out, f"SKILL.md of a task with a {cap}-step episode mentions {bad!r}"
    lines = _load(HERE.parent.parent / "newstruct" / "cap_lines.py", "build_skill_cap_lines_obs")
    if lines.obs_cap(cap) != lines.OBS_CAP:  # a longer episode allows more observe calls (cap_lines.obs_cap)
        old = f"at most {lines.OBS_CAP} calls per episode"
        assert out.count(old) == 1, f"SKILL.md: the observe limit is said {out.count(old)} times"
        out = out.replace(old, f"at most {lines.obs_cap(cap)} calls per episode")
    if base == "w0":
        for bad in ("stage", "trial", "tune", "segment", "rest boundar"):
            assert bad not in out, f"{variant} SKILL.md mentions {bad!r}"
    if variant == "d0r":
        assert "tune" not in out, "d0r SKILL.md mentions tune"
    if variant == "d3":
        assert "tune" not in out and "rm.py ledger" not in out, "d3 SKILL.md mentions tune or the ledger command"
        assert "stops at the first failed check" not in out and "stop at the first failed check" not in out, \
            "d3 SKILL.md says a trial stops at the first failed check"
        assert ("after_layers" if task == "bimanual_block_stack6" else "after_move") in out and "operator's judgement" in out
    if mode == "units":
        for bad in ("control steps for the whole session", "total_steps", "--steps 30000", "150 steps each"):
            assert bad not in out, f"unit-budget SKILL.md mentions {bad!r}"
        assert f"under a budget of {budget} whole-episode rollout units" in out and \
            f"at most {budget} whole-episode rollout units" in out
    if variant in REAL_DEMO and demo_count(variant, task):
        assert "no demonstrations" not in out and "has no demonstrations" not in out, "a demo variant says it has no demos"
        assert out.count("replaces step 1 of the workflow in `AGENTS.md`") == 1
    return out


# Sentences of the k1 blocks that must be word for word in the d3 text (whitespace aside): the advice itself.
K1_SAME = (
    "a check on a held object is computed from a partly hidden object (the fingers cover part of it, and on a measured "
    "reference program the perceived centre of a held disk was about 30 mm off, so a 20 mm check on it failed on 76 to 88 "
    "percent of the runs in which the move succeeded); a tolerance chosen when poses were exact is too tight for your own "
    "perception; a check that tests a pose you cannot see well tests your perception, not the move.",
    "and repair or relax that check before you change parameters.** While an object is in the hand, prefer its pose from "
    "proprioception (the flange pose plus the grasp offset you commanded) to the camera.",
    "so a disk that `ground.locate` does not see at the survey must be reported as missing (leave it out of `world`, let the "
    "survey's `seen` check fail and the phase retry), not filled in from the last world it saw and not raised as a `KeyError`.",
    "Then run three or four whole episodes with `--label` (`rm.py batch --draw 4 --seed <s> --label`) and",
    "Keep about a third of the budget for steps 6 and 7.",
)


def local_blocks(text: str, local: bool) -> str:
    """Resolve the markers of success-first-v4 in a guidance file: ``<<LOCAL: a || b>>`` becomes ``a`` in a build with
    local practice (d3) and ``b`` in a whole-episode build (w3). Everything outside the markers is common to both."""
    def pick(m):
        a, _, b = m.group(1).partition("||")
        chosen = (a if local else b).strip()
        return chosen + (" " if chosen and m.group(2) else "")   # a marker inside a line keeps the words apart
    out = re.sub(r"<<LOCAL:(.*?)>>(?=(\S)?)", pick, text, flags=re.S)
    if "<<LOCAL" in out or ">>" in out:
        raise ValueError("unresolved LOCAL marker")
    return out


# success-first-v4 on w3: the sentences of the shared guidance files that name local practice, and their whole-episode form
W3_GUIDANCE = {
    "GATED_EXECUTION.md": [
        ("before dispatch, including in restored-state trials.", "before dispatch."),
        ("stop even in d3 advisory practice.", "stop."),
        ("early; use fresh full-prefix/whole runs by about 6 units, then after material strategy changes. Saved "
         "states are useful diagnostics, not proof that previous phases will produce those states. Do not chase "
         "one isolated success on every segment before checking transfer.",
         "early; check the whole program again after material strategy changes."),
        ("promote one restored-state success into a general rule.", "promote one success into a general rule."),
    ],
    "RETRY.md": [
        ("Use existing stage/trial commands and a valid stored rest state for a later tool call.",
         "A later tool call starts a new episode."),
        ("stops the rollout. This stops even an advisory d3 segment.", "stops the rollout."),
    ],
    "RETRY_GRASP_FIRST.md": [
        ("Do not substitute legacy `retries`, repeated `trial` calls, or repeated whole episodes",
         "Do not substitute legacy `retries` or repeated whole episodes"),
        ("exhausted retry stops even an otherwise advisory d3 segment.", "exhausted retry stops the run."),
    ],
    "experience/WORKFLOW.md": [
        ("Repair the prerequisite or use a valid available segment start before spending more",
         "Repair the prerequisite before spending more"),
    ],
}


def replace_once(text: str, pairs, where: str) -> str:
    """Replace each (old, new) exactly once; ``old`` matches across line breaks (any whitespace run for a space)."""
    for old, new in pairs:
        pat = re.compile(r"\s+".join(re.escape(w) for w in old.split(" ")))
        if len(pat.findall(text)) != 1:
            raise ValueError(f"{where}: expected exactly one {old[:50]!r}, found {len(pat.findall(text))}")
        text = pat.sub(lambda m: new, text)
    return text


def skill_extra(text: str, variant: str, extra: str) -> str:
    """``NEWSTRUCT_SKILL_EXTRA=k1`` on a w3 build: the advice of the d3 text that is not about d3's commands, put into
    the whole-episode text (skill/K1_BLOCKS.md), so that a d3 and a w3 text differ in the commands and the segment
    contract only. Refused for any other variant or value."""
    if extra != "k1" or variant != "w3":
        raise SystemExit(f"NEWSTRUCT_SKILL_EXTRA={extra!r} with variant {variant}: only k1 on w3 is defined")
    raw = (HERE / "skill" / "K1_BLOCKS.md").read_text()
    b = {blk.split(">>\n", 1)[0]: blk.split(">>\n", 1)[1].split("<<END>>\n", 1)[0] for blk in raw.split("<<BEGIN ")[1:]}
    norm = lambda t: " ".join(t.split())
    d3_text = norm((HERE / "skill" / "D3_BLOCKS.md").read_text())
    added = norm(b["K1_CHECKS"] + b["K1_FIRST"] + b["K1_RESERVE"])
    for sentence in K1_SAME:
        assert norm(sentence) in d3_text, f"k1: not in the d3 text any more: {sentence[:60]!r}"
        assert norm(sentence) in added, f"k1: not in K1_BLOCKS.md: {sentence[:60]!r}"
    for key in ("CHECKS", "FIRST"):  # whole lines after a whole-line anchor
        anchor = b[f"K1_{key}_AFTER"]
        assert text.count(anchor) == 1, f"k1: the w3 text changed ({anchor[:50]!r})"
        text = text.replace(anchor, anchor + b[f"K1_{key}"], 1)
    anchor = b["K1_RESERVE_AFTER"].rstrip("\n")  # a sentence appended to the anchor's line
    assert text.count(anchor + "\n") == 1, f"k1: the w3 text changed ({anchor[:50]!r})"
    return text.replace(anchor + "\n", anchor + b["K1_RESERVE"].rstrip("\n") + "\n", 1)


def skill_text(variant: str, task: str, skill_dir: str, python: str, sim: str = "full",
               cap: int = OFFICIAL_CAP) -> str:
    if variant in REAL:
        return real_skill_text(variant, skill_dir, sim, cap, task, python)
    mode, budget = parse_sim(sim, variant)
    text = (HERE / "skill" / (f"SKILL_{variant.upper()}.md" if variant in DRILL else "SKILL.md")).read_text()
    parts = {}
    for block in text.split("<<BEGIN ")[1:]:
        key, body = block.split(">>\n", 1)
        parts[key] = body.split("<<END>>\n", 1)[0]
    head = text.split("<<BEGIN ", 1)[0]
    n = N_DEMOS[variant]
    with_demos = n > 0
    fill = {
        "NAME": NAME.format(variant),
        "SKILLDIR": skill_dir,
        "PY": python,
        "NDEMOS": {0: "no demonstrations", 1: "one demonstration", 3: "three demonstrations"}[n],
        "DEMOLIST": " ".join(f"{skill_dir}/demos/demo_{k}/" for k in range(1, n + 1)),
    }
    for key in ("DESCRIPTION", "INTRO", "HAVE", "BRIEFSTEP", "CALIBSTEP"):
        if variant not in DRILL:  # a drill variant's text has no demo paragraphs
            fill[key] = parts[f"{key}_{'DEMOS' if with_demos else 'NODEMOS'}"].rstrip("\n")
    fill["BUDGET"] = str(budget) if budget is not None else ""
    for key in sorted({k.rsplit("_SIM_", 1)[0] for k in parts if "_SIM_" in k}):
        name = f"{key}_SIM_{mode.upper()}"
        if name not in parts and mode == "budget":
            name = f"{key}_SIM_FULL"
        fill[key] = parts[name].rstrip("\n") if name in parts else ""  # none: missing = nothing
    out = head
    for _ in range(3):  # paragraphs may hold tokens themselves
        for key, value in fill.items():
            if value:
                out = out.replace(f"<<{key}>>", value)
            else:  # an empty paragraph takes its own line (and the blank line after it) with it
                out = out.replace(f"<<{key}>>\n\n", "").replace(f"<<{key}>>\n", "").replace(f"<<{key}>>", "")
    assert "<<" not in out, out[out.index("<<"):][:80]
    for bad in ("{{", "{%", "{#"):  # RAX renders skill markdown with Jinja
        assert bad not in out, bad
    if mode == "none":
        for bad in ("ns.py", "simulat", "solve", "sens ", "`sens`", "batch", "rollout", "service"):
            assert bad not in out.lower(), f"--sim none SKILL.md mentions {bad!r}"
    if cap != OFFICIAL_CAP:  # n0 without the simulator on a task with its own episode (the only non-real build of one)
        seconds = f"{cap * 0.02:g}"
        for old_text, new_text in LONG_TEXT_N0:
            assert old_text in out, f"SKILL.md: the text of a longer task changed ({old_text[:50]!r})"
            out = out.replace(old_text, new_text.format(cap=cap, seconds=seconds))
        marker = "\n## What this skill gives you"
        assert out.count(marker) == 1
        extra = ""
        if variant == "n3":  # with demonstrations: what they show of this task
            facts = demo_facts(task)
            assert facts, f"no statement of what the demonstrations show of {task} (skill/DEMO_BLOCKS.md FACTS_{task})"
            extra = facts + "\n\n"
            title = "# Learning with demonstrations as structure and priors\n\n"
            assert out.count(title) == 1
            out = out.replace(title, title + nogate_paragraph("n3") + "\n\n", 1)
        out = out.replace(marker, "\n" + extra + LONG_PARAGRAPH.format(cap=cap, seconds=seconds) + "\n" + marker, 1)
        for bad in ("1500", "(30 s)"):
            assert bad not in out, f"SKILL.md of a task with a {cap}-step episode mentions {bad!r}"
    return out


def build(runtime: Path, task: str, variant: str, out_root: Path, imprint: Path, manifest_dir: Path,
          sim: str = "full") -> Path:
    if task not in SOURCE_TASK or variant not in N_DEMOS:
        raise SystemExit(f"unknown task/variant {task} {variant}")
    if variant == "d3" and task not in D3_TASKS:
        raise SystemExit(f"d3 (judged segment practice) needs a task-level definition of progress, which exists for "
                         f"{', '.join(D3_TASKS)} only; {task} has none")
    if task == "bimanual_block_stack6" and demo_count(variant, task):
        raise SystemExit("Block stacking has no expert demonstrations; use zero-demo d1r or judged d3")
    mode, _ = parse_sim(sim, variant)
    cap = task_cap(imprint, task)
    if cap != OFFICIAL_CAP and variant not in REAL and not (variant in ("n0", "n3") and mode == "none"):
        raise SystemExit(f"{task} has its own episode of {cap} steps: only the real-mode variants "
                         f"({', '.join(REAL)}) and n0 / n3 with --sim none are built for it")
    if cap != OFFICIAL_CAP and (variant in REAL_DEMO or variant == "n3") and not demo_facts(task) and task not in ("bimanual_microwave_cook", "bimanual_block_stack6"):
        raise SystemExit(f"{task}: no statement of what the demonstrations show of it (skill/DEMO_BLOCKS.md)")
    name = NAME.format(variant)
    out = out_root / name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    ns = imprint / "newstruct"
    python = str((runtime / "envs" / "dexjoco" / "bin" / "python").resolve().parent / "python")
    text = skill_text(variant, task, f".agents/skills/{name}", python, sim, cap)
    extra = os.environ.get("NEWSTRUCT_SKILL_EXTRA", "")
    if extra:
        text = skill_extra(text, variant, extra)
    experience = os.environ.get("NEWSTRUCT_EXPERIENCE", "")
    retry = os.environ.get("NEWSTRUCT_RETRY", "")
    if retry not in ("", "1"):
        raise ValueError("NEWSTRUCT_RETRY must be empty or 1")
    if retry:
        if variant not in REAL:
            raise ValueError("NEWSTRUCT_RETRY is supported for real-mode variants only")
        shutil.copyfile(HERE / "skill" / "RETRY.md", out / "RETRY.md")
        text += "\n## Local physical recovery\n\nRead `RETRY.md` here before adding a phase recovery/retry policy.\n"
    retry_guidance = os.environ.get("NEWSTRUCT_RETRY_GUIDANCE", "")
    if retry_guidance and retry_guidance != "manual-flex32-v2":
        if retry_guidance not in ("grasp-first-v1", "gated-v2", "fresh-success32-v1", "general-practice32-v2", "manual-rest32-v1", "manual-general32-v1", "success-first-v3", "success-first-v4", "success-first-v5", "capability-v1", "assembly-repair-v1", "assembly-repair-v2", "assembly-repair-v3", "assembly-repair-v4", "assembly-repair-v5") or not retry:
            raise ValueError("NEWSTRUCT_RETRY_GUIDANCE requires retry=1 and a supported retry guidance version")
        shutil.copyfile(HERE / "skill" / "RETRY_GRASP_FIRST.md", out / "RETRY_GRASP_FIRST.md")
        text = ("## Session priority: physical grasp recovery before reset\n\n"
                "Read `RETRY.md` and `RETRY_GRASP_FIRST.md` before writing the first manipulation program. "
                "Implement checked, pose-adaptive recovery and retry of complete acquisition phases early. "
                "Do not carry with a confirmed empty hand or retry placement after release.\n\n" + text)
    if retry_guidance in ("gated-v2", "fresh-success32-v1", "general-practice32-v2", "manual-rest32-v1", "manual-general32-v1", "success-first-v3", "success-first-v4", "success-first-v5", "capability-v1", "assembly-repair-v1", "assembly-repair-v2", "assembly-repair-v3", "assembly-repair-v4", "assembly-repair-v5"):
        shutil.copyfile(HERE / "skill" / "GATED_EXECUTION.md", out / "GATED_EXECUTION.md")
        text = ("## Required execution contract for this session\n\n"
                "Read `GATED_EXECUTION.md` first. Use spec execution_contract=gated-v1 from the first program. "
                "Its necessary-state gates supersede d3's advisory-check rule.\n\n" + text)
    if retry_guidance in ("fresh-success32-v1", "general-practice32-v2", "manual-rest32-v1", "manual-general32-v1"):
        if (variant != "d1r3" and not (task == "bimanual_block_stack6" and variant in ("d1r", "d3") and retry_guidance == "manual-general32-v1")) or sim != "units:24" or os.environ.get("NEWSTRUCT_PROGRAM_SEED"):
            raise ValueError("fresh-success32-v1 requires fresh d1r3 units:24 without a program seed")
        old = "frozen bundle, not to adjust the program."
        if text.count(old) != 1:
            raise ValueError("native rehearsal instruction changed; review before launch")
        text = text.replace(old, "current candidate, diagnose failures and improve the next registered candidate.")
        text = text.replace("keep the exploration episodes for rehearsals of the frozen bundle.",
                            "use exploration rehearsals for candidate diagnosis, correction and final validation.")
        shutil.copyfile(HERE / "skill" / "SUCCESS_FIRST_FRESH_32.md", out / "SUCCESS_FIRST.md")
        text = "Read SUCCESS_FIRST.md first for this fresh session's budget and connected validation protocol.\n\n" + text
    if retry_guidance in ("general-practice32-v2", "manual-rest32-v1", "manual-general32-v1"):
        shutil.copyfile(HERE / "skill" / "GENERAL_PRACTICE.md", out / "GENERAL_PRACTICE.md")
        text = "Read GENERAL_PRACTICE.md for strategy selection, recoverable failures and meaningful local practice.\n\n" + text
    if retry_guidance in ("manual-rest32-v1", "manual-general32-v1"):
        if retry_guidance == "manual-rest32-v1" and task != "bimanual_assembly_random":
            raise ValueError("manual-rest32-v1 is scoped to official assembly")
        if task == "bimanual_block_stack6" and variant in ("d1r", "d3"):
            text = "> **Manual exploration is enabled.** Read SUCCESS_FIRST.md first. Use the native manual-robot-control skill for observed exploration before or while developing your program.\n\n" + text
        else:
            paragraph = nogate_paragraph(variant).replace(
                "keep the exploration episodes for rehearsals of the frozen bundle.",
                "use exploration rehearsals for candidate diagnosis, correction and final validation.")
            if text.count(paragraph) != 1:
                raise ValueError("manual-control prohibition changed; audit the complete skill")
            text = text.replace(paragraph, "> **Manual exploration is enabled.** Read SUCCESS_FIRST.md first. "
                                "Use the native manual-robot-control skill to obtain a connected success before automation.")
        if retry_guidance == "manual-general32-v1":
            text = text.replace("to obtain a connected success before automation.",
                                "for observed exploration before or while developing your program.")
            shutil.copyfile(HERE / "skill" / "MANUAL_GENERAL_32.md", out / "SUCCESS_FIRST.md")
            if task == "bimanual_block_stack6":
                path = out / "SUCCESS_FIRST.md"
                path.write_text(path.read_text().replace("public task, demonstrations and empty program template", "public task, goal image and empty program template").replace("observations and demonstrations", "observations").replace("task, demonstrations\nand observed contact states", "task and observed contact states"))
            gated = out / "GATED_EXECUTION.md"
            gated.write_text(gated.read_text().replace("Stable board/peg anchors", "Stable scene anchors"))
        else:
            shutil.copyfile(HERE / "skill" / "MANUAL_REST_32.md", out / "SUCCESS_FIRST.md")
        text = text.replace("The service is the only simulator access you have;",
                            "Native manual-robot-control and this practice service are your robot interfaces;")
    if task in ("bimanual_assembly_random", "bimanual_microwave_cook", "bimanual_block_stack6"):
        # Correct inherited wide-task claims, rather than appending a contradictory note.
        text = text.replace("a WIDE range of object layouts (positions and\norientations far beyond the demonstrations)",
                            "the official original distribution of object layouts")
        text = text.replace("a WIDE range of object layouts", "the official original distribution of object layouts")
        text = text.replace("as motion: that fails on wide layouts.", "as motion under this program protocol.")
        text = text.replace("- **Every scene reset is done by an operator**: it costs robot time, and the objects end up about 1 cm and 5 degrees\n"
                            "  from where the layout says. No two runs of \"the same layout\" are identical.",
                            "- **Scene resets use the official seeded distribution**, with no additional placement noise.\n"
                            "  Operator reset/restore costs are recorded separately; a repeated seed repeats its initial layout.")
        text = text.replace("on the official, narrow layouts", "on the official layouts")
        text = text.replace("where they were, with the operator's placement error,", "where they were, without extra pose noise,")
        text = text.replace("each restore differs a little, so repeats tell you how reliable the\n  segment is.", "a repeated saved state tests execution repeatability; use different stored layouts to test generalization.")
        if task in ("bimanual_microwave_cook", "bimanual_block_stack6"):
            # Remove old task examples; do not prescribe a replacement decomposition.
            text = re.sub(r"- \*\*What was measured about it\*\*.*?(?=- \*\*What it cannot do)", "", text, flags=re.S)
            text = re.sub(r"\bwide\b", "broad", text, flags=re.I)
            if task == "bimanual_block_stack6":
                text = text.replace("The operator sets a layout up with placement error, so repeating a\n  layout gives a similar scene, not the same one.", "A repeated seed repeats the initial layout, without extra placement noise.")
                text = text.replace("official original distribution", "registered narrow distribution").replace("official seeded distribution", "registered seeded distribution")
                text += f"\n## Task distribution\n\nThis custom task has {cap} control steps and narrow seeded layouts, with no appearance randomization or extra restore noise. No expert demonstrations are supplied.\n"
            else:
                text += "\n## Official task distribution\n\nThis task uses rand_obj with 1100 control steps. Resets use the official seeded distribution.\n"
        else:
            text += ("\n## Official task distribution\n\n"
                 "This task uses the official original rand_full assembly distribution. Practice resets use "
                 "the official seeded reset, without custom wide placement or extra operator pose noise. "
                 "The native whole-task limit remains 1500 control steps.\n")
    if retry_guidance in ("capability-v1", "assembly-repair-v1", "assembly-repair-v2", "assembly-repair-v3", "assembly-repair-v4", "assembly-repair-v5"):
        if variant != "d1r3" or sim != "units:72":
            raise ValueError("capability-v1 requires fresh d1r3 with units:72")
        old = "frozen bundle, not to adjust the program."
        if text.count(old) != 1:
            raise ValueError("native rehearsal instruction changed; review before launch")
        text = text.replace(old, "current candidate, diagnose failures and improve the next candidate.")
        text = text.replace("keep the exploration episodes for rehearsals of the frozen bundle.",
                            "use exploration rehearsals for diagnosis, correction and final validation.")
        gated = out / "GATED_EXECUTION.md"
        rules = gated.read_text().replace("Keep the same 8 native exploration episodes + 24 practice units.",
                                         "Use 24 native exploration episodes + 72 practice units.")
        rules = rules.replace("at least 4 practice units", "about 8 practice units").replace("the 24-unit budget", "the 72-unit budget")
        if retry_guidance == "assembly-repair-v5":
            rules = rules.replace("Use 24 native exploration episodes", "Use 40 native exploration episodes")
        gated.write_text(rules)
        shutil.copyfile(HERE / "skill" / "CAPABILITY_PILOT.md", out / "CAPABILITY_PILOT.md")
        text = "Read CAPABILITY_PILOT.md before development; it specifies this fresh session's budget and learning protocol.\n\n" + text
    program_seed_files = {}
    if retry_guidance in ("assembly-repair-v1", "assembly-repair-v2", "assembly-repair-v3", "assembly-repair-v4", "assembly-repair-v5"):
        seed_version = {"assembly-repair-v1": "v18", "assembly-repair-v2": "v30",
                        "assembly-repair-v3": "v42", "assembly-repair-v4": "v50", "assembly-repair-v5": "v59"}[retry_guidance]
        if task != "bimanual_assembly_wide":
            raise ValueError("assembly-repair-v1 is scoped to bimanual_assembly_wide")
        source = Path(os.environ.get("NEWSTRUCT_PROGRAM_SEED", "")).resolve()
        if not os.environ.get("NEWSTRUCT_PROGRAM_SEED") or not source.is_dir():
            raise ValueError("assembly-repair-v1 needs a pinned development-only seed package")
        expected = json.loads((source / "manifest.json").read_text())["files"]
        required = {seed_version + "/" + f for f in ("spec.json", "params.json", "ground.py", "verify.py", "primitives.py", "costs.py")}
        if not required <= set(expected):
            raise ValueError(f"incomplete {seed_version} seed")
        for name, digest in expected.items():
            rel = Path(name)
            origin = source / rel
            if rel.is_absolute() or ".." in rel.parts or origin.is_symlink() or not origin.is_file():
                raise ValueError("invalid seed path: " + name)
            if origin.stat().st_size > 2000000 or sha256(origin) != digest:
                raise ValueError("seed hash/size mismatch: " + name)
            dest = out / "seed-programs" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, dest)
            program_seed_files[name] = digest
        shutil.copyfile(source / "manifest.json", out / "seed-programs/manifest.json")
        repair_doc = {"v18": "ASSEMBLY_REPAIR.md", "v30": "ASSEMBLY_REPAIR_V2.md",
                      "v42": "ASSEMBLY_REPAIR_V3.md", "v50": "ASSEMBLY_REPAIR_V4.md",
                      "v59": "ASSEMBLY_REPAIR_V5.md"}[seed_version]
        shutil.copyfile(HERE / "skill" / repair_doc, out / "ASSEMBLY_REPAIR.md")
        # Replace the fresh-run paragraph rather than ship contradictory inheritance rules.
        (out / "CAPABILITY_PILOT.md").write_text(
            "This is a warm assembly continuation. ASSEMBLY_REPAIR.md replaces the fresh capability protocol.\n")
        gated = out / "GATED_EXECUTION.md"
        gated.write_text(gated.read_text().replace(
            "No other session's solution or numeric parameters\nare supplied; cross-session reuse remains an explicit versioned snapshot choice.",
            f"This session explicitly inherits {seed_version.upper()} development code and a versioned experience snapshot."))
        text = ("Read ASSEMBLY_REPAIR.md FIRST. It overrides conflicting fresh-start, native-budget and submission advice. "
                f"Start from seed-programs/{seed_version}, maintain the two inherited notebooks, and reserve the final eight native "
                "rehearsals for an unchanged candidate.\n\n" + text)
    if retry_guidance == "success-first-v3":
        if variant != "d3" or sim != "units:72":
            raise ValueError("success-first-v3 requires d3 with units:72")
        old = "frozen bundle, not to adjust the program."
        if text.count(old) != 1:
            raise ValueError("native-budget instruction changed; review before launch")
        text = text.replace(old, "current candidate, diagnose failures and improve the next registered candidate.")
        text = text.replace("keep the exploration episodes for rehearsals of the frozen bundle.",
                            "use exploration rehearsals for candidate diagnosis, correction and final validation.")
        gated = out / "GATED_EXECUTION.md"
        rules = gated.read_text().replace("Keep the same 8 native exploration episodes + 24 practice units.",
                                         "Use the 24 native exploration episodes + 72 practice units of this continuation.")
        rules = rules.replace("at least 4 practice units", "about 8 practice units").replace("the 24-unit budget", "the 72-unit budget")
        rules = rules.replace("No other session's solution or numeric parameters\nare supplied; cross-session reuse remains an explicit versioned snapshot choice.",
                              "This continuation explicitly inherits prior development programs and a versioned experience snapshot.")
        gated.write_text(rules)
        shutil.copyfile(HERE / "skill" / "SUCCESS_FIRST.md", out / "SUCCESS_FIRST.md")
        source = Path(os.environ.get("NEWSTRUCT_PROGRAM_SEED", "")).resolve()
        if not os.environ.get("NEWSTRUCT_PROGRAM_SEED") or not source.is_dir():
            raise ValueError("success-first-v3 needs an explicit development program seed")
        for candidate in ("v14", "v22"):
            dest = out / "seed-programs" / candidate
            dest.mkdir(parents=True)
            for filename in ("spec.json", "params.json", "ground.py", "verify.py", "primitives.py", "costs.py"):
                origin = source / candidate / filename
                if origin.is_symlink() or not origin.is_file() or origin.stat().st_size > 200000:
                    raise ValueError("invalid or oversized program seed file: " + str(origin))
                shutil.copyfile(origin, dest / filename)
                program_seed_files[candidate + "/" + filename] = sha256(origin)
        (out / "seed-programs" / "manifest.json").write_text(json.dumps(program_seed_files, indent=2))
        text = ("## Primary objective: complete the task before finalization\n\n"
                "Read `SUCCESS_FIRST.md` first; it overrides conflicting freeze/submission and native-budget advice below. "
                "Continue correcting failed candidates while useful budget remains. Initialise the inherited experience "
                "and inspect seed-programs before rebuilding a controller.\n\n" + text)
    if retry_guidance == "success-first-v5":
        # the second leg of a (D) session of prereg/2026-12-02_ywang_h7-claude-replicates.md: success-first-v3 (the text of
        # the Codex continuation) with 16 native episodes + 28 units and the first leg's OWN program directories
        # (NEWSTRUCT_PROGRAM_SEED: a package of make_continuation_seed.py, every file pinned in its manifest)
        if variant != "d3" or sim != "units:28" or task != "bimanual_hanoi7_wide":
            raise ValueError("success-first-v5 requires d3 with units:28 on bimanual_hanoi7_wide")
        if experience in ("", "general-v1"):
            raise ValueError("success-first-v5 needs the first leg's experience snapshot (NEWSTRUCT_EXPERIENCE)")
        old = "frozen bundle, not to adjust the program."
        if text.count(old) != 1:
            raise ValueError("native-budget instruction changed; review before launch")
        text = text.replace(old, "current candidate, diagnose failures and improve the next registered candidate.")
        text = text.replace("keep the exploration episodes for rehearsals of the frozen bundle.",
                            "use exploration rehearsals for candidate diagnosis, correction and final validation.")
        gated = out / "GATED_EXECUTION.md"
        rules = replace_once(gated.read_text(), [
            ("Keep the same 8 native exploration episodes + 24 practice units.",
             "Use the 16 native exploration episodes + 28 practice units of this continuation."),
            ("the 24-unit budget", "the 28-unit budget"),
            ("No other session's solution or numeric parameters\nare supplied; cross-session reuse remains an explicit versioned snapshot choice.",
             "This continuation explicitly inherits prior development programs and a versioned experience snapshot.")],
            "GATED_EXECUTION.md")
        gated.write_text(rules)
        shutil.copyfile(HERE / "skill" / "SUCCESS_FIRST_CONT.md", out / "SUCCESS_FIRST.md")
        source = Path(os.environ.get("NEWSTRUCT_PROGRAM_SEED", "")).resolve()
        if not os.environ.get("NEWSTRUCT_PROGRAM_SEED") or not (source / "manifest.json").is_file():
            raise ValueError("success-first-v5 needs the first leg's program package (NEWSTRUCT_PROGRAM_SEED)")
        expected = json.loads((source / "manifest.json").read_text())["files"]
        if not {"ns/" + f for f in ("spec.json", "params.json", "ground.py", "verify.py", "primitives.py", "costs.py")} <= set(expected):
            raise ValueError("the program package has no complete ns directory")
        for rel_name, digest in expected.items():
            rel = Path(rel_name)
            origin = source / "programs" / rel
            if rel.is_absolute() or ".." in rel.parts or len(rel.parts) != 2 or origin.is_symlink() or not origin.is_file():
                raise ValueError("invalid seed path: " + rel_name)
            if origin.stat().st_size > 400000 or sha256(origin) != digest:
                raise ValueError("seed hash/size mismatch: " + rel_name)
            dest = out / "seed-programs" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, dest)
            program_seed_files[rel_name] = digest
        (out / "seed-programs" / "manifest.json").write_text(json.dumps(program_seed_files, indent=2))
        text = ("## Primary objective: complete the task before finalization\n\n"
                "Read `SUCCESS_FIRST.md` first; it overrides conflicting freeze/submission and native-budget advice below. "
                "Continue correcting failed candidates while useful budget remains. Initialise the inherited experience "
                "and inspect seed-programs before rebuilding a controller.\n\n" + text)
    if retry_guidance == "success-first-v4":
        # success-first-v3 for a FRESH session (no inherited programs, 8 native episodes + 24 units), for d3 and for w3
        # (whole-episode rollouts only; prereg/2026-12-02_ywang_h7-claude-replicates.md). The two texts may differ only in
        # what concerns local practice: the w3 build takes the LOCAL blocks out of the shared files (local_blocks).
        if variant not in ("d3", "w3") or sim != "units:24":
            raise ValueError("success-first-v4 requires d3 or w3 with units:24")
        old = "frozen bundle, not to adjust the program."
        if text.count(old) != 1:
            raise ValueError("native-budget instruction changed; review before launch")
        text = text.replace(old, "current candidate, diagnose failures and improve the next registered candidate.")
        text = text.replace("keep the exploration episodes for rehearsals of the frozen bundle.",
                            "use exploration rehearsals for candidate diagnosis, correction and final validation.")
        shutil.copyfile(HERE / "skill" / "SUCCESS_FIRST_FRESH.md", out / "SUCCESS_FIRST.md")
        (out / "SUCCESS_FIRST.md").write_text(local_blocks((out / "SUCCESS_FIRST.md").read_text(), variant == "d3"))
        if variant == "w3":
            # the shared guidance files name d3's commands in a few sentences; a whole-episode build gets them without
            for gname, pairs in W3_GUIDANCE.items():
                if (out / gname).exists():   # experience/WORKFLOW.md is installed below
                    (out / gname).write_text(replace_once((out / gname).read_text(), pairs, gname))
            text = replace_once(text, [("Its necessary-state gates supersede d3's advisory-check rule.",
                                        "Its necessary-state gates are checked in every run.")], "SKILL.md")
        text = ("## Primary objective: complete the task before finalization\n\n"
                "Read `SUCCESS_FIRST.md` first; it overrides conflicting freeze/submission and native-budget advice below. "
                "Continue correcting failed candidates while useful budget remains.\n\n" + text)
    if experience:
        seed = imprint / "experience" if experience == "general-v1" else Path(experience).resolve()
        if experience != "general-v1" and not (seed / "snapshot.json").is_file():
            raise ValueError("NEWSTRUCT_EXPERIENCE must be general-v1 or an exported snapshot directory")
        docs = ("USE_DEMOS.md", "LEARN_FROM_FAILURE.md")
        snapshot_files = {}
        if (seed / "snapshot.json").exists():
            spec = importlib.util.spec_from_file_location("experience_snapshot", imprint / "experience" / "experience.py")
            experience_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(experience_module)
            snapshot_files, _ = experience_module.validate_snapshot(seed)
        (out / "experience").mkdir()
        for filename in docs:
            shutil.copyfile(seed / filename, out / "experience" / filename)
        if (seed / "snapshot.json").exists():
            shutil.copyfile(seed / "snapshot.json", out / "experience" / "snapshot.json")
            for filename in snapshot_files:
                target = out / "experience" / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(seed / filename, target)
        shutil.copyfile(imprint / "experience" / "WORKFLOW.md", out / "experience" / "WORKFLOW.md")
        if retry_guidance == "success-first-v4" and variant == "w3":
            gname = "experience/WORKFLOW.md"
            (out / gname).write_text(replace_once((out / gname).read_text(), W3_GUIDANCE[gname], gname))
        (out / "tools").mkdir(exist_ok=True)
        shutil.copyfile(imprint / "experience" / "experience.py", out / "tools" / "experience.py")
        text += ("\n## Maintain two experience documents\n\nRead `experience/WORKFLOW.md` here and initialise the session-local documents "
                 "with `python .agents/skills/" + name + "/tools/experience.py init`. "
                 "Update them after informative development tests, as the workflow describes.\n")
    if task == "bimanual_block_stack6":
        if variant == "d3":
            text = text.replace("Its necessary-state gates supersede d3's advisory-check rule.",
                                "Whole runs retain necessary-state gates; operator-judged segments run to their end with checks as evidence.")
            gated = out / "GATED_EXECUTION.md"
            if gated.exists():
                g = gated.read_text().replace("including in restored-state trials", "in whole runs")
                g = g.replace("stop even in d3 advisory practice", "stop in whole runs")
                g = "## Scope: whole runs versus judged segments\n\nThese gate stopping rules apply to whole runs/native rehearsals/formal execution. " \
                    "In a segment rollout (`stage`, `trial`, `practice`), checks including prerequisites, gates and hard checks " \
                    "are evidence only: finish the segment after ordinary bounded retries. Recovery applicability guards still " \
                    "control retries; a refused retry skips recovery and continues to the next phase. Exceptions and the environment " \
                    "step limit can still end execution. The operator judges ordered layers, static objects and hands clear.\n\n" + g
                gated.write_text(g)
            retry_doc = out / "RETRY.md"
            if retry_doc.exists():
                retry_doc.write_text(retry_doc.read_text().replace(
                    "On exhaustion, failed recovery, or insufficient steps, stops the rollout. This stops even an advisory d3 segment.",
                    "On exhaustion or failed recovery, stop whole runs; judged segments continue to the next phase. Insufficient episode steps still limit execution."))
            practice_doc = out / "GENERAL_PRACTICE.md"
            if practice_doc.exists():
                practice_doc.write_text(practice_doc.read_text().replace(
                    "a gate stops execution and does not itself design a recovery.",
                    "a gate stops whole-run execution and does not itself design a recovery; judged segments treat it as evidence."))
        general = out / "GENERAL_PRACTICE.md"
        if general.exists():
            general.write_text(general.read_text().replace("Start with the supplied demos and public observations.", "Start with the task text, goal image and public observations.").replace("choices made by the demonstrator.", "choices in an early attempt.").replace("Treat demo-derived grasps and contact transitions as useful starting points.", "Develop grasps and contact transitions through observed native exploration.").replace("this session's observations and demos", "this session's observations"))
        demo_doc = out / "experience/USE_DEMOS.md"
        if demo_doc.exists():
            demo_doc.write_text(demo_doc.read_text().replace("# How to use demonstrations", "# How to use demonstrations\n\nThis session provides no expert demonstrations. The guidance below is conditional on having a demonstration; do not invent one or extract actions from the goal image. Keep demo-derived lessons empty for this session."))
    if retry_guidance == "manual-flex32-v2":
        if variant != "d1r3" or sim != "units:32" or not retry or os.environ.get("NEWSTRUCT_PROGRAM_SEED"):
            raise ValueError("manual-flex32-v2 requires fresh d1r3 units:32 and physical retry support")
        text = (HERE / "skill" / "MANUAL_FLEX32_V2.md").read_text().replace(
            "<this-skill>", ".agents/skills/" + name)
        retry_doc = out / "RETRY.md"
        retry_doc.write_text(retry_doc.read_text().replace(
            "On exhaustion, failed recovery, or insufficient steps, stops the rollout. This stops even an advisory d3 segment.",
            "On exhaustion or refused recovery, continues to the next phase under advisory-v2, unless that phase explicitly requests on_fail:abort or hard:true. The episode step limit still ends execution."))
    if os.environ.get("NEWSTRUCT_AUTODRILL") == "1":
        if variant not in ("d0r", "d1r", "d1r3", "d3") or mode != "units":
            raise ValueError("autodrill needs local-practice commands and a unit budget")
        (out / "tools").mkdir(exist_ok=True)
        shutil.copyfile(HERE / "tools" / "autodrill.py", out / "tools" / "autodrill.py")
        if os.environ.get("NEWSTRUCT_AUTODRILL_PRESENTATION") == "neutral-dose-v3":
            text += "\n" + (imprint / "analysis/autodrill_dose_2026-12-06/COMMAND_PARAGRAPH.md").read_text()
            client=out / "tools/autodrill.py"
            client.write_text(client.read_text().replace("req['cmd']='autodrill'",
                "req['cmd']='autodrill';req['schedule']='race-v3';req['restore_boundary_joints']=True"))
        else:
            shutil.copyfile(ns / "AUTODRILL.md", out / "AUTODRILL.md")
            text += "\nOptional model-free search: read AUTODRILL.md; tools/autodrill.py accepts a JSON request.\n"
    (out / "SKILL.md").write_text(text)
    if variant in REAL:  # the one client of a real-mode session
        (out / "tools").mkdir(exist_ok=True)
        if variant == "d3":  # its own client (practice, digest; no tune, no ledger)
            shutil.copyfile(HERE / "tools" / "rm_d3.py", out / "tools" / "rm.py")
            shutil.copymode(HERE / "tools" / "rm_d3.py", out / "tools" / "rm.py")
        elif mode == "units":  # tune takes its allowance in units
            (out / "tools" / "rm.py").write_text(unit_rm_text((HERE / "tools" / "rm.py").read_text()))
            shutil.copymode(HERE / "tools" / "rm.py", out / "tools" / "rm.py")
        else:
            shutil.copyfile(HERE / "tools" / "rm.py", out / "tools" / "rm.py")
    elif mode != "none":
        (out / "tools").mkdir(exist_ok=True)
        shutil.copyfile(HERE / "tools" / "ns.py", out / "tools" / "ns.py")
    if variant in DRILL:  # the segment-practice client (imports the connection of ns.py next to it)
        shutil.copyfile(HERE / "tools" / DRILL_CLIENT[variant], out / "tools" / "drill.py")
    if demo_count(variant, task):  # the brief tool's wrapper: one plain command, the dexjoco Python filled in
        (out / "tools").mkdir(exist_ok=True)
        text = (HERE / "tools" / "brief.py").read_text()
        assert text.count('"<<PY>>"') == 1
        (out / "tools" / "brief.py").write_text(text.replace('"<<PY>>"', json.dumps(python)))
    tpl = out / "template"
    for part in ("ns", "example"):
        shutil.copytree(HERE / "skill" / "template" / part, tpl / part,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if variant in REAL:
        for rel, (old, new) in REAL_TEMPLATE.items():
            f = tpl / rel
            text = f.read_text()
            assert text.count(old) == 1, f"{rel}: template text changed"
            f.write_text(text.replace(old, new))
        for f in (tpl / "ns").iterdir():
            low = f.read_text().lower()
            for bad in ("ns.py", "true pose", "true object"):
                assert bad not in low, f"real-mode template/ns/{f.name} mentions {bad!r}"
        assert not list(out.rglob("ns.py")) and not list(out.rglob("drill.py")), "real mode ships tools/rm.py only"
    if cap != OFFICIAL_CAP:
        for rel, (old, new) in LONG_TEMPLATE.items():
            f = tpl / rel
            text = f.read_text()
            assert text.count(old) == 1, f"{rel}: template text changed"
            f.write_text(text.replace(old, new.format(cap=cap)))
    if mode == "none":
        for rel, (old, new) in NONE_TEMPLATE.items():
            f = tpl / rel
            text = f.read_text()
            assert text.count(old) == 1, f"{rel}: template text changed"
            f.write_text(text.replace(old, new))
        for f in (tpl / "ns").iterdir():
            low = f.read_text().lower()
            for bad in ("ns.py", "simulat", "service"):
                assert bad not in low, f"--sim none template/ns/{f.name} mentions {bad!r}"
    if retry_guidance == "manual-flex32-v2":
        for part in ("ns", "example"):
            spec_path = tpl / part / "spec.json"
            if spec_path.exists():
                spec = json.loads(spec_path.read_text())
                spec["execution_contract"] = "advisory-v2"
                spec_path.write_text(json.dumps(spec, indent=2) + "\n")
    core = tpl / "newstruct"
    (core / "bridge").mkdir(parents=True)
    for f in CORE:
        shutil.copyfile(ns / f, core / f)
    if retry_guidance == "manual-flex32-v2":
        runtime_file = core / "runtime.py"
        original = runtime_file.read_text()
        assert original.count('DEFAULT_EXECUTION_CONTRACT = "legacy"') == 1
        runtime_file.write_text(original.replace('DEFAULT_EXECUTION_CONTRACT = "legacy"',
                                                 'DEFAULT_EXECUTION_CONTRACT = "advisory-v2"'))
    for f in BRIDGE:
        shutil.copyfile(ns / "bridge" / f, core / "bridge" / f)
    (core / "bridge" / "__init__.py").write_text(BRIDGE_INIT)
    if cap != OFFICIAL_CAP:  # the two lines of the runtime core that hold the official 1500 steps
        for f, (old, new) in _load(ns / "cap_lines.py", "build_skill_cap_lines").SHIPPED.items():
            text = (core / f).read_text()
            assert text.count(old) == 1, f"newstruct/{f}: the line with the official cap changed"
            (core / f).write_text(text.replace(old, new.format(cap=cap)))
        for f in core.rglob("*.py"):
            assert "1500" not in f.read_text(), f"{f.name} of a task with a {cap}-step episode mentions 1500"
    operator = {"task": task, "variant": variant, "sim": sim, "skill": name, "imprint_commit": None, "files": {}}
    if experience:
        operator["experience"] = {"seed": experience, "files": {
            f: sha256(out / "experience" / f) for f in ("USE_DEMOS.md", "LEARN_FROM_FAILURE.md")}}
    if retry:
        operator["retry"] = "physical-phase-v1"
        operator["retry_guidance"] = retry_guidance
    if program_seed_files:
        operator["program_seed"] = {"files": program_seed_files}
    if cap != OFFICIAL_CAP:
        operator["step_cap"] = cap
    if demo_count(variant, task):
        (core / "brief").mkdir()
        for f in BRIEF:
            text = (ns / "brief" / f).read_text()
            for pattern in BRIEF_FORBIDDEN:
                bad = pattern.search(text)
                assert bad is None, f"brief/{f} carries operator knowledge: {bad.group(0)!r}"
            shutil.copyfile(ns / "brief" / f, core / "brief" / f)
        shutil.copyfile(HERE / "skill" / "hand_kinematics.xml", core / "brief" / "hand_kinematics.xml")
        operator["demos"] = copy_demos(runtime, task, demo_count(variant, task), out / "demos")
    if mode == "none":
        assert not list(out.rglob("ns.py")), "--sim none ships no simulator client"
    for forbidden in ("validate.py", "OPERATOR.md", "sim.py", "search.py", "service.py", "ctx_shim.py",
                      "score_bundle.py", "cli.py", "practice.py", "PRACTICE.md", "autotune.py", "drill_v1.py",
                      "autolabel.py", "realmode.py", "caps.py", "cap_lines.py"):
        assert not list(out.rglob(forbidden)), forbidden
    operator["files"] = {p.relative_to(out).as_posix(): sha256(p) for p in sorted(out.rglob("*")) if p.is_file()}
    try:
        import subprocess
        operator["imprint_commit"] = subprocess.run(["git", "-C", str(imprint), "rev-parse", "HEAD"],
                                                    capture_output=True, text=True).stdout.strip() or None
    except OSError:
        pass
    manifest_dir.mkdir(parents=True, exist_ok=True)
    (manifest_dir / f"{task}_{variant}.json").write_text(json.dumps(operator, indent=1) + "\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runtime", type=Path, required=True)
    ap.add_argument("--task", required=True, choices=sorted(SOURCE_TASK))
    ap.add_argument("--variant", required=True, choices=sorted(N_DEMOS))
    ap.add_argument("--out", type=Path, required=True, help="skills directory (agent_skills/control/dexjoco)")
    ap.add_argument("--sim", default="full", help="full | budget:<N> | none (default full); d0, d1: full | steps:<N>; "
                    "w0, d0r, d1r, w3, d1r3: steps:<N> | units:<U>; d3: units:<U>")
    ap.add_argument("--imprint", type=Path, default=HERE.parents[1])
    ap.add_argument("--manifest-dir", type=Path, default=HERE / "manifests")
    a = ap.parse_args(argv)
    out = build(a.runtime.resolve(), a.task, a.variant, a.out, a.imprint.resolve(), a.manifest_dir, a.sim)
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"built {out} ({sum(1 for p in out.rglob('*') if p.is_file())} files, {size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
