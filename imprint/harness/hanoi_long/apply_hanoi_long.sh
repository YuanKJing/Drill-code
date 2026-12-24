#!/usr/bin/env bash
# Install the IMPRINT task variants bimanual_hanoi3_wide, bimanual_hanoi4_wide and bimanual_hanoi7_wide (the longer
# Hanoi: 3, 4 or all 7 disk moves, wide board layouts, a longer episode) into a RAX checkout and its runtime (idempotent).
#   apply_hanoi_long.sh <rax checkout> <runtime root>
# - services/dexjoco/wide_layouts.py (imprint/harness/hanoi_wide/wide_layouts.py, shared with bimanual_hanoi_wide and
#   bimanual_assembly_wide): the start arrangement, the episode cap, the prompt and the step limit of the three tasks
# - the three hooks of apply_hanoi_wide.sh if they are missing (tasks.py: task names and official task;
#   session.py / checks.py: install() after the env is built), and two more in tasks.py, both no-ops for every other
#   task: task_info() takes the env step cap from wide_layouts.step_limit (so TASK.md, the MCP replies and the wall
#   limits use the task's own limit, in exploration and in the formal evaluation), official_config() takes the prompt
#   from wide_layouts.task_config (the official prompt says "final two moves"). Both fall back to the official value
#   when the installed wide_layouts.py is an older one without these functions.
# - task_rules/<task>.md (code-summary mode only)
# - reference-demos/dexjoco/<task>/: manifest.json and experts/ = the three bimanual_hanoi_random expert episodes,
#   copied unchanged. RAX takes the goal images (--demonstration-context terminal_state) from their last frames: all
#   three disks on the right peg, which is the goal of these tasks too. The episodes themselves show only the last
#   two moves: do not run these tasks with --expert-demonstrations > 0 as if they were demonstrations of the task.
# Re-run it on a checkout that has the two older tasks to add bimanual_hanoi7_wide (2026-11-27): wide_layouts.py is
# replaced by this harness's (the older tasks' values are unchanged), the hooks are already there, the new task gets
# its task_rules file and demo folder.
# Every file is written beside its target and renamed into place: a process that imports the checkout meanwhile sees
# the old or the new file, never a partial one.
# Refused while a session is live (session_live.py) in the given runtime. When the checkout is the one the harness
# itself reads (newstruct/sim.py RAX: /home/ywang/rax/rax-dexjoco unless NEWSTRUCT_RAX is set), also while a session
# is live in any runtime listed in HANOI_LONG_RUNTIMES (default: this project's runtime roots on this host): the
# inner-loop service of EVERY new-structure session imports RAX's services from that checkout, whatever checkout
# launched the session, and a real-mode service starts a fresh worker process (fresh imports) every 60 episodes.
# HANOI_LONG_FORCE=1 skips the checks (only when you know no live session reads this checkout).
set -euo pipefail
CK=$(realpath "${1:?checkout}"); RT=$(realpath "${2:?runtime root}")
HERE=$(dirname "$(realpath "$0")")
PY="$CK/runtime/envs/host/bin/python3"
TASKS="bimanual_hanoi3_wide bimanual_hanoi4_wide bimanual_hanoi7_wide"
LIVE="$HERE/../newstruct/session_live.py"

if [ "${HANOI_LONG_FORCE:-0}" != 1 ]; then
  ROOTS=("$RT")
  if [ "$CK" = "$(realpath -m "${NEWSTRUCT_RAX:-/home/ywang/rax/rax-dexjoco}")" ]; then
    for R in ${HANOI_LONG_RUNTIMES:-/home/ywang/rax/runtime-dexjoco /home/ywang/rax/runtime /data/ywang/rax-runtime-dexjoco}; do
      ROOTS+=("$R")
    done
  fi
  for R in "${ROOTS[@]}"; do
    [ -d "$R/auto-research" ] || continue
    for L in "$R"/auto-research/*/agent-lifecycle.json; do
      [ -f "$L" ] || continue
      D=$(dirname "$L")
      T=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('task',''))" "$D/operator-input.json" 2>/dev/null || true)
      [ -n "$T" ] || continue
      if python3 "$LIVE" "$D" "$T" > /dev/null 2>&1; then
        echo "REFUSED: session $D ($T) is live; its processes may import $CK (see the head of this script)" >&2; exit 2
      fi
    done
  done
fi

"$PY" - "$CK" "$HERE/../hanoi_wide/wide_layouts.py" <<'EOF'
import os, sys
from pathlib import Path
ck, wide = Path(sys.argv[1]), Path(sys.argv[2])


def put(path, text):
    """Write beside the target, then rename: never a partial file at ``path``."""
    if path.exists() and path.read_text() == text:
        return
    tmp = path.with_name(f".{path.name}.imprint-tmp")
    tmp.write_text(text)
    if path.exists():
        os.chmod(tmp, path.stat().st_mode & 0o777)
    os.replace(tmp, path)


def hook(text, rel, anchor, insert, marker):
    if marker in text:
        return text
    assert text.count(anchor) == 1, (rel, anchor)
    return text.replace(anchor, anchor + insert)


put(ck / 'services/dexjoco/wide_layouts.py', wide.read_text())  # first: the hooks below import from it
rel = 'services/dexjoco/tasks.py'
s = (ck / rel).read_text()
s = hook(s, rel, '    """Harness task -> (official env name, official config regime)."""\n',
         '    from services.dexjoco.wide_layouts import WIDE_TASKS  # IMPRINT wide layouts\n'
         '    if task in WIDE_TASKS:\n        return WIDE_TASKS[task]\n', 'IMPRINT wide layouts')
old = '    return sorted([*OFFICIAL_TASKS, *(f"{name}{RANDOM_SUFFIX}" for name in OFFICIAL_TASKS)])\n'
if 'IMPRINT wide task names' not in s:
    assert s.count(old) == 1, (rel, old)
    s = s.replace(old, '    from services.dexjoco.wide_layouts import WIDE_TASKS  # IMPRINT wide task names\n'
                  '    return sorted([*OFFICIAL_TASKS, *(f"{name}{RANDOM_SUFFIX}" for name in OFFICIAL_TASKS), *WIDE_TASKS])\n')
# getattr with a fallback: an older wide_layouts.py put back by apply_hanoi_wide.sh of an older imprint copy must not
# break every task of the checkout
s = hook(s, rel, '    robot_type, cap = OFFICIAL_TASKS[name]\n',
         '    from services.dexjoco import wide_layouts as _imprint  # IMPRINT task step cap\n'
         '    cap = getattr(_imprint, "step_limit", lambda task, cap: cap)(task, cap)\n', 'IMPRINT task step cap')
s = hook(s, rel, '    config = yaml.safe_load(path.read_text())\n',
         '    from services.dexjoco import wide_layouts as _imprint  # IMPRINT task prompt\n'
         '    config = getattr(_imprint, "task_config", lambda task, config: config)(task, config)\n',
         'IMPRINT task prompt')
put(ck / rel, s)
for rel, anchor, insert in (
        ('services/dexjoco/session.py', '        env.env = self.tap\n',
         '        from services.dexjoco.wide_layouts import install  # IMPRINT wide layouts\n'
         '        install(self.tap.unwrapped, self.task)\n'),
        ('services/dexjoco/checks.py', '    env.env = tap\n',
         '    from services.dexjoco.wide_layouts import install  # IMPRINT wide layouts\n'
         '    install(tap.unwrapped, task)\n')):
    put(ck / rel, hook((ck / rel).read_text(), rel, anchor, insert, 'IMPRINT wide layouts'))

success = ('**Success requires, held for a number of consecutive steps:**\n'
           '- All three disks are stacked on the right peg, large at the bottom and small on top, each centred on the '
           'peg and resting at its stacking height, and all disks are still.\n\n'
           '**Fails the episode if, held for a number of consecutive steps while the disks are still:**\n'
           '- A larger disk rests on a smaller one, or a disk lies on the table off the pegs.\n\n'
           '**Scene variation:** the board\'s position on the table and its rotation about the vertical axis change '
           'between layouts, and the table height, the third-person camera\'s viewpoint, the lighting and the table '
           'texture change too; the starting arrangement ({start}) does not.\n')
goals = {
    'bimanual_hanoi3_wide': ('Finish the three-disk Tower of Hanoi in three moves: the small disk from the middle peg '
                             'to the left peg, the medium disk from the middle peg to the right peg, then the small '
                             'disk from the left peg onto it.',
                             'large disk on the right peg, medium disk on the middle peg with the small disk on it'),
    'bimanual_hanoi4_wide': ('Finish the three-disk Tower of Hanoi in four moves: the large disk from the left peg to '
                             'the right peg, the small disk from the middle peg to the left peg, the medium disk from '
                             'the middle peg onto the large disk, then the small disk from the left peg onto it.',
                             'large disk on the left peg, medium disk on the middle peg with the small disk on it'),
    'bimanual_hanoi7_wide': ('Solve the three-disk Tower of Hanoi in seven moves: the small disk from the left peg to '
                             'the right peg, the medium disk from the left peg to the middle peg, the small disk from '
                             'the right peg onto it, the large disk from the left peg to the right peg, the small disk '
                             'from the middle peg to the left peg, the medium disk from the middle peg onto the large '
                             'disk, then the small disk from the left peg onto it.',
                             'all three disks on the left peg: the large disk at the bottom, the medium disk on it, '
                             'the small disk on top'),
}
for task, (goal, start) in goals.items():
    put(ck / f'services/dexjoco/task_rules/{task}.md', f'**Goal:** {goal}\n\n' + success.format(start=start))
EOF

SRC="$RT/reference-demos/dexjoco/bimanual_hanoi_random"
for TASK in $TASKS; do
  DST="$RT/reference-demos/dexjoco/$TASK"
  if [ ! -f "$DST/manifest.json" ]; then
    mkdir -p "$DST/experts"
    "$PY" - "$SRC" "$DST" "$TASK" <<'EOF'
import json, shutil, sys
from pathlib import Path
src, dst, task = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
m = json.loads((src / 'manifest.json').read_text())
for name in m['experts']:
    shutil.copytree(src / 'experts' / name, dst / 'experts' / name)
m['task'] = task
m['note'] = ('IMPRINT: the bimanual_hanoi_random expert set (recorded on official layouts), copied unchanged, for the '
             'goal images only (the final frames: all three disks on the right peg). The episodes show the last two '
             'moves, not this task; candidates/ is not copied.')
tmp = dst / '.manifest.json.imprint-tmp'
tmp.write_text(json.dumps(m, indent=2) + '\n')
tmp.replace(dst / 'manifest.json')
EOF
  fi
  # only the three expert episodes (new-structure markers live in the task folder, beside experts/)
  extra=$(ls "$DST/experts" | grep -v -E '^hanoi_demo_' || true)
  [ -z "$extra" ] || { echo "unexpected files in $DST/experts: $extra" >&2; exit 1; }
done
echo "installed $TASKS into $CK and $RT"
