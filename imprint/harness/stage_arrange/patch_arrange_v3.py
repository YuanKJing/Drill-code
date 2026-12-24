#!/usr/bin/env python3
"""Third version of the arranged-scene texts, applied on top of patch_arrange_v2.py (private harness copies only).

No change of the service or the client: only two texts and their selection.

What the three xhigh sessions with the v2 texts showed (imprint/analysis/efficiency_2026-12-13/README.md, sections 8
and 9; blind_codes/):
- in all three, pieces that had passed 6 of 6 from arranged scenes failed behind the program's own earlier pieces
  (the hand left above the next object, a door not as closed as the arranged one, a press that no longer counted
  after the merge); the v2 sentence "then run the piece together with the one after it" stood in the text and the
  workers, each with its own piece, did not do it;
- the check of the press phase measured nothing in all three programs (always true, or "the hand has moved away");
  in one session the press did not count in 40 of 60 formal episodes and the program went on in every one of them.

Changes (skill variants sweep-v3 / sweep-par3-v3: FAST_SWEEP_V3.md, FAST_WORKERS_V3.md):
- a piece counts as repaired only when it has passed behind the piece before it on two new layouts; every pair of
  neighbouring pieces is run once after the merge and before the whole runs; what to look for when a piece passes
  alone and fails behind its predecessor;
- a section "A check must be able to fail": compare `checks` with the operator's `progress`; what to measure when
  the robot cannot see the result; more judged runs for such a piece;
- a worker reports what each of its checks measures and where its last phase leaves the hands.

Usage: patch_arrange_v3.py --dest <root>/retargeted/imprint      (after patch_arrange.py and patch_arrange_v2.py)"""
import argparse
import hashlib
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = [
    ('        workers = {"sweep-v1": 0, "sweep-par3-v1": 3, "sweep-v2": 0, "sweep-par3-v2": 3}.get(fast)\n'
     '        v2 = "_V2" if fast.endswith("-v2") else ""\n',
     '        workers = {"sweep-v1": 0, "sweep-par3-v1": 3, "sweep-v2": 0, "sweep-par3-v2": 3,\n'
     '                   "sweep-v3": 0, "sweep-par3-v3": 3}.get(fast)\n'
     '        v2 = "_V2" if fast.endswith("-v2") else "_V3" if fast.endswith("-v3") else ""\n', 1),
]
FILES = {'harness/newstruct/build_skill.py': BUILD}
DOCS = ('FAST_SWEEP_V3.md', 'FAST_WORKERS_V3.md')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dest', type=Path, required=True, help='<root>/retargeted/imprint, already patched by v1 and v2')
    dest = p.parse_args().dest.resolve()
    assert (dest / 'ARRANGE_V2_PATCHED.txt').exists(), 'apply patch_arrange.py and patch_arrange_v2.py first'
    marker = dest / 'ARRANGE_V3_PATCHED.txt'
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
    print('patched v3', dest, digest)


if __name__ == '__main__':
    main()
