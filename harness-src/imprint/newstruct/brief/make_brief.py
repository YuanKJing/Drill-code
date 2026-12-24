"""Write the demo brief from 1..N demo directories (allowed inputs only: state[0:46], actions, timestamps, the robot
model).

    PYTHONPATH=. <python> -m newstruct.brief.make_brief <demo dir> [<demo dir> ...] --out brief.json \
        [--hand-object right=<name>] [--hand-object left=<name>] [--symmetry <name>=<deg>] \
        [--yaw-offset <name>=<deg>] [--target <name>=release|none|<other object>] [--task <label>]

The tool knows no task. What you know from the task text and images goes on the command line:

- ``--hand-object right=<name>``: the object that hand moves (default ``right_object`` / ``left_object``);
- ``--symmetry <name>=<deg>``: the object's yaw repeats every <deg> (e.g. 90 for a square, 180 for a rod; default 360);
- ``--yaw-offset <name>=<deg>``: the object's x axis relative to the hand's squeeze direction (thumb -> fingers) at
  the grasp (default 0);
- ``--target <name>=...``: where the object goes: ``release`` (default; the place is described relative to where the
  object was let go), another object's name (relative to that object's frame at each step, e.g. an object held by the
  other hand), or ``none``.

``--task`` only labels the brief. The JSON holds the structure, per-demo events, key moments, object estimates,
object-relative trajectories and the priors table; the summary is printed (``--quiet`` to skip).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import priors, relative


def _pairs(items, what: str, value=str) -> dict:
    out = {}
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"{what}: expected name=value, got {item!r}")
        k, v = item.split("=", 1)
        out[k.strip()] = value(v.strip())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="demo brief: structure + key moments + priors from a few demos")
    ap.add_argument("demos", nargs="+", help="demo directories (each with trajectory.npz)")
    ap.add_argument("--out", required=True, help="output JSON")
    ap.add_argument("--hand-object", action="append", metavar="SIDE=NAME", help="right=<name> / left=<name>")
    ap.add_argument("--symmetry", action="append", metavar="NAME=DEG")
    ap.add_argument("--yaw-offset", action="append", metavar="NAME=DEG")
    ap.add_argument("--target", action="append", metavar="NAME=release|none|OBJECT")
    ap.add_argument("--task", default="task", help="a label for the brief (no effect on the analysis)")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    paths = [Path(p) for p in a.demos]
    for p in paths:
        if not (p / "trajectory.npz").exists():
            ap.error(f"{p}: no trajectory.npz")
    hands = _pairs(a.hand_object, "--hand-object")
    if set(hands) - {"right", "left"}:
        ap.error("--hand-object takes right=<name> or left=<name>")
    try:
        specs = relative.object_specs(hands, _pairs(a.symmetry, "--symmetry", float),
                                      _pairs(a.yaw_offset, "--yaw-offset", float), _pairs(a.target, "--target"))
    except ValueError as e:
        ap.error(str(e))
    brief = priors.build(paths, specs, label=a.task)
    Path(a.out).write_text(json.dumps(brief, indent=1))
    if not a.quiet:
        print(priors.summary(brief))
    print(f"\nwrote {a.out}")


if __name__ == "__main__":
    main()
