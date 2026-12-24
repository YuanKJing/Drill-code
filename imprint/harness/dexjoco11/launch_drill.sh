#!/usr/bin/env bash
# ONE Drill session (variant d3 of the newstruct practice harness) of an OFFICIAL DexJoCo task under rand_obj, with a
# Claude learner (claude-opus-5-5, effort xhigh): 8 native episodes + 24 practice units with the judged practice
# service (one worker), observer on, then RAX's own formal evaluation of the task: the 150 official episodes
# (seeds 0, 1, 2 x 50 resets) with 4 formal workers. Everything goes through the standard launcher
# (launch_newstruct.sh) of the root's private retargeted harness copy. Modelled on
# ../stage_arrange/launch_fast_claude.sh.
#
#   launch_drill.sh <root> <task> dry     # everything but the agent: workspace, skill, sandbox settings, service
#   CLAUDE_CODE_OAUTH_TOKEN="$(cat ~/.config/rax/claude-experiment.token)" launch_drill.sh <root> <task> run
#
# <root> is made by prepare_root.py <root> --task <task> (private checkout, private runtime with exactly the task's
# three official experts, retargeted harness copy with the arranged-scene patches v1-v3).
# A task with arranged scenes (bimanual_microwave_cook: after 1, 2, 3 sub-goals; bimanual_hanoi: after 1) gets the
# FAST text and up to three subagents: NEWSTRUCT_FAST=sweep-par3-v3, NEWSTRUCT_SUBAGENTS=3. A task without
# (bimanual_assembly) gets the plain d3 skill: no FAST text, no subagents.
# The credential is taken from the environment only; this script never reads, prints or stores it, and the practice
# service is started without it (start_service.sh runs under env -i). Optional: D11_SIM_GPU (default 0),
# D11_MIN_FREE_GB (default 60).
set -euo pipefail
ROOT=$(realpath "${1:?root made by prepare_root.py}"); TASK=${2:?task}; MODE=${3:?dry or run}
CHECKOUT=$ROOT/checkout; RUNTIME=$ROOT/runtime; IMPRINT=$ROOT/retargeted/imprint
case "$MODE" in dry) export NEWSTRUCT_DRY_RUN=1;; run) export NEWSTRUCT_DRY_RUN=0;; *) echo "REFUSED: mode must be dry or run"; exit 2;; esac
MARKER=$ROOT/$MODE-session.txt
[ ! -e "$MARKER" ] || { echo "REFUSED: session marker already exists: $MARKER"; exit 1; }
[ -f "$ROOT/PREPARED.json" ] && [ -f "$IMPRINT/RETARGETED.json" ] && [ -f "$IMPRINT/D11_RETARGETED.txt" ] \
  && [ -f "$IMPRINT/ARRANGE_V3_PATCHED.txt" ] && [ -f "$RUNTIME/reference-demos/dexjoco/$TASK/manifest.json" ] \
  || { echo "REFUSED: $ROOT is not a root prepared for $TASK (prepare_root.py <root> --task $TASK)"; exit 1; }
# the root was prepared for this task; its experts dir holds exactly the three official experts; arranged scenes or not
TOP=$(python3 - "$ROOT" "$TASK" <<'PY'
import json, sys
from pathlib import Path
root, task = Path(sys.argv[1]), sys.argv[2]
prepared = json.loads((root / 'PREPARED.json').read_text())
folder = root / 'runtime/reference-demos/dexjoco' / task
manifest = json.loads((folder / 'manifest.json').read_text())
present = sorted(p.name for p in (folder / 'experts').iterdir())
arranged = json.loads((root / 'retargeted/imprint/RETARGETED.json').read_text())['arranged']
# the three official experts and nothing else; or none at all in a root prepared with --no-demos
ok = (prepared['task'] == task and manifest['task'] == task and manifest.get('regime') == 'rand_obj'
      and len(manifest['experts']) == (3 if prepared['demonstrations']['experts'] else 0) and present == sorted(manifest['experts'])
      and prepared['arranged_after'] == arranged.get(task, 0))
print(prepared['arranged_after'] if ok else 'BAD')
PY
)
case "$TOP" in ''|BAD) echo "REFUSED: $ROOT was not prepared for $TASK, or its experts dir is not exactly the three official experts"; exit 1;; esac
[ -n "$(ls "$RUNTIME/reference-demos/dexjoco/$TASK/experts")" ] || echo "NOTE: $TASK has no experts in this root: a launch WITHOUT demonstrations and goal images"
if [ "$MODE" = run ]; then
  if [ "${NEWSTRUCT_AGENT:-claude}" = claude ] && [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" ] && [ -z "${ANTHROPIC_API_KEY:-}" ] && [ -z "${OPENROUTER_API_KEY:-}" ]; then
    echo 'REFUSED: set CLAUDE_CODE_OAUTH_TOKEN (default provider claude-login), ANTHROPIC_API_KEY (with NEWSTRUCT_PROVIDER=anthropic), or OPENROUTER_API_KEY (with NEWSTRUCT_PROVIDER=openrouter)'
    exit 1
  fi
  FREE=$(df -BG --output=avail "$RUNTIME/" | tail -1 | tr -dc 0-9)
  [ "$FREE" -ge "${D11_MIN_FREE_GB:-60}" ] || { echo "REFUSED: only $FREE GB free where the runtime is (need ${D11_MIN_FREE_GB:-60})"; exit 1; }
else
  unset CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY OPENROUTER_API_KEY
fi
export PYTHONDONTWRITEBYTECODE=1
export PATH="$CHECKOUT/runtime/envs/host/bin:$HOME/.local/bin:$PATH"
export NEWSTRUCT_AGENT=${NEWSTRUCT_AGENT:-claude} NEWSTRUCT_EFFORT=${NEWSTRUCT_EFFORT:-xhigh} NEWSTRUCT_CLAUDE_MODEL=${NEWSTRUCT_CLAUDE_MODEL:-claude-opus-5-5}
if [ "$NEWSTRUCT_AGENT" = claude ] && [ -z "${NEWSTRUCT_PROVIDER:-}" ] && [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then
  if [ -n "${ANTHROPIC_API_KEY:-}" ]; then export NEWSTRUCT_PROVIDER=anthropic
  elif [ -n "${OPENROUTER_API_KEY:-}" ]; then export NEWSTRUCT_PROVIDER=openrouter; fi
fi
export NEWSTRUCT_SIM=units:24 NEWSTRUCT_SERVICE_WORKERS=1
# RAX's own official protocol of the task: the 150 official evaluation episodes, 4 formal workers
export NEWSTRUCT_FORMAL_EPISODES=150 NEWSTRUCT_FORMAL_WORKERS=4
export NEWSTRUCT_EXPLORATION_START=0 NEWSTRUCT_FORMAL_START=0
export NEWSTRUCT_PRIVATE_TMP=1 NEWSTRUCT_PROTOCOL_FIRST=1
export NEWSTRUCT_RETRY=1 NEWSTRUCT_RETRY_GUIDANCE=manual-general32-v1
export NEWSTRUCT_EXPERIENCE=general-v1 NEWSTRUCT_OBSERVER=1 NEWSTRUCT_RAX="$CHECKOUT"
# Sandbox read denials: the project tree, every work directory, this root (RAX re-allows the workspace, the run tree,
# the robot socket directory and the Python environments), the credential and provider folders, other experiments.
HIDE="$HOME/rax $ROOT $HOME/.config/rax $HOME/.config/rax-newstruct $HOME/.config/rax-newstruct-official"
for d in "$HOME"/microwave-pilot-* "$HOME"/assembly-manual-* "$HOME"/assembly-original-* "$HOME"/assembly-guidance-* "$HOME"/block-stack-* "$HOME"/cook-pack-* "$HOME"/dexjoco11-*; do
  [ -e "$d" ] && HIDE="$HIDE $d"
done
# another machine: its own project tree, work directories and inputs (space-separated paths; ops/lib.sh sets it); unset = no change
HIDE="$HIDE${D11_HIDE_EXTRA:+ $D11_HIDE_EXTRA}"
export NEWSTRUCT_HIDE="$HIDE"
unset NEWSTRUCT_PROGRAM_SEED NEWSTRUCT_TRIAL_LIMIT NEWSTRUCT_SKILL_EXTRA NEWSTRUCT_AUTODRILL NEWSTRUCT_SUBAGENTS NEWSTRUCT_FAST
if [ "$TOP" -gt 0 ]; then
  export NEWSTRUCT_FAST=sweep-par3-v3 NEWSTRUCT_SUBAGENTS=3
  echo "arranged scenes after 1..$TOP sub-goals of $TASK: FAST text sweep-par3-v3, up to 3 subagents"
else
  echo "no arranged scenes for $TASK: the plain d3 skill, no FAST text, no subagents"
fi
PYTHONPATH="$CHECKOUT" "$RUNTIME/envs/host/bin/python" "$IMPRINT/harness/newstruct/sandbox_preflight.py"
exec bash "$IMPRINT/harness/newstruct/launch_newstruct.sh" "$CHECKOUT" "$RUNTIME" "$IMPRINT" "$TASK" d3 "${D11_SIM_GPU:-0}" 8 "$MARKER"
