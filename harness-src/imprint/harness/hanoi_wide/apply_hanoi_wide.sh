#!/usr/bin/env bash
# Install the IMPRINT task variant bimanual_hanoi_wide into a RAX checkout and its runtime (idempotent).
#   apply_hanoi_wide.sh <rax checkout> <runtime root>
# - services/dexjoco/wide_layouts.py (board position + yaw drawn after every official reset)
# - tasks.py: the variant maps to the official bimanual_hanoi rand_full config; session.py/checks.py install the
#   reset wrapper (a no-op for every other task)
# - task_rules/bimanual_hanoi_wide.md (code-summary mode only; public mode shows the official prompt)
# - reference-demos/dexjoco/bimanual_hanoi_wide: a copy of the bimanual_hanoi_random expert set (same 3 demos)
set -euo pipefail
CK=$(realpath "${1:?checkout}"); RT=$(realpath "${2:?runtime root}")
HERE=$(dirname "$(realpath "$0")")
PY="$CK/runtime/envs/host/bin/python3"
TASK=bimanual_hanoi_wide

if pgrep -f "auto-research/.*_${TASK}" >/dev/null 2>&1; then echo "a $TASK session is running; refusing" >&2; exit 1; fi

install -m 644 "$HERE/wide_layouts.py" "$CK/services/dexjoco/wide_layouts.py"

"$PY" - "$CK" <<'EOF'
import sys
from pathlib import Path
ck = Path(sys.argv[1])
def patch(rel, anchor, insert, marker):
    p = ck / rel
    s = p.read_text()
    if marker in s:
        return
    assert s.count(anchor) == 1, (rel, anchor)
    p.write_text(s.replace(anchor, anchor + insert))
patch('services/dexjoco/tasks.py', '    """Harness task -> (official env name, official config regime)."""\n',
      '    from services.dexjoco.wide_layouts import WIDE_TASKS  # IMPRINT wide layouts\n'
      '    if task in WIDE_TASKS:\n        return WIDE_TASKS[task]\n', 'IMPRINT wide layouts')
p = ck / 'services/dexjoco/tasks.py'
s = p.read_text()
old = '    return sorted([*OFFICIAL_TASKS, *(f"{name}{RANDOM_SUFFIX}" for name in OFFICIAL_TASKS)])\n'
if 'IMPRINT wide task names' not in s:
    assert s.count(old) == 1
    s = s.replace(old, '    from services.dexjoco.wide_layouts import WIDE_TASKS  # IMPRINT wide task names\n'
                  '    return sorted([*OFFICIAL_TASKS, *(f"{name}{RANDOM_SUFFIX}" for name in OFFICIAL_TASKS), *WIDE_TASKS])\n')
    p.write_text(s)
patch('services/dexjoco/session.py', '        env.env = self.tap\n',
      '        from services.dexjoco.wide_layouts import install  # IMPRINT wide layouts\n'
      '        install(self.tap.unwrapped, self.task)\n', 'IMPRINT wide layouts')
patch('services/dexjoco/checks.py', '    env.env = tap\n',
      '    from services.dexjoco.wide_layouts import install  # IMPRINT wide layouts\n'
      '    install(tap.unwrapped, task)\n', 'IMPRINT wide layouts')
EOF

cat > "$CK/services/dexjoco/task_rules/$TASK.md" <<'EOF'
**Rules:** identical to `bimanual_hanoi`.

**Scene variation:** the board's position on the table and its rotation about the vertical axis change between layouts (the disks start stacked on its posts as in `bimanual_hanoi`), and the table height, the third-person camera's viewpoint, the lighting and the table texture change too.
EOF

SRC="$RT/reference-demos/dexjoco/bimanual_hanoi_random"; DST="$RT/reference-demos/dexjoco/$TASK"
if [ ! -f "$DST/manifest.json" ]; then
  mkdir -p "$DST"
  cp -a "$SRC/candidates" "$DST/candidates"
  mkdir -p "$DST/experts"
  "$PY" - "$SRC" "$DST" "$TASK" <<'EOF'
import json, shutil, sys
from pathlib import Path
src, dst, task = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
m = json.loads((src / 'manifest.json').read_text())
for name in m['experts']:
    shutil.copytree(src / 'experts' / name, dst / 'experts' / name)
m['task'] = task
m['note'] = 'IMPRINT: the bimanual_hanoi_random expert set (recorded on official layouts), copied unchanged'
(dst / 'manifest.json').write_text(json.dumps(m, indent=2) + '\n')
EOF
fi
# only the three expert episodes (and an IMPRINT condition marker), nothing else
extra=$(ls "$DST/experts" | grep -v -E '^(hanoi_demo_|SEGMENT_REPLAY$|REPLAY_FIRST$)' || true)
[ -z "$extra" ] || { echo "unexpected files in $DST/experts: $extra" >&2; exit 1; }
echo "installed $TASK into $CK and $RT"
