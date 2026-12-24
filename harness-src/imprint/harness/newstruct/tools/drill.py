#!/usr/bin/env python3
"""Segment practice with the simulator service (stdlib only; runs inside the agent sandbox, next to ns.py).

    python3 drill.py stage  --program code/ns --upto <phase> [--layout '{...}' | --seed 3 [--narrow]]
    python3 drill.py trial  --program code/ns --state <id> [--through segment|end|<phase>] [--params '{"name": 0.3}']
                            [--variants '[{}, {"name": 0.3}]'] [--repeat 1] [--no-store] [--log]
    python3 drill.py ledger --program code/ns
    python3 drill.py tune   --program code/ns --steps 30000 [--segments <phase> ...] [--only <param> ...] [--seed 0]
                            [--draw 16 [--narrow] |
                            --layouts-file output/lays.json] [--allocation thompson|uniform] [--no-search] [--whole]
                            [--threshold 0.9] [--pop 6] [--per-gen 3] [--elite 2] [--no-apply] [--out output/tune.json]
                            [--unit segment|phase] [--no-labels] [--label-cost 150] [--label-runs 3]
                            [--no-advisory] [--advisory-rate 0.25] [--advisory-n 6]

stage:  one episode from the start of a layout up to the rest boundary <phase> (a phase with "rest": true in
        spec.json, or the first phase); when every check passed and the scene is at rest, the state is stored and its
        id returned. --upto <first phase> stores the initial state (0 steps).
trial:  from a stored state, the phases of its segment (default), up to a named later phase, or to the end of the
        program; stops at the first failed check. --variants: one run per parameter override from the same state.
        After a passed run that ends at a rest boundary, the end state is stored (the next segment's start).
ledger: per phase trials / ok / fail / steps, per segment the cost of one trial, the stored states, the budget, and
        the segment where practice pays most.
tune:   the automatic inner loop, no decisions from you: within --steps control steps it searches each segment's
        parameters (those with "std" and "range" in params.json) from stored start states on --draw layouts, stops
        every trial at the first failed check, and sends the next trials to the segment that limits the program.
        Writes the best values to params.json (--no-apply: only to --out) and returns per segment the best values,
        the pass rate and the steps spent. --no-search: trials only; --whole: whole episodes instead of segments.
        Labels (default on): before new values are kept, they must do at least as well as the current ones on
        --label-runs whole run-throughs judged by the task itself (each charged its steps + --label-cost); the reply's
        "checks" table says how often each of your checks agreed with those judgements, and a check that fails on
        successful run-throughs too often is no longer used by tune ("advisory"). --unit phase (the default for a
        program without a rest boundary): the search goes phase by phase inside the segment.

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
    ap.add_argument("cmd", choices=["stage", "trial", "ledger", "tune"])
    ap.add_argument("--program", required=True)
    ap.add_argument("--upto", help="stage: the rest boundary (a phase name) to store a state at")
    ap.add_argument("--layout", help="stage: a layout as JSON (keys from ns.py info); default: drawn from --seed")
    ap.add_argument("--seed", type=int, default=0, help="stage: seed of the drawn layout (the first of batch --seed); "
                                                        "tune: seed of the search and of its drawn layouts")
    ap.add_argument("--narrow", action="store_true", help="stage, tune: draw from the narrow range")
    ap.add_argument("--state", help="trial: id of a stored state")
    ap.add_argument("--through", default="segment", help="trial: segment (default) | end | a later phase's name")
    ap.add_argument("--params", help="trial: JSON parameter override for every run")
    ap.add_argument("--variants", help="trial: JSON list of parameter overrides (or a path), one run each")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--no-store", action="store_true", help="trial: do not store the end state")
    ap.add_argument("--log", action="store_true", help="also return the NSLOG events")
    ap.add_argument("--steps", type=int, help="tune: the allowance of this call in control steps")
    ap.add_argument("--segments", nargs="+", help="tune: only these segments (named by their first phase)")
    ap.add_argument("--only", nargs="+", help="tune: search only these parameters")
    ap.add_argument("--draw", type=int, help="tune: number of drawn layouts (default 16; those of batch --seed)")
    ap.add_argument("--layouts-file", help="tune: workspace path of a JSON list of layouts instead of drawing")
    ap.add_argument("--allocation", choices=["thompson", "uniform"], help="tune: which segment is next (default thompson)")
    ap.add_argument("--no-search", action="store_true", help="tune: trials of the current values only")
    ap.add_argument("--whole", action="store_true", help="tune: search with whole episodes instead of segment trials")
    ap.add_argument("--threshold", type=float, help="tune: stop when every segment's pass rate is above this (0.9)")
    ap.add_argument("--pop", type=int, help="tune: parameter samples per generation, the current values included (6)")
    ap.add_argument("--per-gen", type=int, help="tune: layouts per generation (3)")
    ap.add_argument("--elite", type=int, help="tune: samples that refit the search distribution (2)")
    ap.add_argument("--no-apply", action="store_true", help="tune: leave params.json as it is")
    ap.add_argument("--out", help="tune: workspace path of the result file (default output/tune.json)")
    ap.add_argument("--unit", choices=["segment", "phase"], help="tune: what is searched and scheduled: segments, or "
                    "the phases inside them (default: phases when the program has no rest boundary)")
    ap.add_argument("--no-labels", action="store_true", help="tune: no labelled whole run-throughs (checks only)")
    ap.add_argument("--label-cost", type=int, help="tune: steps charged per label on top of its run (150)")
    ap.add_argument("--label-runs", type=int, help="tune: labelled run-throughs per confirmation (3)")
    ap.add_argument("--no-advisory", action="store_true", help="tune: keep using a check that disagrees with labels")
    ap.add_argument("--advisory-rate", type=float, help="tune: false-alarm rate above which a check is set aside (0.25)")
    ap.add_argument("--advisory-n", type=int, help="tune: labelled runs a check needs before that (6)")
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
    elif a.cmd == "tune":
        if not a.steps:
            ap.error("tune needs --steps <control steps>")
        req.update(steps=a.steps, segments=a.segments, only=a.only, seed=a.seed, draw=a.draw, narrow=a.narrow or None,
                   layouts_file=a.layouts_file, allocation=a.allocation, search=False if a.no_search else None,
                   mode="whole" if a.whole else None, threshold=a.threshold, pop=a.pop, per_gen=a.per_gen,
                   elite=a.elite, apply=False if a.no_apply else None, out=a.out, unit=a.unit,
                   labels=False if a.no_labels else None, label_cost=a.label_cost, label_runs=a.label_runs,
                   advisory=False if a.no_advisory else None, advisory_rate=a.advisory_rate,
                   advisory_n=a.advisory_n)
    reply = call({k: v for k, v in req.items() if v is not None})
    print(json.dumps(reply, indent=1))
    return 1 if "error" in reply else 0


if __name__ == "__main__":
    sys.exit(main())
