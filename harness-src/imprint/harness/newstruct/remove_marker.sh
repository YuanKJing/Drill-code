#!/usr/bin/env bash
# Remove the new-structure marker(s) NEWSTRUCT_N0/N1/N3 from a task's experts dir once no session of that task is
# live on this host (the experts dir is shared by every session of the task), and the Drill markers NEWSTRUCT_D0 /
# NEWSTRUCT_D1 / NEWSTRUCT_W0 / NEWSTRUCT_D0R / NEWSTRUCT_D1R / NEWSTRUCT_W3 / NEWSTRUCT_D1R3 / NEWSTRUCT_D3 from the task's demo folder (the parent of the experts dir; apply_newstruct.sh). Live: session_live.py
# (the lifecycle file's status and the process it records; no process search).
#   remove_marker.sh <RAX_RUNTIME_ROOT> <task>
set -euo pipefail
RUNTIME=$(realpath "${1:?runtime root}"); TASK=${2:?task}
HERE=$(cd "$(dirname "$0")" && pwd)
EXP=$RUNTIME/reference-demos/dexjoco/$TASK/experts
for L in "$RUNTIME"/auto-research/*/agent-lifecycle.json; do
  [ -f "$L" ] || continue
  D=$(dirname "$L")
  if python3 "$HERE/session_live.py" "$D" "$TASK" > /dev/null 2>&1; then
    echo "REFUSED: session $D ($TASK) is live on this host"; exit 2
  fi
done
found=0
for M in NEWSTRUCT_N0 NEWSTRUCT_N1 NEWSTRUCT_N3; do
  if [ -e "$EXP/$M" ]; then chmod u+w "$EXP"; rm -f "$EXP/$M"; echo "removed $EXP/$M"; found=1; fi
done
T=$(dirname "$EXP")
for M in NEWSTRUCT_D0 NEWSTRUCT_D1 NEWSTRUCT_W0 NEWSTRUCT_D0R NEWSTRUCT_D1R NEWSTRUCT_W3 NEWSTRUCT_D1R3 NEWSTRUCT_D3; do
  if [ -e "$T/$M" ]; then chmod u+w "$T"; rm -rf "${T:?}/${M:?}"; echo "removed $T/$M"; found=1; fi
done
[ $found = 1 ] || echo "no new-structure marker in $EXP"
ls "$EXP"
