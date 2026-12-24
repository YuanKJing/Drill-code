#!/usr/bin/env bash
# New-structure conditions N0 / N1 / N3 (imprint/newstruct/DESIGN.md): one RAX session with Claude or Codex on a wide task, RAX's
# own expert episodes OFF (goal images only, as (a)), plus the skill learn-with-demo-structure-<v> (our demo copies with
# real-robot information only, the five-block template, the brief tools, the simulator-service client), the sandbox
# additionally denied /home/ywang/rax and /home/ywang/rapid_port, and the inner-loop simulator service next to it.
# Formal: 150 episodes, 4 workers, as the (b) runs. NEWSTRUCT_FORMAL_EPISODES (default 150) sets another number of formal
# layouts (the first N of the same held-out collection); the cell launchers pass MAIN2_FORMAL_EPISODES through it.
#   launch_newstruct.sh <rax-dexjoco checkout> <RAX_RUNTIME_ROOT> <imprint dir> <task> <n0|n1|n3|d0|d1|w0|d0r|d1r|w3|d1r3|d3> <sim gpu> <episodes> <marker file>
# Prints SKILL OK / SANDBOX OK / SERVICE OK / LAUNCHED <config>, or a line with FAILED / REFUSED.
# NEWSTRUCT_DRY_RUN=1: everything but the agent (the workspace is prepared by dry_prepare.py; no login, no model).
# NEWSTRUCT_SIM: full (default: the simulator service, unlimited, as before), budget:<N> (the service with at most N
# simulated episodes for the session: service.py --rollout-budget N), none (no service, no watcher, no socket, no
# tools/ns.py, no simulator text in the skill). Recorded as "sim" in newstruct_condition.json.
# Variant d0 (Drill v1, imprint/newstruct/PRACTICE.md: segment practice, no demos): NEWSTRUCT_SIM is full (the service
# in practice mode, no budget: service.py --practice) or steps:<N> (at most N simulated control steps for the session:
# service.py --practice --step-budget N); the skill also ships tools/drill.py (stage / trial / ledger). Not with
# NEWSTRUCT_TRIAL_LIMIT.
# Variant d1 (Drill v1b/v1c: d0 plus the automatic inner loop `tune` with labels; PRACTICE.md): launched exactly as
# d0 (same NEWSTRUCT_SIM values, same service options); its skill is learn-with-demo-structure-d1, whose
# tools/drill.py also has `tune`, and its marker is NEWSTRUCT_D1.
# Variants w0, d0r, d1r (Drill v2, real mode; PRACTICE.md "Real mode"): NEWSTRUCT_SIM must be steps:<N>; the service
# runs with --real-mode --step-budget N --commands <variant> (w0 whole episodes; d0r + stage / trial; d1r + tune); the
# skill ships tools/rm.py only; markers NEWSTRUCT_W0 / NEWSTRUCT_D0R / NEWSTRUCT_D1R.
# Variants w3, d1r3 (real mode with the three demonstrations) are launched as w0 / d1r. For the real-mode variants (w0 d0r d1r
# w3 d1r3) NEWSTRUCT_SIM may also be units:<U> (a positive integer or decimal): the service runs with --real-mode
# --unit-budget U --commands <variant> (a budget in whole-episode rollout units, PRACTICE.md "Unit budget"; the steps are
# recorded, not budgeted) and the skill states the budget in units. Condition name "(<variant>-u<U>)".
# Variant d3 (Drill v3, judged segment practice with the three demonstrations; PRACTICE.md "Drill v3 (d3)"): NEWSTRUCT_SIM must be
# units:<U> (the service runs --real-mode --unit-budget U --commands d3: stage / trial judged on the operator's view of the end
# state, practice, digest; no tune, no ledger); tasks bimanual_hanoi_wide, bimanual_hanoi3_wide and bimanual_hanoi7_wide only
# (build_skill.py refuses the others); marker NEWSTRUCT_D3; condition name "(d3-u<U>)".
# NEWSTRUCT_SERVICE_WORKERS: worker processes of the simulator service (default 8).
# NEWSTRUCT_EFFORT: the agent's reasoning effort (default xhigh; medium needs the AGENT_EFFORTS patch, patch_checkout.py).
# NEWSTRUCT_PRIVATE_TMP=1 (default off, behaviour unchanged): the session gets a private temp root. The
# session folder gets the file imprint_private_tmp (agent_host.environment then sets CLAUDE_CODE_TMPDIR to the session's
# own robot-socket directory /tmp/rax-<uid>/<hash>, so Claude Code's temp folder is no longer the shared
# /tmp/claude-<uid>); /tmp/claude-<uid> (every other session's temp files and the operator's own Claude Code temp folder)
# and the /tmp/shim-run-* directories existing now are added to the sandbox's denied paths; start_service.sh gives the
# simulator service a private TMPDIR too (no new /tmp/shim-run-* directories).
# Tasks bimanual_hanoi3_wide / bimanual_hanoi4_wide / bimanual_hanoi7_wide (the longer Hanoi; the real-mode variants, and
# n0 / n3 with sim none): install them first
# with harness/hanoi_long/apply_hanoi_long.sh <checkout> <runtime>; the service then reads RAX's code from <checkout>.
# After the session: stop_service.sh <session> (the watcher started here does it when the exploring agent ends), then
# remove_marker.sh <runtime> <task> once no session of the task is live.
set -u
CHECKOUT=$(realpath "$1"); RUNTIME=$(realpath "$2"); IMPRINT=$(realpath "$3"); TASK=$4; VAR=$5; GPU=$6; EPS=$7; MARKER=$8
AGENT=${NEWSTRUCT_AGENT:-claude}
SIM=${NEWSTRUCT_SIM:-full}
DRILL=0; case "$VAR" in d0|d1) DRILL=1;; esac
REAL=0; case "$VAR" in w0|d0r|d1r|w3|d1r3|d3) REAL=1;; esac
DEMOS=0; case "$VAR" in w3|d1r3|d3) DEMOS=1;; esac
[ "$TASK" != bimanual_block_stack6 ] || DEMOS=0   # This custom task has zero experts, including its d3 variant.
if [ $REAL = 1 ]; then
if [ "$VAR" = d3 ] && [[ "$SIM" != units:* ]]; then
  echo "CONFIGURE FAILED: NEWSTRUCT_SIM of d3 must be units:<U> (a positive number; judged segment practice counts its budget in rollout units)"; exit 1
fi
case "$SIM" in steps:*) [[ "${SIM#steps:}" =~ ^[0-9]+$ ]] || { echo "CONFIGURE FAILED: NEWSTRUCT_SIM of $VAR must be steps:<N> or units:<U>"; exit 1; } ;;
  units:*) [[ "${SIM#units:}" =~ ^[0-9]+(\.[0-9]+)?$ && "${SIM#units:}" =~ [1-9] ]] || { echo "CONFIGURE FAILED: NEWSTRUCT_SIM of $VAR must be steps:<N> or units:<U> (a positive number)"; exit 1; } ;;
  *) echo "CONFIGURE FAILED: NEWSTRUCT_SIM of $VAR must be steps:<N> or units:<U> (real mode always has a budget)"; exit 1 ;; esac
if [ -n "${NEWSTRUCT_TRIAL_LIMIT:-}" ]; then
  echo "CONFIGURE FAILED: NEWSTRUCT_TRIAL_LIMIT (the L100 trial budget) cannot be combined with variant $VAR (real mode)"; exit 1
fi
elif [ $DRILL = 1 ]; then
case "$SIM" in full) ;; steps:*) [[ "${SIM#steps:}" =~ ^[0-9]+$ ]] || { echo "CONFIGURE FAILED: NEWSTRUCT_SIM of $VAR must be full or steps:<N>"; exit 1; } ;;
  *) echo "CONFIGURE FAILED: NEWSTRUCT_SIM of $VAR must be full or steps:<N>"; exit 1 ;; esac
if [ -n "${NEWSTRUCT_TRIAL_LIMIT:-}" ]; then
  echo "CONFIGURE FAILED: NEWSTRUCT_TRIAL_LIMIT (the L100 trial budget) cannot be combined with variant $VAR (practice mode)"; exit 1
fi
else
case "$SIM" in full|none) ;; budget:*) [[ "${SIM#budget:}" =~ ^[0-9]+$ ]] || { echo "CONFIGURE FAILED: NEWSTRUCT_SIM must be full, none or budget:<N>"; exit 1; } ;;
  *) echo "CONFIGURE FAILED: NEWSTRUCT_SIM must be full, none or budget:<N>"; exit 1 ;; esac
if [ "$SIM" != full ] && [ -n "${NEWSTRUCT_TRIAL_LIMIT:-}" ]; then
  echo "CONFIGURE FAILED: NEWSTRUCT_TRIAL_LIMIT (the L100 trial budget) cannot be combined with NEWSTRUCT_SIM=$SIM"; exit 1
fi
fi
PROVIDER_HOME=${NEWSTRUCT_PROVIDER_HOME:-$HOME/.config/rax-newstruct}
PROFILE=${NEWSTRUCT_PROFILE:-openai}
case "$AGENT" in
  claude) PROVIDER=claude-login; EXTRA=() ;;
  codex) PROVIDER=custom; EXTRA=(--provider-home "$PROVIDER_HOME" --profile "$PROFILE") ;;
  *) echo "CONFIGURE FAILED: NEWSTRUCT_AGENT must be claude or codex"; exit 1 ;;
esac
export NEWSTRUCT_PROVIDER_HOME="$PROVIDER_HOME" NEWSTRUCT_PROFILE="$PROFILE"
HERE=$IMPRINT/harness/newstruct; SKILL=learn-with-demo-structure-$VAR
export RAX_RUNTIME_ROOT=$RUNTIME PATH=$CHECKOUT/runtime/envs/host/bin:$HOME/.local/bin:$PATH
cd "$CHECKOUT" || exit 1
echo "start $(date -u) host $(hostname) task $TASK variant $VAR sim $SIM gpu $GPU eps $EPS"
# One launch at a time on this host: the skill folder in the checkout holds the demos of the task being launched
# until the session has copied it into its workspace.
exec 9> "$RUNTIME/.newstruct-launch.lock"
flock -w 900 9 || { echo "CONFIGURE FAILED: another new-structure launch holds $RUNTIME/.newstruct-launch.lock"; exit 1; }
bash "$HERE/apply_newstruct.sh" "$CHECKOUT" "$RUNTIME" "$TASK" "$VAR" "$SIM" || { echo "CONFIGURE FAILED: apply_newstruct.sh"; exit 1; }
if [ -n "${NEWSTRUCT_TRIAL_LIMIT:-}" ]; then
  printf '\n## Hard interaction budget\nYou have at most %s simulator trials TOTAL across run, batch and deploy, including failed trials. Batch charges one trial per program x variant x layout. solve/sens are disabled. Each trial is capped at 1500 steps. You also have %s RAX exploration episodes. Use small batches, track remaining budget, and freeze/submit your best program when exhausted. No extra trials will be granted.\n' "$NEWSTRUCT_TRIAL_LIMIT" "$EPS" >> "$CHECKOUT/agent_skills/control/dexjoco/$SKILL/SKILL.md"
fi
LAYOUT_ARGS=()
[ -z "${NEWSTRUCT_FORMAL_START:-}" ] || LAYOUT_ARGS+=(--formal-seed "$NEWSTRUCT_FORMAL_START")
[ -z "${NEWSTRUCT_EXPLORATION_START:-}" ] || LAYOUT_ARGS+=(--exploration-start-seed "$NEWSTRUCT_EXPLORATION_START")
CFG=$(runtime/envs/host/bin/python scripts/configure_auto_research.py --task "$TASK" --sim-gpu "$GPU" --episodes "$EPS" --agent-cli "$AGENT" --agent-provider "$PROVIDER" --agent-effort "${NEWSTRUCT_EFFORT:-xhigh}" --demonstration-context terminal_state --expert-demonstrations 0 --external-perception off --formal-episodes "${NEWSTRUCT_FORMAL_EPISODES:-150}" --formal-workers "${NEWSTRUCT_FORMAL_WORKERS:-4}" "${LAYOUT_ARGS[@]}" | tail -1)
case "$CFG" in /*operator-input.json) ;; *) echo "CONFIGURE FAILED: $CFG"; exit 1;; esac
D=$(dirname "$CFG")
printf '%s\n' "${NEWSTRUCT_EFFORT:-xhigh}" > "$D/codex_effort.txt"
printf '%s\n' "${NEWSTRUCT_TRIAL_LIMIT:-}" > "$D/trial_limit.txt"
grep -h '"expert_demonstrations"\|"demonstration_context"' "$CFG"
cp "$RUNTIME/newstruct-manifests/${TASK}_$VAR.json" "$D/newstruct_skill_manifest.json"
# Sandbox read denials: this repository (all of it: analyses, results, other conditions, the RAX checkouts, DexJoCo)
# and the RAPID port, written BEFORE the agent's settings are (RAX re-allows the workspace, the run tree, the robot
# socket dir and the Python environments).
# the project tree, the RAPID port and the /data work dirs, whatever imprint copy this launch uses (a frozen copy
# under ~/rax/frozen must not narrow it); only existing paths
HIDE=${NEWSTRUCT_HIDE:-"$HOME/rax $(realpath "$IMPRINT/..") $HOME/rapid_port /data/ywang"}
HIDE="$HIDE $PROVIDER_HOME"
PRIVATE_TMP=0
if [ "${NEWSTRUCT_PRIVATE_TMP:-0}" = 1 ]; then
  PRIVATE_TMP=1
  HIDE="$HIDE /tmp/claude-$(id -u) $(ls -d /tmp/shim-run-* 2>/dev/null | tr '\n' ' ')"
  # Claude: CLAUDE_CODE_TMPDIR (agent_host.environment, patch_checkout.py). Codex: TMPDIR for its commands, set in its
  # config by codex_official.py (NEWSTRUCT_CODEX_COMPAT); that file is read from this flag.
  if [ "$AGENT" = claude ]; then : > "$D/imprint_private_tmp"; else : > "$D/imprint_private_tmp_codex"; fi
fi
# NEWSTRUCT_PROTOCOL_FIRST=1 (default off): the skill's protocol is put above RAX's workflow where the agent reads
# it: a banner on top of the workspace's AGENTS.md and the operator's start prompt (Codex: codex_official.py; Claude:
# claude_protocol.py, whose workspace reads AGENTS.md through CLAUDE.md = "@AGENTS.md"), both saying that
# step 1 of the AGENTS.md workflow (manual control, manual success first) does not apply to this session.
if [ "${NEWSTRUCT_PROTOCOL_FIRST:-0}" = 1 ]; then
  [ "$AGENT" = codex ] || [ "$AGENT" = claude ] || { echo "CONFIGURE FAILED: NEWSTRUCT_PROTOCOL_FIRST=1 needs the claude or the codex agent"; exit 1; }
  cat > "$D/imprint_protocol_banner.md" <<BANNER
> **Protocol of this session: it replaces the workflow below where they differ.** This session follows the skill \`$SKILL\`
> (\`.agents/skills/$SKILL/SKILL.md\`; read it completely first). **Step 1 below does not apply**: do not control the robot
> by hand, do not start an exploration episode for manual control, and do not wait for a manual success. None is needed to
> write, practise, register, rehearse or submit the program (RAX checks only that the bundle exists and, for \`submit\`, that
> a rehearsal of that exact bundle ran cleanly to its end); "report the blocker" does not apply to a missing manual
> success. Build the program from the task text, the goal images and the demonstrations as the skill says, practise it as the
> skill says, and keep the exploration episodes for rehearsals of the frozen bundle. Steps 2 to 4 below stand.
BANNER
  cat > "$D/imprint_exec_prompt.txt" <<PROMPT
Read TASK.md and MCP_SESSION.md and call \`status\`. Then read \`.agents/skills/$SKILL/SKILL.md\` completely: this session follows that protocol, which replaces step 1 of the AGENTS.md workflow. Do NOT control the robot by hand and do NOT start an exploration episode for manual control; a manual success is not required for anything in this session. Run the brief tool on the demonstrations, write the program, and practise it as the skill says; use exploration episodes only to rehearse the frozen bundle. Steps 2 to 4 of the AGENTS.md workflow stand.
PROMPT
  if [ "${NEWSTRUCT_RETRY_GUIDANCE:-}" = manual-rest32-v1 ]; then
    cat > "$D/imprint_protocol_banner.md" <<BANNER
> **Manual-exploration DRILL variant.** Read TASK.md and the complete skill \`$SKILL\`, especially SUCCESS_FIRST.md.
> Native manual-robot-control is permitted and encouraged: first obtain a connected whole-task success through observed
> step-by-step exploration, then write and practise your own program. No inherited solution is supplied.
> Follow the 8-native +24-unit budget, 8-unit diagnostic checkpoint, 12-unit pre-success cap and no-success stopping rule
> in SUCCESS_FIRST.md. Stop without submission if that rule fires; do not request more budget.
BANNER
    cat > "$D/imprint_exec_prompt.txt" <<PROMPT
Read TASK.md and MCP_SESSION.md, call status, then read .agents/skills/$SKILL/SKILL.md completely and SUCCESS_FIRST.md first. This session permits native manual-robot-control. Seek a connected manual success before automating; measure geometry from public observations and the supplied demos. After each failed attempt inspect images and record a diagnosis before another attempt. Budget:8 native episodes total plus24 practice units; checkpoint at8 units and no more than12 practice units before first connected success. Stop without submission if all8 native episodes and12 units are spent without a whole-task success. Preserve at least12 units for after first success. Use the table-supported rest-boundary strategy described in SUCCESS_FIRST.md if physically feasible and consistent with the task. Learn all code, poses and parameters yourself. No formal outcomes are available for learning.
PROMPT
  fi
  if [ "${NEWSTRUCT_RETRY_GUIDANCE:-}" = manual-general32-v1 ]; then
    cat > "$D/imprint_protocol_banner.md" <<BANNER
> **Manual-exploration DRILL variant.** Read the complete skill \`$SKILL\` and SUCCESS_FIRST.md.
> Native manual-robot-control is permitted for observed exploration before or while developing code.
> After a failure inspect images and write a diagnosis before another attempt. Learn your own phases and rest boundaries.
> Budget: 8 native episodes total plus 24 practice units; no pre-success cap or success-based stopping rule.
> Submit the best normally qualified unchanged bundle regardless of development success; formal evaluation remains separate.
BANNER
    cat > "$D/imprint_exec_prompt.txt" <<PROMPT
Read TASK.md and MCP_SESSION.md, call status, then read .agents/skills/$SKILL/SKILL.md completely and SUCCESS_FIRST.md. Native manual-robot-control is permitted. Learn code, geometry, parameters and any rest boundaries from your public observations and supplied demos. After each failed attempt inspect images and record a diagnosis before retrying. Budget: 8 native episodes total plus 24 practice units. Reserve native capacity to rehearse the final bundle. There is no pre-success practice cap or no-success stopping rule; submit the best normally qualified unchanged bundle even if whole-task success has not been achieved. Formal outcomes are never learning inputs.
PROMPT
  fi
  if [ "${NEWSTRUCT_RETRY_GUIDANCE:-}" = manual-flex32-v2 ]; then
    [ "$EPS" = 32 ] && [ "$SIM" = units:32 ] || { echo "CONFIGURE FAILED: flexible shared budget needs 32/32 ceilings"; exit 1; }
    PYTHONPATH="$IMPRINT" python3 -B - "$D" <<'PYBUDGET'
import sys
from newstruct.shared_budget import SharedBudget
SharedBudget(sys.argv[1]).initialize(32)
PYBUDGET
    cat > "$D/imprint_protocol_banner.md" <<BANNER
> **DRILL manual-flex32-v2.** Follow the native RAX manual-first workflow and read the complete skill \`$SKILL\`.
> One shared budget: 32 episode-equivalent units TOTAL across native episodes and optional practice; you choose allocation.
> Program phases, checks, rest boundaries and recovery are optional. Failed checks default to retry then continue; explicit stopping remains available.
> Diagnose observed failures, leave episode-step headroom and rehearse the final candidate on fresh layouts before submission.
BANNER
    cat > "$D/imprint_exec_prompt.txt" <<PROMPT
Read TASK.md and MCP_SESSION.md, call status, and read .agents/skills/$SKILL/SKILL.md. Follow native manual-robot-control until a complete manual success or a documented conclusion that it cannot be obtained, then develop and rehearse the controller. Native episodes and practice share 32 total units; choose their allocation. Structure and local practice are optional. Inspect images after failures, measure whole-program steps and recovery headroom, and rehearse the final candidate on fresh layouts. Submit the best normally qualified bundle regardless of development success. Formal outcomes are never learning inputs.
PROMPT
  fi
  if [ "${NEWSTRUCT_RETRY_GUIDANCE:-}" = general-practice32-v2 ]; then
    python3 - "$D" <<'PY'
from pathlib import Path
import sys
for name in ('imprint_protocol_banner.md', 'imprint_exec_prompt.txt'):
    path = Path(sys.argv[1]) / name
    text = path.read_text().replace(
        'keep the exploration episodes for rehearsals of the frozen bundle.',
        'use exploration rehearsals for candidate diagnosis, correction and final validation.')
    text = text.replace('use exploration episodes only to rehearse the frozen bundle.',
                        'use exploration rehearsals to diagnose candidates, correct failures and validate the final bundle.')
    path.write_text(text)
PY
  fi
fi
if [ "$TASK" = bimanual_block_stack6 ]; then
  [ "${NEWSTRUCT_PROTOCOL_FIRST:-0}" = 1 ] && [ "${NEWSTRUCT_RETRY_GUIDANCE:-}" = manual-general32-v1 ] || { echo "CONFIGURE FAILED: block task requires generic manual exploration"; exit 1; }
  python3 - "$D/imprint_exec_prompt.txt" <<'PYBLOCK'
from pathlib import Path
import sys
p = Path(sys.argv[1])
p.write_text(p.read_text().replace('supplied demos', 'the supplied goal image (there are no expert demonstrations)'))
PYBLOCK
fi
for p in $HIDE; do [ -e "$p" ] && echo "$p"; done | sort -u > "$D/imprint_hidden.txt"
# What this session is (operator side)
python3 - "$D" "$TASK" "$VAR" "$SKILL" "$IMPRINT" "$CHECKOUT/agent_skills/control/dexjoco/$SKILL" "$SIM" <<'PY'
import hashlib, json, os, subprocess, sys, time
from pathlib import Path
d, task, var, skill, imprint, src, sim = sys.argv[1:]
extra = os.environ.get('NEWSTRUCT_SKILL_EXTRA', '')  # build_skill.py skill_extra (k1: the d3 text's advice in a w3 text)
experience = os.environ.get('NEWSTRUCT_EXPERIENCE', '')
retry = os.environ.get('NEWSTRUCT_RETRY', '')
files = {p.relative_to(src).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
         for p in sorted(Path(src).rglob('*')) if p.is_file()}
commit = subprocess.run(['git', '-C', imprint, 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(['git', '-C', imprint, 'status', '--porcelain', 'harness/newstruct', 'newstruct', 'experience'],
                            capture_output=True, text=True).stdout.strip())
Path(d, 'newstruct_condition.json').write_text(json.dumps({
    'condition': f'ywang newstruct {var.upper()}' + ('' if sim == 'full' else f' sim={sim}') + (f' extra={extra}' if extra else '')
                 + (' retry=physical-phase-v1' if retry else '') + (' retry_guidance=' + os.environ['NEWSTRUCT_RETRY_GUIDANCE'] if os.environ.get('NEWSTRUCT_RETRY_GUIDANCE') else '') + (f' experience={experience}' if experience else ''), 'task': task,
    'variant': var, 'sim': sim, 'skill': skill, 'skill_extra': extra,
    'observer': os.environ.get('NEWSTRUCT_OBSERVER') == '1',
    'retry_guidance': os.environ.get('NEWSTRUCT_RETRY_GUIDANCE', ''),
    **({'retry': 'physical-phase-v1'} if retry else {}),
    **({'experience_seed': experience} if experience else {}),
    'agent_cli': json.loads(Path(d, 'operator-input.json').read_text())['agent_cli'],
    'imprint_commit': commit, 'imprint_dirty': dirty, 'skill_sha256': files,
    'effort': Path(d, 'codex_effort.txt').read_text().strip(), 'private_tmp': Path(d, 'imprint_private_tmp').exists() or Path(d, 'imprint_private_tmp_codex').exists(),
    'hidden': Path(d, 'imprint_hidden.txt').read_text().split(), 'written_at': time.time()}, indent=1) + '\n')
PY
if [ "${NEWSTRUCT_DRY_RUN:-0}" = 1 ]; then
  # Dry run: the workspace and the agent's settings exactly as the start script's deploy step writes them, but no
  # login check, no frontend, no simulator episode, no agent (dry_prepare.py); everything below runs as for real.
  PYTHONPATH=$CHECKOUT runtime/envs/host/bin/python "$HERE/dry_prepare.py" "$CFG" > "$D/dry_prepare.json" 2>&1 \
    || { echo "DRY PREPARE FAILED"; cat "$D/dry_prepare.json"; exit 1; }
  echo "DRY RUN: workspace prepared without the agent ($D/dry_prepare.json)"
else
if [ "$AGENT" = codex ]; then
  COMMAND=(runtime/envs/host/bin/python "$HERE/${NEWSTRUCT_CODEX_COMPAT:-codex_compat.py}")
elif [ "${NEWSTRUCT_PROTOCOL_FIRST:-0}" = 1 ]; then
  # Claude with the protocol-first banner and start prompt (claude_protocol.py; the module name stays in the command line so
  # that RAX's scripts/stop_auto_research_agent.sh recognises the launcher)
  COMMAND=(runtime/envs/host/bin/python "$HERE/claude_protocol.py" harness.codex_cli.auto_research)
else
  COMMAND=(bash scripts/start_auto_research_agent.sh)
fi
PYTHONPATH="$CHECKOUT" setsid nohup "${COMMAND[@]}" --config "$CFG" --non-interactive "${EXTRA[@]}" > "$D/launcher.log" 2>&1 < /dev/null 9>&- &
fi
echo "$D" > "$MARKER"
for i in $(seq 1 60); do [ -f "$D/agent-workspace/.agents/skills/$SKILL/SKILL.md" ] && break; sleep 5; done
if [ -f "$D/agent-workspace/.agents/skills/$SKILL/SKILL.md" ]; then echo "SKILL OK in workspace"; else
  echo "SKILL MISSING in workspace after 300 s"; tail -5 "$D/launcher.log"; exit 1; fi
WS=$D/agent-workspace
ls "$WS/.agents/skills/" | grep -v "^$SKILL$" | grep -c "learn-with-demo-structure\|learn-from-experts\|parameter-sheet\|budget-the-steps\|explore-then-fit\|demo-sketches\|demo-success\|self-success\|replay-first\|segment-replay" | sed 's/^/other demo or imprint skills (expect 0): /'
[ -e "$WS/runtime/experts" ] && echo "WARNING: RAX expert episodes mounted" || echo "no expert mount (good)"
if [ $REAL = 1 ]; then
  if [ $DEMOS = 1 ]; then
    # the three demonstrations of this task (real-robot information only), the brief tool, and the real-mode client only
    if [ ! -f "$WS/.agents/skills/$SKILL/demos/MANIFEST.json" ] || [ ! -f "$WS/.agents/skills/$SKILL/tools/brief.py" ] || [ ! -f "$WS/.agents/skills/$SKILL/tools/rm.py" ] \
       || [ -e "$WS/.agents/skills/$SKILL/tools/ns.py" ] || [ -e "$WS/.agents/skills/$SKILL/tools/drill.py" ] \
       || [ "$(ls -d "$WS/.agents/skills/$SKILL/demos/"demo_* 2>/dev/null | wc -l)" != 3 ]; then
      echo "REAL SKILL WRONG ($VAR): demos / MANIFEST.json / tools/brief.py / tools/rm.py missing, or a v1 client (ns.py, drill.py) shipped"; exit 1; fi
    python3 -c "import json,sys;m=json.load(open(sys.argv[1]));sys.exit(0 if m['task']==sys.argv[2] and len(m['demos'])==3 else 1)" \
      "$WS/.agents/skills/$SKILL/demos/MANIFEST.json" "$TASK" || { echo "REAL SKILL WRONG ($VAR): the demos are not $TASK's or not three"; exit 1; }
    if [ "$VAR" = d3 ]; then  # the d3 client has practice and digest and no tune; the other real-mode variants' clients have no practice
      grep -q '"practice"' "$WS/.agents/skills/$SKILL/tools/rm.py" && grep -q '"digest"' "$WS/.agents/skills/$SKILL/tools/rm.py" \
        && ! grep -q '"tune"' "$WS/.agents/skills/$SKILL/tools/rm.py" || { echo "REAL SKILL WRONG (d3): tools/rm.py is not the d3 client"; exit 1; }
    elif grep -q '"practice"' "$WS/.agents/skills/$SKILL/tools/rm.py"; then
      echo "REAL SKILL WRONG ($VAR): tools/rm.py is the d3 client"; exit 1
    fi
    echo "$VAR skill: 3 demos (real-robot information only), tools/brief.py, tools/rm.py only"
  elif [ -e "$WS/.agents/skills/$SKILL/demos" ] || [ ! -f "$WS/.agents/skills/$SKILL/tools/rm.py" ] || [ -e "$WS/.agents/skills/$SKILL/tools/ns.py" ] || [ -e "$WS/.agents/skills/$SKILL/tools/drill.py" ]; then
    echo "REAL SKILL WRONG ($VAR): demos present, tools/rm.py missing, or a v1 client (ns.py, drill.py) shipped"; exit 1
  else
    echo "$VAR skill: no demos, tools/rm.py only"
  fi
elif [ $DRILL = 1 ]; then
  # no demonstrations, and both clients (whole episodes: ns.py; segment practice: drill.py)
  if [ -e "$WS/.agents/skills/$SKILL/demos" ] || [ ! -f "$WS/.agents/skills/$SKILL/tools/ns.py" ] || [ ! -f "$WS/.agents/skills/$SKILL/tools/drill.py" ]; then
    echo "DRILL SKILL WRONG ($VAR): demos present, or tools/ns.py / tools/drill.py missing"; exit 1; fi
  # d1's client has the tune request, d0's does not
  HAS_TUNE=0; grep -q '"tune"' "$WS/.agents/skills/$SKILL/tools/drill.py" && HAS_TUNE=1
  if { [ "$VAR" = d1 ] && [ $HAS_TUNE = 0 ]; } || { [ "$VAR" = d0 ] && [ $HAS_TUNE = 1 ]; }; then
    echo "DRILL SKILL WRONG ($VAR): tools/drill.py is the other variant's client"; exit 1; fi
  echo "$VAR skill: no demos, tools/ns.py and tools/drill.py present"
elif [ "$VAR" != n0 ]; then
  python3 -c "import json,sys;m=json.load(open(sys.argv[1]));sys.exit(0 if m['task']==sys.argv[2] else 1)" \
    "$WS/.agents/skills/$SKILL/demos/MANIFEST.json" "$TASK" && echo "demos are $TASK's" || echo "WARNING: demos are not $TASK's"
fi
if [ "$AGENT" = claude ]; then
for i in $(seq 1 30); do [ -f "$D/claude-home/settings.json" ] && break; sleep 2; done
python3 - "$D" <<'PY' || echo "WARNING: sandbox settings not as expected"
import json, sys
from pathlib import Path
d = Path(sys.argv[1])
fs = json.loads((d / 'claude-home/settings.json').read_text())['sandbox']['filesystem']
hidden = (d / 'imprint_hidden.txt').read_text().split()
ws = str((d / 'agent-workspace').resolve())
deny = [Path(q) for q in fs['denyRead']]  # a path under a denied directory is denied (RAX merges them)
missing = [p for p in hidden if Path(p).exists()
           and not any(Path(p).resolve() == q or q in Path(p).resolve().parents for q in deny)]
ok = not missing and ws in fs['allowRead'] and ws in fs['allowWrite']
print(('SANDBOX OK' if ok else 'SANDBOX WRONG') + f": denyRead {fs['denyRead']}; allowRead {fs['allowRead']}")
sys.exit(0 if ok else 1)
PY
else
  # the launcher writes codex-home/config.toml after the workspace (as Claude's settings.json): wait for it, or the check
  # below reads a file that does not exist yet (the race of the first main2b launches)
  for i in $(seq 1 60); do [ -s "$D/codex-home/config.toml" ] && break; sleep 2; done
  [ -s "$D/codex-home/config.toml" ] || { echo "SANDBOX WRONG: no $D/codex-home/config.toml after 120 s"; exit 1; }
  PYTHONPATH="$CHECKOUT" runtime/envs/host/bin/python "$HERE/check_codex_sandbox.py" "$D" || exit 1
fi
if [ "$SIM" = none ]; then
  # no simulator: no service, no watcher, no socket, no client in the skill
  if [ -e "$WS/.agents/skills/$SKILL/tools/ns.py" ] || [ -e "$WS/.ns" ]; then echo "SIM NONE WRONG: ns.py or .ns in the workspace"; exit 1; fi
  echo "NO SERVICE (sim none): no tools/ns.py in the skill, no .ns in the workspace"
else
bash "$HERE/start_service.sh" "$CHECKOUT" "$IMPRINT" "$D" "${NEWSTRUCT_SERVICE_WORKERS:-8}" 9>&- || { echo "SERVICE FAILED"; exit 1; }
fi
if [ "$AGENT" = codex ] && [ "${NEWSTRUCT_DRY_RUN:-0}" = 1 ] && [ "$SIM" != none ]; then
  PYTHONPATH="$CHECKOUT" runtime/envs/host/bin/python "$HERE/probe_codex.py" "$D" || exit 1
fi
# Stop the service when the exploring agent has ended (watch_service.sh).
if [ "${NEWSTRUCT_DRY_RUN:-0}" != 1 ] && [ "$SIM" != none ]; then
  setsid nohup bash "$HERE/watch_service.sh" "$D" 60 >> "$D/newstruct_service.log" 2>&1 < /dev/null 9>&- &
fi
flock -u 9
python3 -c "import json;print('lifecycle', json.load(open('$D/agent-lifecycle.json')).get('status'))" 2>/dev/null
echo "LAUNCHED $CFG"
