#!/usr/bin/env python3
"""Client of the inner-loop simulator service (stdlib only; runs inside the agent sandbox).

    python3 ns.py ping
    python3 ns.py info
    python3 ns.py run     --program code/ns [--layout '{"x": -0.25, "y": 0.0, "yaw_deg": 30}'] [--library code/ns/library.json]
    python3 ns.py solve   --program code/ns --draw 32 [--narrow] [--seed 1] [--no-search] --out output/solve.json
    python3 ns.py sens    --program code/ns --draw 8
    python3 ns.py library --results output/solve.json --out code/ns/library.json
    python3 ns.py deploy  --program code/ns [--library code/ns/library.json] --draws 4 [--layout '{...}']
    python3 ns.py batch   --programs code/ns exp/v2 [--variants '[{}, {"name": 0.3}]'] --draw 40 --seed 5 --out output/b.json
    python3 ns.py batch   --programs code/ns --layouts-file output/lays.json [--log] --out output/b.json
    python3 ns.py batch   --jobs output/jobs.json --out output/b.json   # [{program, layout, params, library}, ...]

Prints the service's JSON reply. Paths are relative to the workspace root (the directory holding .ns/service.sock,
found from the current directory upwards, or from this file's location; NS_SOCKET overrides).
"""
import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path

SOCK = Path(".ns") / "service.sock"


def find_socket(wait=120):
    """The service's socket; the service starts right after the workspace exists, so wait a little."""
    if os.environ.get("NS_SOCKET"):
        return Path(os.environ["NS_SOCKET"])
    for _ in range(int(wait) + 1):
        for start in (Path.cwd(), Path(__file__).resolve().parent):
            for d in (start, *start.parents):
                if (d / SOCK).exists():
                    return d / SOCK
        time.sleep(1)
    raise SystemExit("no simulator service socket (.ns/service.sock) in the workspace after 2 minutes; it "
                     "should start with the session: note this in memory/PROGRESS.md and continue without it")


def connect(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    if len(str(path)) <= 100:
        s.connect(str(path))
        return s
    cwd = os.getcwd()  # unix socket paths are limited to 107 bytes: connect relative to the socket's directory
    os.chdir(Path(path).parent)
    try:
        s.connect(Path(path).name)
    finally:
        os.chdir(cwd)
    return s


def call(req, sock=None):
    try:
        s = connect(sock or find_socket())
    except (ConnectionRefusedError, FileNotFoundError):
        raise SystemExit("the simulator service is not running (socket present, no listener)")
    with s, s.makefile("rw") as f:
        f.write(json.dumps(req) + "\n")
        f.flush()
        line = f.readline()
    if not line:
        raise SystemExit("the service closed the connection without a reply")
    return json.loads(line)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["ping", "info", "run", "solve", "sens", "library", "deploy", "batch"])
    ap.add_argument("--program")
    ap.add_argument("--programs", nargs="+")
    ap.add_argument("--variants", help="JSON list of parameter overrides, or a workspace path to one")
    ap.add_argument("--layouts-file")
    ap.add_argument("--jobs", help="workspace path of a JSON list of jobs")
    ap.add_argument("--log", action="store_true", help="batch: keep each episode's NSLOG lines in --out")
    ap.add_argument("--layout")
    ap.add_argument("--library")
    ap.add_argument("--draw", type=int, default=8)
    ap.add_argument("--draws", type=int, default=4)
    ap.add_argument("--narrow", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-search", action="store_true")
    ap.add_argument("--results")
    ap.add_argument("--out")
    a = ap.parse_args()
    req = {"cmd": a.cmd, "program": a.program, "library": a.library, "draw": a.draw, "draws": a.draws,
           "narrow": a.narrow, "seed": a.seed, "search": not a.no_search, "results": a.results, "out": a.out}
    if a.layout:
        req["layout"] = json.loads(a.layout)
    if a.cmd == "batch":
        req.update({"programs": a.programs, "layouts_file": a.layouts_file, "jobs": a.jobs, "log": a.log or None})
        if a.variants:
            v = a.variants.strip()
            req["variants"] = json.loads(v if v.startswith("[") else Path(v).read_text())
        if a.programs or a.jobs:
            req.pop("program", None)
        if not a.layouts_file and not a.jobs:
            req["draw"] = a.draw
    reply = call({k: v for k, v in req.items() if v is not None})
    print(json.dumps(reply, indent=1))
    return 1 if "error" in reply else 0


if __name__ == "__main__":
    sys.exit(main())
