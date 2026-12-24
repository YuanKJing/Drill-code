#!/usr/bin/env bash
# Install the IMPRINT task variant bimanual_assembly_wide into a RAX checkout and its runtime (idempotent).
#   apply_assembly_wide.sh <rax checkout> <runtime root>
# - services/dexjoco/wide_layouts.py, shared with bimanual_hanoi_wide (imprint/harness/hanoi_wide/wide_layouts.py):
#   peg and tray position + yaw drawn after every official reset
# - the tasks.py/session.py/checks.py hooks of apply_hanoi_wide.sh (applied by it if missing)
# - task_rules/bimanual_assembly_wide.md (code-summary mode only; public mode shows the official prompt)
# - reference-demos/dexjoco/bimanual_assembly_wide: a copy of the bimanual_assembly_random expert episodes listed in its
#   manifest (the same 3 demos; nothing else from that folder)
set -euo pipefail
CK=$(realpath "${1:?checkout}"); RT=$(realpath "${2:?runtime root}")
HERE=$(dirname "$(realpath "$0")")
PY="$CK/runtime/envs/host/bin/python3"
TASK=bimanual_assembly_wide

if ps -eo args | grep -v grep | grep -q "auto-research/.*_${TASK}"; then echo "a $TASK session is running; refusing" >&2; exit 1; fi

# hooks + the shared layout module (apply_hanoi_wide.sh is idempotent and refuses while a hanoi_wide session runs)
bash "$HERE/../hanoi_wide/apply_hanoi_wide.sh" "$CK" "$RT"

cat > "$CK/services/dexjoco/task_rules/$TASK.md" <<'MD'
**Rules:** identical to `bimanual_assembly`.

**Scene variation:** the positions of the peg and the tray on the table and their rotations about the vertical axis change between layouts over a wider range than in `bimanual_assembly`, and the table height, the third-person camera's viewpoint, the lighting and the table texture change too.
MD

SRC="$RT/reference-demos/dexjoco/bimanual_assembly_random"; DST="$RT/reference-demos/dexjoco/$TASK"
if [ ! -f "$DST/manifest.json" ]; then
  mkdir -p "$DST"
  cp -a "$SRC/candidates" "$DST/candidates"
  mkdir -p "$DST/experts"
  "$PY" - "$SRC" "$DST" "$TASK" <<'PYEOF'
import json, shutil, sys
from pathlib import Path
src, dst, task = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
m = json.loads((src / 'manifest.json').read_text())
for name in m['experts']:
    shutil.copytree(src / 'experts' / name, dst / 'experts' / name)
m['task'] = task
m['note'] = 'IMPRINT: the bimanual_assembly_random expert set (recorded on official layouts), copied unchanged'
(dst / 'manifest.json').write_text(json.dumps(m, indent=2) + '\n')
PYEOF
fi
extra=$(ls "$DST/experts" | grep -v -E '^(assembly_demo_|SEGMENT_REPLAY$|REPLAY_FIRST$)' || true)
[ -z "$extra" ] || { echo "unexpected files in $DST/experts: $extra" >&2; exit 1; }
echo "installed $TASK into $CK and $RT"
