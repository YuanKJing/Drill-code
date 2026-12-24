#!/usr/bin/env bash
# Start the inner-loop simulator service (imprint/newstruct/service.py) of one new-structure session, outside the agent's
# sandbox, on the session's simulator GPU (RAX's own simulator environment), in its own process group.
#   start_service.sh <rax-dexjoco checkout> <imprint dir> <session dir> [workers=8]
# Writes <session>/newstruct_service.{pid,log} and appends every request to <session>/newstruct_ledger.jsonl; the
# socket is <workspace>/.ns/service.sock. Checks that the socket appears and that the skill's own client reaches it.
# Idempotent: a live service of this session is kept.
# A session of variant d0 (newstruct_condition.json "variant"; Drill v1, imprint/newstruct/PRACTICE.md) gets the service
# in practice mode: sim full -> --practice, sim steps:<N> -> --practice --step-budget N; the ping must then say
# "practice": true and, under a step budget, total_steps N (the count is read back from the ledger at a restart).
# Variant d1 (d0 plus `tune`) gets the same service; its drill.py must offer `tune`.
# Variants w0, d0r, d1r (Drill v2) get the service in real mode: --real-mode --step-budget N --commands <variant>; the
# ping (through the skill's tools/rm.py) must say "real_mode": true, list that variant's commands and carry the budget.
# A real-mode session with sim units:<U> gets --real-mode --unit-budget U --commands <variant>; its ping must carry
# total_units U (the count is read back from the ledger at a restart).
# Variant d3 (Drill v3): --real-mode --unit-budget U --commands d3 (units only); its ping must list practice and digest and neither tune nor ledger.
# The service imports RAX's services from the checkout newstruct/sim.py names (/home/ywang/rax/rax-dexjoco), not from
# <rax-dexjoco checkout>, unless NEWSTRUCT_RAX is set in the caller's environment; for the longer Hanoi tasks
# (bimanual_hanoi3_wide / bimanual_hanoi4_wide / bimanual_hanoi7_wide) it is set to <rax-dexjoco checkout>, where the
# launch installed them.
set -euo pipefail
CHECKOUT=$(realpath "${1:?checkout}"); IMPRINT=$(realpath "${2:?imprint dir}"); D=$(realpath "${3:?session dir}")
WORKERS=${4:-8}
HERE=$(cd "$(dirname "$0")" && pwd)
if [ -f "$D/trial_limit.txt" ]; then NEWSTRUCT_TRIAL_LIMIT=$(cat "$D/trial_limit.txt"); fi
# The session's simulator mode (newstruct_condition.json "sim", written by launch_newstruct.sh; absent = full).
SIM=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('sim','full'))" "$D/newstruct_condition.json" 2>/dev/null || echo full)
VARIANT=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('variant',''))" "$D/newstruct_condition.json" 2>/dev/null || echo "")
BUDGET=()
DRILL=0; case "$VARIANT" in d0|d1) DRILL=1;; esac
REAL=0; case "$VARIANT" in w0|d0r|d1r|w3|d1r3|d3) REAL=1;; esac
# w3 / d1r3 (real mode with the three demonstrations): the service is the one of w0 / d1r
CMDS=$VARIANT; case "$VARIANT" in w3) CMDS=w0;; d1r3) CMDS=d1r;; esac   # d3: its own command set (stage, trial, practice, digest; no tune)
if [ $REAL = 1 ]; then
case "$SIM" in
  steps:*) [[ "${SIM#steps:}" =~ ^[0-9]+$ && "$VARIANT" != d3 ]] || { echo "SERVICE FAILED: unknown sim mode $SIM (d3 takes units:<U> only)"; exit 1; }
           BUDGET=(--real-mode --step-budget "${SIM#steps:}" --commands "$CMDS") ;;
  units:*) [[ "${SIM#units:}" =~ ^[0-9]+(\.[0-9]+)?$ && "${SIM#units:}" =~ [1-9] ]] || { echo "SERVICE FAILED: unknown sim mode $SIM"; exit 1; }
           BUDGET=(--real-mode --unit-budget "${SIM#units:}" --commands "$CMDS") ;;
  *) echo "SERVICE FAILED: sim mode $SIM for real-mode variant $VARIANT (must be steps:<N> or units:<U>)"; exit 1 ;;
esac
elif [ $DRILL = 1 ]; then
case "$SIM" in
  full) BUDGET=(--practice) ;;
  steps:*) [[ "${SIM#steps:}" =~ ^[0-9]+$ ]] || { echo "SERVICE FAILED: unknown sim mode $SIM"; exit 1; }
           BUDGET=(--practice --step-budget "${SIM#steps:}") ;;
  *) echo "SERVICE FAILED: unknown sim mode $SIM for variant $VARIANT"; exit 1 ;;
esac
else
case "$SIM" in
  full) ;;
  none) echo "SERVICE NOT STARTED: session $D has sim none (no simulator service)"; exit 1 ;;
  budget:*) BUDGET=(--rollout-budget "${SIM#budget:}") ;;
  *) echo "SERVICE FAILED: unknown sim mode $SIM"; exit 1 ;;
esac
fi
WS=$D/agent-workspace; SOCK=$WS/.ns/service.sock
[ -d "$WS" ] || { echo "SERVICE FAILED: no workspace $WS"; exit 1; }
RUNTIME=$(dirname "$(dirname "$D")")
DEXPY=$RUNTIME/envs/dexjoco/bin/python; HOSTPY=$CHECKOUT/runtime/envs/host/bin/python
read -r TASK GPU < <(python3 -c "import json,sys;o=json.load(open(sys.argv[1]));print(o['task'],o['sim_gpu'])" "$D/operator-input.json")
if bash "$HERE/stop_service.sh" "$D" --check > /dev/null 2>&1; then echo "service of $D already running"; exit 0; fi
RAXENV=()
case "$TASK" in bimanual_hanoi3_wide|bimanual_hanoi4_wide|bimanual_hanoi7_wide) RAXENV=(NEWSTRUCT_RAX="$CHECKOUT") ;;
  *) [ -z "${NEWSTRUCT_RAX:-}" ] || RAXENV=(NEWSTRUCT_RAX="$NEWSTRUCT_RAX") ;; esac
# RAX's simulator environment for this GPU (EGL device, vendor file, XDG runtime dir), nothing else inherited
mapfile -t GPUENV < <(PYTHONPATH=$CHECKOUT RAX_RUNTIME_ROOT=$RUNTIME "$HOSTPY" -c "
import sys
from services.dexjoco.process import simulator_environment
env = simulator_environment(sys.argv[1], base={})
for k in ('CUDA_VISIBLE_DEVICES', 'MUJOCO_GL', 'PYOPENGL_PLATFORM', 'MUJOCO_EGL_DEVICE_ID', '__EGL_VENDOR_LIBRARY_FILENAMES', 'XDG_RUNTIME_DIR'):
    if k in env: print(f'{k}={env[k]}')
" "$GPU")
cd "$D"
# A session with a private temp root (imprint_private_tmp, launch_newstruct.sh NEWSTRUCT_PRIVATE_TMP=1): the service's
# temporary files (the /tmp/shim-run-* work directories of deploys and real-mode episodes hold submitted programs) go to
# a directory of its own under /tmp/rax-<uid>, which no agent's sandbox can read (only /tmp/rax-<uid>/<hash> is
# re-allowed). A short path: multiprocessing's sockets in it must stay under 107 bytes.
PRIVTMP=()
if [ -f "$D/imprint_private_tmp" ] || [ -f "$D/imprint_private_tmp_codex" ]; then
  if [ -s "$D/service_tmp.txt" ]; then ST=$(cat "$D/service_tmp.txt")
  else mkdir -p -m 700 "/tmp/rax-$(id -u)"; ST=$(mktemp -d "/tmp/rax-$(id -u)/svc-XXXXXXXX"); echo "$ST" > "$D/service_tmp.txt"; fi
  mkdir -p -m 700 "$ST"; PRIVTMP=(TMPDIR="$ST")
fi
env -i "${PRIVTMP[@]}" NEWSTRUCT_AUTODRILL="${NEWSTRUCT_AUTODRILL:-0}" NEWSTRUCT_OBSERVER="${NEWSTRUCT_OBSERVER:-0}" NEWSTRUCT_TRIAL_LIMIT="${NEWSTRUCT_TRIAL_LIMIT:-}" HOME="$HOME" USER="${USER:-}" LANG="${LANG:-C.UTF-8}" PATH=/usr/local/bin:/usr/bin:/bin \
    PYTHONPATH="$IMPRINT" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 "${GPUENV[@]}" "${RAXENV[@]}" \
    setsid nohup "$DEXPY" -m newstruct.service --workspace "$WS" --task "$TASK" \
    --ledger "$D/newstruct_ledger.jsonl" --workers "$WORKERS" "${BUDGET[@]}" >> "$D/newstruct_service.log" 2>&1 < /dev/null &
PID=$!
sleep 1
PGID=$(ps -o pgid= -p "$PID" | tr -d ' ' || true)
[ -n "$PGID" ] || { echo "SERVICE FAILED: process $PID exited; see $D/newstruct_service.log"; tail -5 "$D/newstruct_service.log"; exit 1; }
echo "$PID $PGID $(awk '{print $22}' /proc/$PID/stat)" > "$D/newstruct_service.pid"
for i in $(seq 1 120); do [ -S "$SOCK" ] && break; sleep 1; done
[ -S "$SOCK" ] || { echo "SERVICE FAILED: no socket $SOCK after 120 s"; exit 1; }
if [ $REAL = 1 ]; then
  CLIENT=$WS/.agents/skills/learn-with-demo-structure-$VARIANT/tools/rm.py
  [ -f "$CLIENT" ] || { echo "SERVICE FAILED: no real-mode client $CLIENT"; exit 1; }
else
  CLIENT=$(ls "$WS"/.agents/skills/learn-with-demo-structure-[nd]*/tools/ns.py 2>/dev/null | head -1)
fi
REPLY=$(cd "$WS" && "$HOSTPY" -I "$CLIENT" ping 2>&1 || true)
echo "$REPLY" | grep -q '"ok": true' || { echo "SERVICE FAILED: ping: $REPLY"; exit 1; }
BUD=""
if [ $REAL = 1 ]; then
  # real mode: the ping says so, lists the variant's commands and carries the budget in control steps
  echo "$REPLY" | grep -q '"real_mode": true' || { echo "SERVICE FAILED: variant $VARIANT but the ping does not say real_mode: $REPLY"; exit 1; }
  case "$SIM" in
  units:*)
  BUD=$(echo "$REPLY" | python3 -c "import json,sys;r=json.load(sys.stdin);b=r.get('budget');print((f\"budget total_units {b['total_units']} used_units {b['used_units']} remaining_units {b['remaining_units']}\" if b and 'total_units' in b else 'BUDGET MISSING') + ' commands ' + ','.join(r.get('commands', [])))")
  python3 -c "import sys;t=sys.argv[1].split();sys.exit(0 if t[:1]==['budget'] and abs(float(t[2])-float(sys.argv[2]))<1e-9 else 1)" "$BUD" "${SIM#units:}" || { echo "SERVICE FAILED: $SIM but ping says: $BUD"; exit 1; } ;;
  *)
  BUD=$(echo "$REPLY" | python3 -c "import json,sys;r=json.load(sys.stdin);b=r.get('budget');print((f\"budget total_steps {b['total_steps']} used_steps {b['used_steps']} remaining_steps {b['remaining_steps']}\" if b else 'BUDGET MISSING') + ' commands ' + ','.join(r.get('commands', [])))")
  case "$BUD" in "budget total_steps ${SIM#steps:} "*) ;; *) echo "SERVICE FAILED: $SIM but ping says: $BUD"; exit 1;; esac ;;
  esac
  case "$CMDS" in
    w0) echo "$BUD" | grep -q 'trial\|tune' && { echo "SERVICE FAILED: w0 but the service offers trial or tune: $BUD"; exit 1; } ;;
    d0r) { echo "$BUD" | grep -q 'trial' && ! echo "$BUD" | grep -q 'tune'; } || { echo "SERVICE FAILED: d0r commands: $BUD"; exit 1; } ;;
    d1r) echo "$BUD" | grep -q 'tune' || { echo "SERVICE FAILED: d1r but the service does not offer tune: $BUD"; exit 1; } ;;
    d3) { echo "$BUD" | grep -q 'practice' && echo "$BUD" | grep -q 'digest' && ! echo "$BUD" | grep -q 'tune\|ledger'; } \
          || { echo "SERVICE FAILED: d3 commands (practice, digest, no tune, no ledger): $BUD"; exit 1; } ;;
  esac
  BUD=" real mode $SIM: $BUD"
elif [ $DRILL = 1 ]; then
  # practice mode: the ping says so; under a step budget it carries the budget in control steps
  echo "$REPLY" | grep -q '"practice": true' || { echo "SERVICE FAILED: variant $VARIANT but the ping does not say practice: $REPLY"; exit 1; }
  BUD=" practice"
  if [ "$SIM" != full ]; then
    BUD=$(echo "$REPLY" | python3 -c "import json,sys;b=json.load(sys.stdin).get('budget');print(f\"budget total_steps {b['total_steps']} used_steps {b['used_steps']} remaining_steps {b['remaining_steps']}\" if b else 'BUDGET MISSING')")
    case "$BUD" in "budget total_steps ${SIM#steps:} "*) ;; *) echo "SERVICE FAILED: $SIM but ping says: $BUD"; exit 1;; esac
    BUD=" practice $SIM: $BUD"
  fi
  # the segment-practice client of the skill reaches the service too (a ledger of the empty template: no step spent)
  DRILL_PY=$(dirname "$CLIENT")/drill.py
  LREPLY=$(cd "$WS" && "$HOSTPY" -I -B "$DRILL_PY" ledger --program "$(dirname "$(dirname "$CLIENT")")/template/ns" 2>&1 || true)
  echo "$LREPLY" | grep -q '"phases"' || { echo "SERVICE FAILED: drill.py ledger: $LREPLY"; exit 1; }
  if [ "$VARIANT" = d1 ]; then  # the d1 client offers tune (asking for its help runs nothing)
    "$HOSTPY" -I -B "$DRILL_PY" --help 2>&1 | grep -q 'tune' || { echo "SERVICE FAILED: variant d1 but drill.py has no tune"; exit 1; }
    BUD="$BUD tune"
  fi
elif [ "$SIM" != full ]; then
  BUD=$(echo "$REPLY" | python3 -c "import json,sys;b=json.load(sys.stdin).get('budget');print(f\"budget total {b['total']} used {b['used']} remaining {b['remaining']}\" if b else 'BUDGET MISSING')")
  case "$BUD" in "budget total ${SIM#budget:} "*) ;; *) echo "SERVICE FAILED: $SIM but ping says: $BUD"; exit 1;; esac
  BUD=" $SIM: $BUD"
fi
echo "SERVICE OK pid $PID pgid $PGID task $TASK gpu $GPU socket $SOCK$BUD"
