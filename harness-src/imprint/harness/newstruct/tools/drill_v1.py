#!/usr/bin/env python3
"""Segment practice with the simulator service (stdlib only; runs inside the agent sandbox, next to ns.py).

    python3 drill.py stage  --program code/ns --upto <phase> [--layout '{...}' | --seed 3 [--narrow]]
    python3 drill.py trial  --program code/ns --state <id> [--through segment|end|<phase>] [--params '{"name": 0.3}']
                            [--variants '[{}, {"name": 0.3}]'] [--repeat 1] [--no-store] [--log]
    python3 drill.py ledger --program code/ns

stage:  one episode from the start of a layout up to the rest boundary <phase> (a phase with "rest": true in
        spec.json, or the first phase); when every check passed and the scene is at rest, the state is stored and its
        id returned. --upto <first phase> stores the initial state (0 steps).
trial:  from a stored state, the phases of its segment (default), up to a named later phase, or to the end of the
        program; stops at the first failed check. --variants: one run per parameter override from the same state.
        After a passed run that ends at a rest boundary, the end state is stored (the next segment's start).
ledger: per phase trials / ok / fail / steps, per segment the cost of one trial, the stored states, the budget, and
        the segment where practice pays most.

Prints the service's JSON reply. Whole episodes (run, batch, deploy) stay in ns.py.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ns import call  # noqa: E402  (the service connection of ns.py)


def obj(text):
    """A JSON value given inline, or the workspace path of a file holding one."""
    text = text.strip()
    return json.loads(text if text[:1] in "[{" else Path(text).read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stage", "trial", "ledger"])
    ap.add_argument("--program", required=True)
    ap.add_argument("--upto", help="stage: the rest boundary (a phase name) to store a state at")
    ap.add_argument("--layout", help="stage: a layout as JSON (keys from ns.py info); default: drawn from --seed")
    ap.add_argument("--seed", type=int, default=0, help="stage: seed of the drawn layout (the first of batch --seed)")
    ap.add_argument("--narrow", action="store_true", help="stage: draw from the narrow range")
    ap.add_argument("--state", help="trial: id of a stored state")
    ap.add_argument("--through", default="segment", help="trial: segment (default) | end | a later phase's name")
    ap.add_argument("--params", help="trial: JSON parameter override for every run")
    ap.add_argument("--variants", help="trial: JSON list of parameter overrides (or a path), one run each")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--no-store", action="store_true", help="trial: do not store the end state")
    ap.add_argument("--log", action="store_true", help="also return the NSLOG events")
    a = ap.parse_args()
    req = {"cmd": a.cmd, "program": a.program}
    if a.cmd == "stage":
        if not a.upto:
            ap.error("stage needs --upto <phase>")
        req.update(upto=a.upto, seed=a.seed, narrow=a.narrow or None, log=a.log or None)
        if a.layout:
            req["layout"] = obj(a.layout)
    elif a.cmd == "trial":
        if not a.state:
            ap.error("trial needs --state <id>")
        req.update(state=a.state, through=a.through, repeat=a.repeat, store=not a.no_store, log=a.log or None)
        if a.params:
            req["params"] = obj(a.params)
        if a.variants:
            req["variants"] = obj(a.variants)
    reply = call({k: v for k, v in req.items() if v is not None})
    print(json.dumps(reply, indent=1))
    return 1 if "error" in reply else 0


if __name__ == "__main__":
    sys.exit(main())
