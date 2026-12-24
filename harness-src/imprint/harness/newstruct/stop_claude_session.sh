#!/usr/bin/env bash
# Stop ONE Claude session of ours by its own session directory (the Claude counterpart of stop_codex_session.sh): RAX's
# scripts/stop_auto_research_agent.sh --config <session>/operator-input.json (it signals only the launcher whose command line
# names harness.codex_cli.auto_research and this session's operator-input.json, through a pidfd), waits for the launcher's
# cleanup (lifecycle status stopped / exited / failed), then stops our simulator service (stop_service.sh, its own process
# group) and removes the service's private temp directory. Never signals any other process; no process search.
#   stop_claude_session.sh <session dir> <RAX checkout>
set -u
D=$(realpath "${1:?session dir}"); CK=$(realpath "${2:?RAX checkout}"); HERE=$(cd "$(dirname "$0")" && pwd)
status() { python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('status'))" "$D/agent-lifecycle.json" 2>/dev/null; }
echo "lifecycle status before: $(status)"
OUT=$(bash "$CK/scripts/stop_auto_research_agent.sh" --config "$D/operator-input.json" 2>&1); echo "RAX stop: $(echo "$OUT" | tail -1 | cut -c1-200)"
case "$OUT" in *"stop requested"*)
  for i in $(seq 1 60); do case "$(status)" in preparing|running|usage_wait) sleep 5;; *) break;; esac; done ;;
esac
echo "lifecycle status after: $(status)"
bash "$HERE/stop_service.sh" "$D" 2>&1 | tail -2
if [ -s "$D/service_tmp.txt" ]; then s=$(basename "$(cat "$D/service_tmp.txt")"); case "$s" in svc-*) rm -rf "/tmp/rax-$(id -u)/${s:?}";; esac; fi
echo "next: remove_marker.sh <runtime> <task> once no session of the task is live"
