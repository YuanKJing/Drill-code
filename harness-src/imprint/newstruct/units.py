"""Rollout units: the budget of real mode counted in whole-episode rollouts (``--unit-budget``; PRACTICE.md "Unit budget",
analysis/ideas4/IMPL_units.md).

The unit of the budget is the rollout. A rollout that runs the whole program from a scene reset (``run``, an episode of a
``batch`` or ``deploy``, a labelled run-through of ``tune``) counts 1. A rollout of a part of the program (a ``stage``, a
``trial``, a ``tune`` sample) counts its share of the phases:

    units = (stop - start) / N

where ``start`` and ``stop`` are the indices of the first phase it runs and of the phase it stops before, and ``N`` is
the number of phases of the program that is run (its ``spec.json``). Resets, operator time, observations and label
charges are not part of the budget (they are still recorded, in control steps, as a secondary measure of time). A
rollout counts what it was asked to run: a trial that stops early at a failed check counts its whole range.

A rollout from a state in the middle of the program to the end of the program (``trial --through end``, ``stop`` None
with ``start`` > 0) counts its share, (N - start) / N (``open_end="share"``, the default). ``open_end="whole"`` counts it 1,
as the script that recounted the finished Drill sessions did (89.5 / 113.0 / 84.6 units); the two differ only on such
rollouts (see ``recount``).

Arithmetic is exact (``fractions.Fraction``): a budget of 24 units is exhausted by exactly 24 whole runs or 168
seven-phase segment rollouts of one phase, whatever the order.

    python -m newstruct.units recount <session dir | truth ledger> [--n spec|max-stop] [--open-end share|whole]
"""
from __future__ import annotations

import argparse
import json
from fractions import Fraction
from pathlib import Path

OPEN_ENDS = ("share", "whole")


def n_phases(root) -> int:
    """The number of phases of the program in ``root`` (its spec.json)."""
    n = len(json.loads((Path(root) / "spec.json").read_text()).get("phases", []))
    if n < 1:
        raise ValueError(f"{root}/spec.json has no phases")
    return n


def rollout_units(start, stop, n: int, open_end: str = "share") -> Fraction:
    """Units of a rollout of phases [start, stop) of a program of ``n`` phases (module docstring). ``stop`` None: to the
    end of the program (with its end rule): from the start (start 0) a whole run, 1 unit."""
    if open_end not in OPEN_ENDS:
        raise ValueError(f"open_end is one of {OPEN_ENDS}")
    start = int(start or 0)
    if not 0 <= start < n:
        raise ValueError(f"a rollout starts at a phase index in [0, {n}); got {start}")
    if stop is None:
        return Fraction(1) if start == 0 or open_end == "whole" else Fraction(n - start, n)
    stop = int(stop)
    if not start <= stop <= n:
        raise ValueError(f"a rollout stops at a phase index in [{start}, {n}]; got {stop}")
    return Fraction(stop - start, n)


def num(x):
    """A budget number for a JSON reply: an int when whole, else a float rounded to 6 places."""
    x = Fraction(x)
    return int(x) if x.denominator == 1 else round(float(x), 6)


def from_ledger(x) -> Fraction:
    """The exact value of a number a ledger holds (a program has at most a few hundred phases)."""
    if isinstance(x, str):
        return Fraction(x)
    return Fraction(x).limit_denominator(100000) if isinstance(x, (int, float)) and x > 0 else Fraction(0)


def parse_units(text) -> Fraction:
    """``--unit-budget`` and ``allowance_units``: a positive number, exactly as written ("24", "2.5", "7/3")."""
    if isinstance(text, bool) or not isinstance(text, (int, float, str)):
        raise ValueError("units: a positive number")
    try:
        x = Fraction(str(text)) if not isinstance(text, float) else Fraction(text).limit_denominator(100000)
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"units: a positive number (got {text!r})") from None
    if x <= 0:
        raise ValueError(f"units: a positive number (got {text!r})")
    return x


# ---------------------------------------------------------------------------- offline recount of a finished session
def recount(rows, n_of=None, open_end: str = "share") -> dict:
    """Units of the rollouts of a truth ledger (``<ledger>.truth.jsonl``: one row per rollout with ``start``, ``stop``,
    ``why``, ``program``). ``n_of(row)`` gives the number of phases N of the row's program: by default the largest
    ``stop`` seen in the ledger ("max-stop"); a row that has ``n_phases`` (written since the unit budget) uses it."""
    rows = list(rows)
    default = max([int(r["stop"]) for r in rows if r.get("stop") is not None] or [1])
    total, by_why, per_n = Fraction(0), {}, {}
    for r in rows:
        n = int(r["n_phases"]) if r.get("n_phases") else ((n_of(r) if n_of else None) or default)
        n = max(n, int(r["stop"]) if r.get("stop") is not None else 1, int(r.get("start") or 0) + 1)  # an edited program
        u = rollout_units(r.get("start"), r.get("stop"), n, open_end)
        total += u
        by_why[r.get("why")] = by_why.get(r.get("why"), Fraction(0)) + u
        per_n[n] = per_n.get(n, 0) + 1
    return {"rollouts": len(rows), "units": total, "by_why": by_why, "n_phases": per_n, "max_stop": default}


def spec_n_of(session: Path):
    """``n_of`` that reads the spec.json of each row's program (the finished session's workspace as it ended; a
    program that was edited in place has the phases it ended with). A program directory that is gone: the maximum stop."""
    cache = {}

    def n_of(row):
        p = row.get("program")
        if p not in cache:
            try:
                cache[p] = n_phases(p)
            except Exception:
                cache[p] = None
        return cache[p]
    return n_of


def _load(path: Path) -> list:
    if path.is_dir():
        path = path / "newstruct_ledger.jsonl.truth.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser(description="recount the rollout units of a finished session's truth ledger")
    ap.add_argument("cmd", choices=["recount"])
    ap.add_argument("path", type=Path, help="a session directory or a truth ledger")
    ap.add_argument("--n", choices=["max-stop", "spec"], default="max-stop",
                    help="N per row: the largest stop in the ledger, or the spec.json of the row's program")
    ap.add_argument("--open-end", choices=OPEN_ENDS, default="share")
    a = ap.parse_args(argv)
    rows = _load(a.path)
    n_of = spec_n_of(a.path) if a.n == "spec" else None
    out = recount(rows, n_of, a.open_end)
    print(json.dumps({"path": str(a.path), "n": a.n, "open_end": a.open_end, "rollouts": out["rollouts"],
                      "units": num(out["units"]), "units_1dp": round(float(out["units"]), 1),
                      "by_why": {str(k): num(v) for k, v in sorted(out["by_why"].items(), key=str)},
                      "n_phases": out["n_phases"]}, indent=1))


if __name__ == "__main__":
    main()
