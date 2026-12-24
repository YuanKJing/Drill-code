#!/usr/bin/env python3
"""Client of the simulator service in real mode (stdlib only; runs inside the agent sandbox).

    python3 rm.py ping
    python3 rm.py info
    python3 rm.py run    --program code/ns [--layout L5-0 | --seed 5] [--label] [--images] [--params '{"name": 0.3}']
    python3 rm.py batch  --programs code/ns [exp/v2 ...] [--variants '[{}, {"name": 0.3}]'] --draw 8 --seed 5
                         [--layouts L5-0 L7-2 ...] [--label] [--images] [--log] --out output/b.json
    python3 rm.py deploy --program code/ns --draws 2 [--seed 0]          # whole episodes with the camera images saved
    python3 rm.py stage  --program code/ns --upto <phase> [--layout L3-0 | --seed 3]
    python3 rm.py trial  --program code/ns --state <id> [--through segment|end|<phase>] [--params '{...}']
                         [--variants '[{}, {"name": 0.3}]'] [--repeat 1] [--no-store] [--log]
    python3 rm.py ledger --program code/ns
    python3 rm.py tune   --program code/ns --steps 30000 [--segments <phase> ...] [--only <param> ...] [--seed 0]
                         [--draw 16] [--unit segment|phase] [--no-labels] [--label-runs 3] [--no-advisory]
                         [--allocation thompson|uniform] [--no-search] [--no-apply] [--out output/tune.json]

Prints the service's JSON reply. Which commands a session has is fixed when it starts (``ping`` lists them); the
others are refused. Paths are relative to the workspace root (the directory holding .ns/service.sock, found from the
current directory upwards, or from this file's location; NS_SOCKET overrides). A layout is named by its id
(L<seed>-<k>: the k-th layout of seed <seed>), never by poses.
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


def obj(text):
    """A JSON value given inline, or the workspace path of a file holding one."""
    text = text.strip()
    return json.loads(text if text[:1] in "[{" else Path(text).read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["ping", "info", "run", "batch", "deploy", "stage", "trial", "ledger", "tune"])
    ap.add_argument("--program")
    ap.add_argument("--programs", nargs="+")
    ap.add_argument("--layout", help="a layout id (L<seed>-<k>)")
    ap.add_argument("--layouts", nargs="+", help="batch, tune: layout ids")
    ap.add_argument("--seed", type=int, default=0, help="seed of drawn layouts (L<seed>-0, L<seed>-1, ...); tune: also of the search")
    ap.add_argument("--draw", type=int, help="batch: number of layouts of --seed (default 1); tune: size of the pool (16)")
    ap.add_argument("--draws", type=int, help="deploy: number of layouts of --seed")
    ap.add_argument("--label", action="store_true", help="run, batch: ask the operator whether each run did the task (charged)")
    ap.add_argument("--images", action="store_true", help="run, batch: save the first camera images of each episode under output/obs/")
    ap.add_argument("--params", help="run, trial: JSON parameter override")
    ap.add_argument("--variants", help="batch, trial: JSON list of parameter overrides (or a path), one run each")
    ap.add_argument("--log", action="store_true", help="batch, stage, trial: also return the NSLOG events")
    ap.add_argument("--out", help="batch, tune: workspace path of the result file")
    ap.add_argument("--upto", help="stage: the rest boundary (a phase name) to store a state at")
    ap.add_argument("--state", help="trial: id of a stored state")
    ap.add_argument("--through", default="segment", help="trial: segment (default) | end | a later phase's name")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--no-store", action="store_true", help="trial: do not store the end state")
    ap.add_argument("--steps", type=int, help="tune: the allowance of this call in control steps")
    ap.add_argument("--segments", nargs="+", help="tune: only these segments (named by their first phase)")
    ap.add_argument("--only", nargs="+", help="tune: search only these parameters")
    ap.add_argument("--allocation", choices=["thompson", "uniform"])
    ap.add_argument("--no-search", action="store_true", help="tune: trials of the current values only")
    ap.add_argument("--threshold", type=float)
    ap.add_argument("--pop", type=int)
    ap.add_argument("--per-gen", type=int)
    ap.add_argument("--elite", type=int)
    ap.add_argument("--no-apply", action="store_true", help="tune: leave params.json as it is")
    ap.add_argument("--unit", choices=["segment", "phase"])
    ap.add_argument("--no-labels", action="store_true", help="tune: no labelled whole run-throughs (checks only)")
    ap.add_argument("--label-runs", type=int)
    ap.add_argument("--no-advisory", action="store_true")
    ap.add_argument("--advisory-rate", type=float)
    ap.add_argument("--advisory-n", type=int)
    a = ap.parse_args()
    req = {"cmd": a.cmd}
    if a.cmd in ("run", "deploy", "stage", "trial", "ledger", "tune"):
        if not a.program:
            ap.error(f"{a.cmd} needs --program")
        req["program"] = a.program
    if a.cmd in ("run", "batch", "deploy", "stage"):
        if a.layout:
            req["layout"] = a.layout
        elif a.layouts:
            req["layouts"] = a.layouts
        else:
            req.update(seed=a.seed, draw=a.draws if a.cmd == "deploy" else a.draw)
    if a.cmd in ("run", "batch"):
        req.update(label=a.label or None, images=a.images or None)
    if a.cmd == "run" and a.params:
        req["params"] = obj(a.params)
    if a.cmd == "batch":
        if not (a.programs or a.program):
            ap.error("batch needs --programs")
        req.update(programs=a.programs or [a.program], out=a.out, log=a.log or None)
        if a.variants:
            req["variants"] = obj(a.variants)
    if a.cmd == "stage":
        if not a.upto:
            ap.error("stage needs --upto <phase>")
        req.update(upto=a.upto, log=a.log or None)
    if a.cmd == "trial":
        if not a.state:
            ap.error("trial needs --state <id>")
        req.update(state=a.state, through=a.through, repeat=a.repeat, store=not a.no_store, log=a.log or None)
        if a.params:
            req["params"] = obj(a.params)
        if a.variants:
            req["variants"] = obj(a.variants)
    if a.cmd == "tune":
        if not a.steps:
            ap.error("tune needs --steps <control steps>")
        req.update(steps=a.steps, segments=a.segments, only=a.only, seed=a.seed, draw=a.draw, layouts=a.layouts,
                   allocation=a.allocation, search=False if a.no_search else None, threshold=a.threshold, pop=a.pop,
                   per_gen=a.per_gen, elite=a.elite, apply=False if a.no_apply else None, out=a.out, unit=a.unit,
                   labels=False if a.no_labels else None, label_runs=a.label_runs,
                   advisory=False if a.no_advisory else None, advisory_rate=a.advisory_rate, advisory_n=a.advisory_n)
    reply = call({k: v for k, v in req.items() if v is not None})
    print(json.dumps(reply, indent=1))
    return 1 if "error" in reply else 0


if __name__ == "__main__":
    sys.exit(main())
