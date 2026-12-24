#!/usr/bin/env bash
# New-structure conditions N0 / N1 / N3 (imprint/newstruct/DESIGN.md, M4): install one skill variant into a RAX checkout
# for one task, the gated patches it needs, and the task's marker.
#   apply_newstruct.sh <rax-dexjoco checkout> <RAX_RUNTIME_ROOT> <task> <n0|n1|n3> [full|budget:<N>|none]
#   apply_newstruct.sh <rax-dexjoco checkout> <RAX_RUNTIME_ROOT> <task> d0|d1 [full|steps:<N>]   (Drill, below)
#   apply_newstruct.sh <rax-dexjoco checkout> <RAX_RUNTIME_ROOT> <task> w0|d0r|d1r|w3|d1r3 steps:<N>|units:<U>   (Drill v2, real mode)
#   apply_newstruct.sh <rax-dexjoco checkout> <RAX_RUNTIME_ROOT> <task> d3 units:<U>   (Drill v3, judged segment practice; Hanoi tasks only)
# 1. agent_skills/control/dexjoco/learn-with-demo-structure-<v>/ built by build_skill.py for <task> (always rebuilt:
#    the folder holds that task's demo copies; a session copies it into its workspace when it starts, so a running
#    session never depends on it).
# 2. services/workspace/recipes.py: one SkillRule per variant; the skill is offered only to a session WITHOUT RAX's
#    expert episodes (--expert-demonstrations 0) whose task's experts dir carries NEWSTRUCT_<V>. Any other session
#    (every (b), (rf), (sr) ... and any session without the marker) omits all three skills, as before.
# 3. harness/agent_host.py hidden_paths(root): adds the paths listed in <session root>/imprint_hidden.txt, only when
#    that file exists (launch_newstruct.sh writes it); every other session's sandbox is unchanged.
# 4. the marker <runtime>/reference-demos/dexjoco/<task>/experts/NEWSTRUCT_<V> (no task information). Kept if it is
#    already there (a concurrent session of the same condition); refused while any other session of the task is live
#    on this host or the experts dir holds anything besides the official demos (another condition's file).
# Variant d0 (Drill v1, imprint/newstruct/PRACTICE.md: segment practice, no demos; sim full or steps:<N>) differs in
# two points: its SkillRule is patched in only by a d0 launch (same gating: no expert episodes + the marker), and its
# marker NEWSTRUCT_D0 goes into the TASK's demo folder <runtime>/reference-demos/dexjoco/<task>/, next to
# manifest.json, not into experts/ (nothing is added to or removed from the shared experts dir; RAX reads only
# manifest.json and experts/ there, and no session sees the folder). A launch of any variant is refused while the
# task folder carries another variant's NEWSTRUCT_* marker.
# Variant d1 (Drill v1b/v1c: d0 plus the automatic inner loop `tune`, PRACTICE.md) is handled exactly as d0, with its
# own rule and its own marker NEWSTRUCT_D1 in the task's demo folder.
# Variants w3, d1r3 (real mode WITH the three official demonstrations; build_skill.py, skill/DEMO_BLOCKS.md): handled as w0 / d1r
# (own rule, markers NEWSTRUCT_W3 / NEWSTRUCT_D1R3 in the task's demo folder), sim steps:<N> only.
# Variant d3 (Drill v3, real mode with the three demonstrations and judged segment practice; PRACTICE.md "Drill v3 (d3)"): handled as
# w3 / d1r3 (own rule, marker NEWSTRUCT_D3 in the task's demo folder), sim units:<U> only, tasks with a progress definition only.
# Variants w0, d0r, d1r (Drill v2, real mode: PRACTICE.md "Real mode") are handled as the drill variants (own rule,
# own marker NEWSTRUCT_W0 / NEWSTRUCT_D0R / NEWSTRUCT_D1R in the task's demo folder); their sim is steps:<N> only.
# Tasks bimanual_hanoi3_wide / bimanual_hanoi4_wide / bimanual_hanoi7_wide (the longer Hanoi, harness/hanoi_long/apply_hanoi_long.sh installs
# them): real-mode variants only (build_skill.py refuses the others); their skill states the task's own step limit.
# The patches of step 2 and 3 are in patch_checkout.py; "is a session of the task live" is session_live.py (the
# lifecycle file's status and the process it records; no process search).
set -euo pipefail
CHECKOUT=$(realpath "${1:?checkout}"); RUNTIME=$(realpath "${2:?runtime root}"); TASK=${3:?task}; VAR=${4:?variant}
SIM=${5:-full}
HERE=$(cd "$(dirname "$0")" && pwd)
LONG=0
case "$TASK" in bimanual_hanoi_wide|bimanual_assembly_wide|bimanual_assembly_random|bimanual_microwave_cook|bimanual_block_stack6) ;; bimanual_hanoi3_wide|bimanual_hanoi4_wide|bimanual_hanoi7_wide) LONG=1 ;;
  *) echo "unsupported task $TASK"; exit 1;; esac
case "$VAR" in n0|n1|n3|d0|d1|w0|d0r|d1r|w3|d1r3|d3) ;; *) echo "variant must be n0, n1, n3, d0, d1, w0, d0r, d1r, w3, d1r3 or d3"; exit 1;; esac
DRILL=0; case "$VAR" in d0|d1|w0|d0r|d1r|w3|d1r3|d3) DRILL=1;; esac
REAL=0; case "$VAR" in w0|d0r|d1r|w3|d1r3|d3) REAL=1;; esac
if [ $LONG = 1 ] && [ $REAL != 1 ] && ! { { [ "$VAR" = n0 ] || [ "$VAR" = n3 ]; } && [ "$SIM" = none ]; }; then echo "task $TASK: variants w0, d0r, d1r, w3, d1r3, d3, or n0 / n3 with sim none, only"; exit 1; fi
if [ "$VAR" = d3 ] && [[ "$SIM" != units:* ]]; then echo "sim of d3 must be units:<U> (judged segment practice counts its budget in rollout units)"; exit 1; fi
if [ $REAL = 1 ]; then
case "$SIM" in steps:*) [[ "${SIM#steps:}" =~ ^[0-9]+$ ]] || { echo "sim of $VAR must be steps:<N> or units:<U>"; exit 1; } ;;
  units:*) [[ "${SIM#units:}" =~ ^[0-9]+(\.[0-9]+)?$ && "${SIM#units:}" =~ [1-9] ]] || { echo "sim of $VAR must be steps:<N> or units:<U>"; exit 1; } ;; *) echo "sim of $VAR must be steps:<N> or units:<U>"; exit 1;; esac
elif [ $DRILL = 1 ]; then
case "$SIM" in full) ;; steps:*) [[ "${SIM#steps:}" =~ ^[0-9]+$ ]] || { echo "sim of $VAR must be full or steps:<N>"; exit 1; } ;; *) echo "sim of $VAR must be full or steps:<N>"; exit 1;; esac
else
case "$SIM" in full|none) ;; budget:*) [[ "${SIM#budget:}" =~ ^[0-9]+$ ]] || { echo "sim must be full, none or budget:<N>"; exit 1; } ;; *) echo "sim must be full, none or budget:<N>"; exit 1;; esac
fi
V=$(echo "$VAR" | tr a-z A-Z); MARK=NEWSTRUCT_$V; SKILL=learn-with-demo-structure-$VAR
PY=$CHECKOUT/runtime/envs/host/bin/python
EXP=$RUNTIME/reference-demos/dexjoco/$TASK/experts
# where the marker goes: the experts dir (n0/n1/n3), the task's demo folder (d0, d1)
MARKDIR=$EXP; [ $DRILL = 1 ] && MARKDIR=$(dirname "$EXP")
grep -q "IMPRINT wide layouts" "$CHECKOUT/services/dexjoco/tasks.py" && [ -f "$CHECKOUT/services/dexjoco/wide_layouts.py" ] \
  || { echo "the IMPRINT wide task variants are not installed in $CHECKOUT (apply_hanoi_wide.sh / apply_assembly_wide.sh)"; exit 1; }
if [ $LONG = 1 ]; then
  grep -q "IMPRINT task step cap" "$CHECKOUT/services/dexjoco/tasks.py" && grep -q "$TASK" "$CHECKOUT/services/dexjoco/wide_layouts.py" \
    || { echo "$TASK is not installed in $CHECKOUT (harness/hanoi_long/apply_hanoi_long.sh)"; exit 1; }
  cmp -s "$HERE/../hanoi_wide/wide_layouts.py" "$CHECKOUT/services/dexjoco/wide_layouts.py" \
    || { echo "$CHECKOUT/services/dexjoco/wide_layouts.py is not this harness's (step caps may differ; apply_hanoi_long.sh)"; exit 1; }
fi
if [ "$TASK" = bimanual_block_stack6 ]; then
  { [ "$VAR" = d1r ] || [ "$VAR" = d3 ]; } || { echo "block task needs zero-demo d1r or judged d3"; exit 1; }
  test -f "$CHECKOUT/services/dexjoco/block_stack_env.py" && test -f "$(dirname "$EXP")/goal.jpg" || { echo "install block task and render goal first"; exit 1; }
fi
test -d "$EXP" || { echo "no experts dir at $EXP"; exit 1; }

# checks before any change: may the marker go in?
for M in "$(dirname "$EXP")"/NEWSTRUCT_*; do
  [ -e "$M" ] || continue
  [ "$M" = "$MARKDIR/$MARK" ] || { echo "REFUSED: $M is installed (another new-structure variant of $TASK; remove_marker.sh)"; exit 3; }
done
NEED_MARKER=1
if [ -f "$MARKDIR/$MARK" ]; then NEED_MARKER=0; echo "marker $MARKDIR/$MARK already installed (a concurrent $VAR session of $TASK)"; fi
if [ $NEED_MARKER = 1 ]; then
for L in "$RUNTIME"/auto-research/*/agent-lifecycle.json; do
  [ -f "$L" ] || continue
  D=$(dirname "$L")
  # A status left at running/formal by a crashed session is stale: live means the process its lifecycle file
  # records still exists (session_live.py).
  if python3 "$HERE/session_live.py" "$D" "$TASK" > /dev/null 2>&1; then
    echo "REFUSED: session $D ($TASK) is live on this host"; exit 2
  fi
done
extra=$(python3 - "$EXP" <<'PY'
import json, sys
from pathlib import Path
exp = Path(sys.argv[1])
official = set() if exp.parent.name == 'bimanual_block_stack6' else set(json.loads((exp.parent / 'manifest.json').read_text())['experts'])
print(' '.join(sorted(p.name for p in exp.iterdir() if p.name not in official)))
PY
)
[ -z "$extra" ] || { echo "REFUSED: $EXP holds files of another condition: $extra"; exit 3; }
fi

# 2 + 3: gated patches (idempotent; patch_checkout.py)
"$PY" "$HERE/patch_checkout.py" "$CHECKOUT" "$VAR"

# 1: the skill folder for this task (built aside, then swapped in)
SKROOT=$CHECKOUT/agent_skills/control/dexjoco
TMP=$(mktemp -d -t newstruct-build.XXXXXX)   # never inside the skill sources: a session would copy it
trap 'rm -rf "$TMP"' EXIT
"$PY" "$HERE/build_skill.py" --runtime "$RUNTIME" --task "$TASK" --variant "$VAR" --sim "$SIM" --out "$TMP" --imprint "$HERE/../.." \
  --manifest-dir "$RUNTIME/newstruct-manifests"
rm -rf "${SKROOT:?}/$SKILL"; mv "$TMP/$SKILL" "$SKROOT/$SKILL"
echo "installed $SKROOT/$SKILL for $TASK (sim $SIM)"

# 4: the marker
if [ $NEED_MARKER = 1 ]; then
chmod u+w "$MARKDIR"; echo "Marker for the IMPRINT new-structure condition $V. Contains no task information." > "$MARKDIR/$MARK"; chmod 444 "$MARKDIR/$MARK"
echo "installed marker $MARKDIR/$MARK"; ls "$MARKDIR"
fi
