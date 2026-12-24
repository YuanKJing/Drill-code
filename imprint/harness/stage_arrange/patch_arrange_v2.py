#!/usr/bin/env python3
"""Second version of the arranged-scene harness, applied on top of patch_arrange.py (private harness copies only).

What the two pilot sessions of 2026-12-13 showed (imprint/analysis/efficiency_2026-12-13/README.md, section 4):
- the single-agent learner repaired a piece on ONE layout (26 of its 28 trials on L23-0) and then spent seven whole
  runs (7 units) on new layouts finding that the same piece failed there;
- the learner that was allowed three subagents never started one, having read "may" in three places.

Changes:
- ``sweep --pieces k [k ...]``: only the pieces that start after these numbers of sub-goals (0: from the reset);
  ``sweep --variations j [j ...]``: each arranged piece once per arrangement. One command then gives one piece on up to
  8 layouts x 4 arrangements, each rollout at its own share of a unit.
- skill variants sweep-v2 / sweep-par3-v2: FAST_SWEEP_V2.md, FAST_WORKERS_V2.md (delegation is a step of the order of
  work, with what a worker is told and when it returns).

Usage: patch_arrange_v2.py --dest <root>/retargeted/imprint      (after patch_arrange.py)"""
import argparse
import hashlib
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

D3 = [
    ('            pieces, _ = self.sweep_plan(view, table)\n'
     '            return len(ids) * len(pieces) * real.bound_episode(0, True)\n',
     '            pieces = self.sweep_pick(self.sweep_plan(view, table)[0], req)\n'
     '            return len(ids) * len(pieces) * len(self.sweep_variations(req)) * real.bound_episode(0, True)\n', 1),
    ('    def arranged_state(self, lid, k, variation, index) -> str:\n',
     '    @staticmethod\n'
     '    def sweep_pick(pieces, req):\n'
     '        """The pieces of a sweep request: all, or those named by ``pieces`` (their numbers of sub-goals done)."""\n'
     '        want = req.get("pieces")\n'
     '        if not want:\n'
     '            return pieces\n'
     '        have = [p[0] for p in pieces]\n'
     '        if any(type(k) is not int or k not in have for k in want):\n'
     '            raise ValueError(f"sweep --pieces: numbers of sub-goals done at which a piece of this program starts: {have}")\n'
     '        return [p for p in pieces if p[0] in set(want)]\n\n'
     '    @staticmethod\n'
     '    def sweep_variations(req):\n'
     '        out = req.get("variations") or [int(req.get("variation") or 0)]\n'
     '        if any(type(j) is not int or not 0 <= j < 16 for j in out) or len(set(out)) != len(out) or len(out) > 4:\n'
     '            raise ValueError("sweep --variations: at most 4 different numbers 0..15")\n'
     '        return out\n\n'
     '    def arranged_state(self, lid, k, variation, index) -> str:\n', 1),
    ('        pieces, skipped = self.sweep_plan(view, table)\n'
     '        variation = int(req.get("variation") or 0)\n'
     '        layouts, total = [], 0\n'
     '        for lid in real.layout_ids(req):\n'
     '            rows = []\n'
     '            for k, a, stop, target in pieces:\n'
     '                sid = real.initial(lid) if k == 0 else self.arranged_state(lid, k, variation, a)\n',
     '        pieces, skipped = self.sweep_plan(view, table)\n'
     '        pieces = self.sweep_pick(pieces, req)\n'
     '        variations = self.sweep_variations(req)\n'
     '        variation = variations[0]\n'
     '        layouts, total = [], 0\n'
     '        for lid in real.layout_ids(req):\n'
     '            rows = []\n'
     '            for variation, (k, a, stop, target) in [(j, p) for j in variations for p in pieces]:\n'
     '                if k == 0 and variation != variations[0]:\n'
     '                    continue  # the reset of a layout has no arrangements\n'
     '                sid = real.initial(lid) if k == 0 else self.arranged_state(lid, k, variation, a)\n', 1),
    ('                rows.append({"after": k, "from_phase": view.phases[a]["name"],\n',
     '                rows.append({"after": k, **({"variation": variation} if len(variations) > 1 and k else {}),\n'
     '                             "from_phase": view.phases[a]["name"],\n', 1),
    ('        return {"program": rel, "variation": variation, "layouts": layouts, "rollouts": total,\n',
     '        return {"program": rel, "variations": variations, "layouts": layouts, "rollouts": total,\n'
     '                "passed": sum(x["passed"] for x in layouts),\n', 1),
]
REALMODE = [
    ('        if cmd == "sweep":  # every piece of the program once per layout: at most one whole episode each\n'
     '            return Fraction(len(self.layout_ids(req)))\n',
     '        if cmd == "sweep":  # every piece once per layout and arrangement: at most one whole episode each\n'
     '            return Fraction(len(self.layout_ids(req)) * len(self.d3.sweep_variations(req)))\n', 1),
]
CLIENT = [
    ('    ap.add_argument("--variation", type=int, default=0, help="stage --after: another arrangement of the same layout (0, 1, 2, ...)")\n',
     '    ap.add_argument("--variation", type=int, default=0, help="stage --after: another arrangement of the same layout (0, 1, 2, ...)")\n'
     '    ap.add_argument("--pieces", type=int, nargs="+", help="sweep: only the pieces that start after these numbers of sub-goals (0: from the reset)")\n'
     '    ap.add_argument("--variations", type=int, nargs="+", help="sweep: each arranged piece once per arrangement (at most 4), e.g. 0 1")\n', 1),
    ('    if a.cmd == "sweep":\n        req["variation"] = a.variation\n',
     '    if a.cmd == "sweep":\n        req["variation"] = a.variation\n'
     '        if a.pieces:\n            req["pieces"] = a.pieces\n'
     '        if a.variations:\n            req["variations"] = a.variations\n', 1),
    ('    python3 rm.py sweep  --program code/ns [--layout L3-0 | --layouts L3-0 L4-0 | --seed 3 --draw 2] [--variation 0]\n',
     '    python3 rm.py sweep  --program code/ns [--layout L3-0 | --layouts L3-0 L4-0 | --seed 3 --draw 2] [--pieces 2 5] [--variations 0 1]\n', 1),
]
BUILD = [
    ('        workers = {"sweep-v1": 0, "sweep-par3-v1": 3}.get(fast)\n',
     '        workers = {"sweep-v1": 0, "sweep-par3-v1": 3, "sweep-v2": 0, "sweep-par3-v2": 3}.get(fast)\n'
     '        v2 = "_V2" if fast.endswith("-v2") else ""\n', 1),
    ('(HERE / "skill" / "FAST_SWEEP.md").read_text()', '(HERE / "skill" / f"FAST_SWEEP{v2}.md").read_text()', 1),
    ('(HERE / "skill" / "FAST_WORKERS.md").read_text()', '(HERE / "skill" / f"FAST_WORKERS{v2}.md").read_text()', 1),
    ('                + (f", and up to {workers} subagents can work on the pieces at the same time" if workers else "") + ".\\n\\n") + text\n',
     '                + ((f". After the first sweep you start up to {workers} workers (subagents), one per group of failed pieces, in one "\n'
     '                    "message: FAST.md, order of work, step 3" if v2 else\n'
     '                    f", and up to {workers} subagents can work on the pieces at the same time") if workers else "") + ".\\n\\n") + text\n', 1),
]
FILES = {'newstruct/d3.py': D3, 'newstruct/realmode.py': REALMODE, 'harness/newstruct/tools/rm_d3.py': CLIENT,
         'harness/newstruct/build_skill.py': BUILD}
DOCS = ('FAST_SWEEP_V2.md', 'FAST_WORKERS_V2.md')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dest', type=Path, required=True, help='<root>/retargeted/imprint, already patched by patch_arrange.py')
    dest = p.parse_args().dest.resolve()
    assert (dest / 'ARRANGE_PATCHED.txt').exists(), 'apply patch_arrange.py first'
    marker = dest / 'ARRANGE_V2_PATCHED.txt'
    assert not marker.exists(), 'already patched'
    new = {}
    for rel, edits in FILES.items():
        text = (dest / rel).read_text()
        for old, repl, count in edits:
            found = text.count(old)
            assert found == count, f'{rel}: expected {count} of {old[:70]!r}, found {found}'
            text = text.replace(old, repl)
        new[rel] = text
    for rel, text in new.items():
        (dest / rel).write_text(text)
    for name in DOCS:
        shutil.copy(HERE / name, dest / 'harness/newstruct/skill' / name)
    digest = {rel: hashlib.sha256((dest / rel).read_bytes()).hexdigest()[:16]
              for rel in (*FILES, *('harness/newstruct/skill/' + n for n in DOCS))}
    marker.write_text(''.join(f'{k} {v}\n' for k, v in digest.items()))
    print('patched v2', dest, digest)


if __name__ == '__main__':
    main()
