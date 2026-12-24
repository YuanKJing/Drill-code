"""Command line of the inner loop, as the learning agent calls it (and as the operator does in tests).

    python -m newstruct.cli run     PROGRAM --task T --layout '{"x":..}' [--library LIB.json] [--noise 0.005,0.05]
    python -m newstruct.cli solve   PROGRAM --task T --layouts L.json|--draw N [--narrow] [--no-search] --out R.json
    python -m newstruct.cli sens    PROGRAM --task T --draw N
    python -m newstruct.cli library R.json --out LIB.json [--objects a,b]

``run`` executes the program once (NSLOG per phase, final official outcome). ``solve`` runs it on many layouts with
hard-phase search (parallel workers) and writes per-layout results; ``library`` distils the found offsets of the
solved layouts. Layouts the learner draws itself (``--draw``, own seed) are never the formal ones.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np


def _layouts(args, sim):
    if getattr(args, "layouts", None):
        return json.load(open(args.layouts))
    rng = np.random.default_rng(args.seed)
    return [sim.draw_layout(rng, wide_range=not args.narrow) for _ in range(args.draw)]


def cmd_run(args):
    from .library import Library
    from .robot import SimRobot
    from .runtime import Program, run
    from .sim import Sim
    sim = Sim(args.task)
    sim.reset(json.loads(args.layout) if args.layout else None)
    noise = None
    if args.noise:
        p, y = (float(v) for v in args.noise.split(","))
        noise = {"pos": p, "yaw": y}
    robot = SimRobot(sim, noise=noise)
    lib = Library.load(args.library) if args.library else None
    out = run(Program(args.program), robot, library=lib, lookup=args.lookup)
    print(json.dumps({"layout": sim.layout, **out}, default=str))


def cmd_solve(args):
    from .search import solve_many
    from .sim import Sim
    lays = _layouts(args, Sim(args.task))
    t0 = time.time()
    res = solve_many(args.task, args.program, lays, search=not args.no_search,
                     cem_kw=dict(pop=args.pop, elite=args.elite, iters=args.iters), workers=args.workers, seed=args.seed)
    json.dump(res, open(args.out, "w"), default=str)
    n = len(res)
    first = {}
    for r in res:
        if r["first_failure"]:
            first[r["first_failure"]] = first.get(r["first_failure"], 0) + 1
    print(json.dumps({"layouts": n, "official_success": sum(r["official_success"] for r in res),
                      "first_failure": first, "rollouts": sum(r["rollouts"] for r in res),
                      "seconds": round(time.time() - t0)}))


def cmd_sens(args):
    from .runtime import Program
    from .search import sensitivity
    from .sim import Sim
    sim = Sim(args.task)
    print(json.dumps(sensitivity(Program(args.program), sim, _layouts(args, sim), samples=args.samples)))


def cmd_library(args):
    from .library import Library
    res = json.load(open(args.results))
    lib = Library.build(res, args.objects.split(",") if args.objects else None)
    lib.save(args.out)
    print(json.dumps({"entries": len(lib.entries), "from": len(res)}))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="newstruct")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "solve", "sens"):
        p = sub.add_parser(name)
        p.add_argument("program")
        p.add_argument("--task", required=True)
        p.add_argument("--seed", type=int, default=0)
        if name == "run":
            p.add_argument("--layout")
            p.add_argument("--library")
            p.add_argument("--lookup", default="nn")
            p.add_argument("--noise")
        else:
            p.add_argument("--layouts")
            p.add_argument("--draw", type=int, default=16)
            p.add_argument("--narrow", action="store_true")
        if name == "solve":
            p.add_argument("--no-search", action="store_true")
            p.add_argument("--out", required=True)
            p.add_argument("--workers", type=int, default=min(16, os.cpu_count() or 4))
            p.add_argument("--pop", type=int, default=24)
            p.add_argument("--elite", type=int, default=6)
            p.add_argument("--iters", type=int, default=8)
        if name == "sens":
            p.add_argument("--samples", type=int, default=8)
    p = sub.add_parser("library")
    p.add_argument("results")
    p.add_argument("--out", required=True)
    p.add_argument("--objects")
    args = ap.parse_args(argv)
    {"run": cmd_run, "solve": cmd_solve, "sens": cmd_sens, "library": cmd_library}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
