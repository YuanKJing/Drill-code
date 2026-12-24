#!/usr/bin/env bash
# Stop a new-structure session's simulator service once its exploring agent has ended: polls the session's
# agent-lifecycle.json and calls stop_service.sh when the status leaves preparing/running/usage_wait (formal, exited,
# failed, stopped). Started detached by launch_newstruct.sh; a resumed session needs start_service.sh again.
#   watch_service.sh <session dir> [poll seconds=60]
D=$(realpath "${1:?session dir}"); POLL=${2:-60}
HERE=$(cd "$(dirname "$0")" && pwd)
while sleep "$POLL"; do
  s=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('status'))" "$D/agent-lifecycle.json" 2>/dev/null)
  case "$s" in
    preparing|running|usage_wait|"") ;;
    *) echo "$(date -u) lifecycle status $s: stopping the service"; bash "$HERE/stop_service.sh" "$D"; exit 0;;
  esac
done
