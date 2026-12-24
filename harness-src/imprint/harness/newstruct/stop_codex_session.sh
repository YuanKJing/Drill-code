#!/usr/bin/env bash
# Stop a session that was started through codex_official.py / codex_compat.py (RAX's scripts/stop_auto_research_agent.sh
# does not recognise those launchers: "No matching live launcher"). Verifies that the pid in agent-lifecycle.json is the
# launcher of THIS session (its command line names codex_official.py or codex_compat.py and this session's
# operator-input.json, and it started within 60 s of the lifecycle's started_at), sends it SIGTERM (RAX's launcher then stops
# the agent and the frontend and records status stopped), waits, then stops our simulator service (stop_service.sh) and
# removes the service's private temp directory. Never signals any other process; no process search.
#   stop_codex_session.sh <session dir>
set -u
D=$(realpath "${1:?session dir}"); HERE=$(cd "$(dirname "$0")" && pwd)
PID=""; STARTED=""
[ -f "$D/agent-lifecycle.json" ] && read -r PID STARTED < <(python3 -c "import json,sys;l=json.load(open(sys.argv[1]));print(l.get('pid',''),l.get('started_at',''))" "$D/agent-lifecycle.json")
if [ -n "$PID" ] && [ -r "/proc/$PID/cmdline" ]; then
  CMD=$(tr '\0' ' ' < "/proc/$PID/cmdline")
  OK=$(python3 - "$PID" "$STARTED" "$D" "$CMD" <<'PY'
import os, sys, time
pid, started, d, cmd = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3], sys.argv[4]
try:
    stat = open(f'/proc/{pid}/stat').read()
    ticks = int(stat.rsplit(')', 1)[1].split()[19])
    boot = next(int(l.split()[1]) for l in open('/proc/stat') if l.startswith('btime'))
    began = boot + ticks / os.sysconf('SC_CLK_TCK')
except Exception:
    print('no'); sys.exit()
named = ('codex_official.py' in cmd or 'codex_compat.py' in cmd) and f'{d}/operator-input.json' in cmd
print('yes' if named and abs(began - started) < 60 and os.stat(f'/proc/{pid}').st_uid == os.getuid() else 'no')
PY
)
  if [ "$OK" = yes ]; then
    echo "SIGTERM to launcher $PID of $D"; kill -TERM "$PID"
    for i in $(seq 1 60); do kill -0 "$PID" 2>/dev/null || break; sleep 5; done
    kill -0 "$PID" 2>/dev/null && echo "WARNING: launcher $PID still alive after 300 s (not signalled again)"
  else
    echo "REFUSED: pid $PID is not this session's Codex launcher (command line / start time do not match); nothing signalled"
  fi
else
  echo "no live launcher process for $D (lifecycle pid '${PID}')"
fi
[ -f "$D/agent-lifecycle.json" ] && python3 -c "import json;print('lifecycle status', json.load(open('$D/agent-lifecycle.json')).get('status'))"
bash "$HERE/stop_service.sh" "$D" | tail -2
if [ -s "$D/service_tmp.txt" ]; then s=$(basename "$(cat "$D/service_tmp.txt")"); case "$s" in svc-*) rm -rf "/tmp/rax-$(id -u)/${s:?}";; esac; fi
echo "next: remove_marker.sh <runtime> <task> once no session of the task is live"
