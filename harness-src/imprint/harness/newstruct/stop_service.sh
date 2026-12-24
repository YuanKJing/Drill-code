#!/usr/bin/env bash
# Stop the inner-loop simulator service of one new-structure session: its own process group only (PGID recorded by
# start_service.sh and checked against the live process's command line; never pkill).
#   stop_service.sh <session dir> [--check]      (--check: exit 0 if it is running, 1 if not; stops nothing)
set -uo pipefail
D=$(realpath "${1:?session dir}"); MODE=${2:-stop}
F=$D/newstruct_service.pid
[ -f "$F" ] || { echo "no $F"; exit 1; }
read -r PID PGID START < "$F"
alive() {  # the recorded process is still the service of this session (same start time, same command line)
  [ -r "/proc/$PID/stat" ] && [ "$(awk '{print $22}' "/proc/$PID/stat")" = "$START" ] \
    && tr '\0' ' ' < "/proc/$PID/cmdline" | grep -q -- "newstruct.service --workspace $D/agent-workspace "
}
if [ "$MODE" = --check ]; then alive && { echo "running pid $PID pgid $PGID"; exit 0; } || { echo "not running"; exit 1; }; fi
if ! alive; then echo "service of $D not running"; rm -f "$D/agent-workspace/.ns/service.sock"; exit 0; fi
[ "$(ps -o pgid= -p "$PID" | tr -d ' ')" = "$PGID" ] || { echo "pgid of $PID changed; not killing"; exit 1; }
echo "members of process group $PGID:"; ps -o pid=,args= -g "$PGID" | cut -c1-160
kill -TERM -- "-$PGID"
for i in $(seq 1 20); do ps -g "$PGID" > /dev/null 2>&1 || break; sleep 0.5; done
if ps -g "$PGID" > /dev/null 2>&1; then kill -KILL -- "-$PGID"; sleep 0.5; fi
ps -g "$PGID" > /dev/null 2>&1 && { echo "process group $PGID still alive"; exit 1; }
rm -f "$D/agent-workspace/.ns/service.sock"
echo "stopped service of $D (pgid $PGID)"
