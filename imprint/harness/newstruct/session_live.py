#!/usr/bin/env python3
"""Is a session of a task live on this host? (apply_newstruct.sh, remove_marker.sh; no process search)

    session_live.py <session dir> <task>        exit 0: live, 1: not live (one line says why)

Live = ``agent-lifecycle.json`` of the session says preparing / running / usage_wait / formal, its
``operator-input.json`` names ``<task>``, and either the process the lifecycle file records (``pid``) still exists,
or something directly in the session folder was written in the last 10 minutes (a phase run by another process, such
as the formal evaluation, keeps writing there). A status left at running or formal by a crashed session is stale:
its process is gone and the folder is quiet. A process with that pid that started more than a minute after the
lifecycle's ``started_at`` is another process (the pid was reused). A lifecycle file without a pid counts as live:
refuse rather than disturb.
"""
import json
import os
import sys
import time
from pathlib import Path

LIVE = ("preparing", "running", "usage_wait", "formal")
QUIET = 600  # seconds without a write directly in the session folder after which a dead pid means a dead session


def recent(session: Path) -> bool:
    try:
        newest = max((p.stat().st_mtime for p in session.iterdir()), default=0.0)
    except OSError:
        return False
    return time.time() - newest < QUIET


def process_start(pid: int):
    """Epoch seconds at which process ``pid`` started, or None when that cannot be read."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        ticks = int(stat.rsplit(")", 1)[1].split()[19])  # field 22: start time in clock ticks since boot
        boot = next(int(line.split()[1]) for line in Path("/proc/stat").read_text().splitlines() if line.startswith("btime"))
        return boot + ticks / os.sysconf("SC_CLK_TCK")
    except Exception:
        return None


def live(session: Path, task: str) -> tuple:
    try:
        life = json.loads((session / "agent-lifecycle.json").read_text())
        operator = json.loads((session / "operator-input.json").read_text())
    except (OSError, ValueError) as e:
        return False, f"no readable lifecycle / operator input ({type(e).__name__})"
    if operator.get("task") != task:
        return False, f"task {operator.get('task')}"
    if life.get("status") not in LIVE:
        return False, f"status {life.get('status')}"
    pid = life.get("pid")
    if not isinstance(pid, int):
        return True, f"status {life.get('status')}, no pid in the lifecycle file"
    gone = None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        gone = f"process {pid} is gone"
    except PermissionError:
        pass  # it exists, under another user
    started, since = process_start(pid), life.get("started_at")
    if gone is None and started is not None and isinstance(since, (int, float)) and started > since + 60:
        gone = f"pid {pid} belongs to a later process"
    if gone is None:
        return True, f"status {life.get('status')}, process {pid} alive"
    if recent(session):
        return True, f"status {life.get('status')}, {gone}, but the session folder was written in the last {QUIET} s"
    return False, f"status {life.get('status')} but {gone} and the session folder is quiet (stale)"


if __name__ == "__main__":
    ok, why = live(Path(sys.argv[1]), sys.argv[2])
    print(("live: " if ok else "not live: ") + why)
    sys.exit(0 if ok else 1)
