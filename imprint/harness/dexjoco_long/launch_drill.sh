#!/usr/bin/env bash
# ONE Drill session of a task of the extended long-horizon suite with a Claude learner (claude-opus-5-5, effort xhigh)
# in the FROZEN Drill configuration, exactly as ../dexjoco11/launch_drill.sh sets it for a task with arranged scenes
# and as ../stage_arrange/launch_fast_claude.sh <root> <mode> sweep-par3-v3 xhigh sets it for bimanual_cook_pack:
# variant d3, 8 native episodes + 24 practice units (NEWSTRUCT_SIM=units:24) with the judged practice service (one
# worker), physical retry with guidance manual-general32-v1, experience general-v1, observer on, the arranged scenes
# with the FAST text sweep-par3-v3 and up to 3 subagents; then RAX's own formal evaluation on 60 layouts with 4
# workers, formal start seed 0 (as every earlier session of these custom tasks). Everything goes through the standard
# launcher (launch_newstruct.sh) of the root's private retargeted harness copy.
#
#   launch_drill.sh <root> <task> dry     # everything but the agent: workspace, skill, sandbox settings, service
#   CLAUDE_CODE_OAUTH_TOKEN="$(cat ~/.config/rax/claude-experiment.token)" launch_drill.sh <root> <task> run
#
# <root> is made by prepare_root.py <root> --task <task>. The credential is taken from the environment only; this
# script never reads, prints or stores it, and the practice service is started without it (start_service.sh runs
# under env -i). Optional: LONG_SIM_GPU (default 0), LONG_MIN_FREE_GB (default 60). Another host: the LONG_... input
# variables of host_paths.py must be set as they were for prepare_root.py (they also extend the sandbox deny list).
set -euo pipefail
ROOT=$(realpath "${1:?root made by prepare_root.py}"); TASK=${2:?task}; MODE=${3:?dry or run}
HERE=$(cd "$(dirname "$0")" && pwd)
CHECKOUT=$ROOT/checkout; RUNTIME=$ROOT/runtime; IMPRINT=$ROOT/retargeted/imprint
case "$MODE" in dry) export NEWSTRUCT_DRY_RUN=1;; run) export NEWSTRUCT_DRY_RUN=0;; *) echo "REFUSED: mode must be dry or run"; exit 2;; esac
MARKER=$ROOT/$MODE-session.txt
[ ! -e "$MARKER" ] || { echo "REFUSED: session marker already exists: $MARKER"; exit 1; }
[ -f "$ROOT/LONG_PREPARED.json" ] && [ -f "$IMPRINT/RETARGETED.json" ] && [ -f "$IMPRINT/ARRANGE_V3_PATCHED.txt" ] \
  || { echo "REFUSED: $ROOT is not a root prepared for $TASK (prepare_root.py <root> --task $TASK)"; exit 1; }
[ ! -e "$ROOT/LAUNCHER.txt" ] || [ "$(cat "$ROOT/LAUNCHER.txt")" = drill ] \
  || { echo "REFUSED: $ROOT was used for a native RAX launch (launch_rax.sh); use a fresh root"; exit 1; }
# the root was prepared for THIS task; its demonstrations, goal image and arranged scenes are what the table says
TOP=$(python3 -B - "$ROOT" "$TASK" "$HERE" <<'PY'
import importlib.util, json, re, sys
from pathlib import Path
root, task, here = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
s = importlib.util.spec_from_file_location('long_tasks_for_launch', here / 'long_tasks.py'); t = importlib.util.module_from_spec(s); s.loader.exec_module(t)
if task not in t.TASKS:
    print('BAD'); sys.exit(0)
spec = t.TASKS[task]
prepared = json.loads((root / 'LONG_PREPARED.json').read_text())
folder = root / 'runtime/reference-demos/dexjoco' / task
experts = sorted(p.name for p in (folder / 'experts').iterdir()) if (folder / 'experts').is_dir() else []
top = json.loads(re.search(r'^TOP = (\{.*\})', (root / 'retargeted/imprint/newstruct/arrange.py').read_text(), re.M).group(1))
ok = (prepared['task'] == task and prepared['arranged_after'] == spec['top'] == top.get(task, 0) and spec['top'] >= 1
      and experts == prepared['experts'] and len(experts) == max(spec['rax_experts'], spec['skill_demos'])
      and (folder / 'goal.jpg').is_file() == (spec['goal'] == 'rendered')
      and (root / 'checkout' / spec['installed']).is_file())
print(spec['top'] if ok else 'BAD')
PY
)
case "$TOP" in ''|BAD) echo "REFUSED: $ROOT was not prepared for $TASK, or its task files, experts, goal image or arranged scenes are not what long_tasks.py says"; exit 1;; esac
if [ "$MODE" = run ]; then
  if [ "${NEWSTRUCT_AGENT:-claude}" = claude ] && [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" ] && [ -z "${ANTHROPIC_API_KEY:-}" ] && [ -z "${OPENROUTER_API_KEY:-}" ]; then
    echo 'REFUSED: set CLAUDE_CODE_OAUTH_TOKEN (default provider claude-login), ANTHROPIC_API_KEY (with NEWSTRUCT_PROVIDER=anthropic), or OPENROUTER_API_KEY (with NEWSTRUCT_PROVIDER=openrouter)'
    exit 1
  fi
  FREE=$(df -BG --output=avail "$RUNTIME/" | tail -1 | tr -dc 0-9)
  [ "$FREE" -ge "${LONG_MIN_FREE_GB:-60}" ] || { echo "REFUSED: only $FREE GB free where the runtime is (need ${LONG_MIN_FREE_GB:-60})"; exit 1; }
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
# formal evaluation of a custom task: the first 60 layouts, 4 workers, start seed 0
export NEWSTRUCT_FORMAL_EPISODES=60 NEWSTRUCT_FORMAL_WORKERS=4
export NEWSTRUCT_EXPLORATION_START=0 NEWSTRUCT_FORMAL_START=0
export NEWSTRUCT_PRIVATE_TMP=1 NEWSTRUCT_PROTOCOL_FIRST=1
export NEWSTRUCT_RETRY=1 NEWSTRUCT_RETRY_GUIDANCE=manual-general32-v1
export NEWSTRUCT_EXPERIENCE=general-v1 NEWSTRUCT_OBSERVER=1 NEWSTRUCT_RAX="$CHECKOUT"
# Sandbox read denials: the project tree, every work directory, this root (RAX re-allows the workspace, the run tree,
# the robot socket directory and the Python environments), the credential and provider folders, other experiments.
HIDE="$HOME/rax $ROOT $HOME/.config/rax $HOME/.config/rax-newstruct $HOME/.config/rax-newstruct-official"
for d in "$HOME"/microwave-pilot-* "$HOME"/assembly-manual-* "$HOME"/assembly-original-* "$HOME"/assembly-guidance-* "$HOME"/block-stack-* "$HOME"/cook-pack-* "$HOME"/dexjoco11-* "$HOME"/dexjoco-long-* "$HOME"/hanoi7-*; do
  [ -e "$d" ] && HIDE="$HIDE $d"
done
# ... and the operator paths in use on THIS host that the list above does not cover (host_paths.py: the code, every
# input, LONG_HIDE_EXTRA; nothing on the host the suite was built on, where they all lie under the paths above)
HIDE="$HIDE $(python3 -B "$HERE/host_paths.py" hide "$ROOT")"
export NEWSTRUCT_HIDE="$HIDE"
unset NEWSTRUCT_PROGRAM_SEED NEWSTRUCT_TRIAL_LIMIT NEWSTRUCT_SKILL_EXTRA NEWSTRUCT_AUTODRILL NEWSTRUCT_SUBAGENTS NEWSTRUCT_FAST
export NEWSTRUCT_FAST=sweep-par3-v3 NEWSTRUCT_SUBAGENTS=3
echo "arranged scenes after 1..$TOP sub-goals of $TASK: FAST text sweep-par3-v3, up to 3 subagents"
echo drill > "$ROOT/LAUNCHER.txt"
PYTHONPATH="$CHECKOUT" "$RUNTIME/envs/host/bin/python" "$IMPRINT/harness/newstruct/sandbox_preflight.py"
exec bash "$IMPRINT/harness/newstruct/launch_newstruct.sh" "$CHECKOUT" "$RUNTIME" "$IMPRINT" "$TASK" d3 "${LONG_SIM_GPU:-0}" 8 "$MARKER"
