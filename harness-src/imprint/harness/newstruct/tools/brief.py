#!/usr/bin/env python3
"""Run the brief tool (newstruct.brief.make_brief) with the Python that has MuJoCo, as ONE plain command (no
PYTHONPATH prefix, no compound command), from the workspace root:

    python3 <skill dir>/tools/brief.py <demo dirs ...> --out memory/brief.json [make_brief options]

Every argument goes to make_brief unchanged (``--help`` lists the options). The brief tool is imported from this
skill's ``template/newstruct`` (the same files you copy to ``newstruct/``).
"""
import os
import sys
from pathlib import Path

PY = "<<PY>>"  # filled in by build_skill.py
TEMPLATE = Path(__file__).resolve().parent.parent / "template"
BOOT = ("import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); sys.argv[0] = 'make_brief'; "
        "runpy.run_module('newstruct.brief.make_brief', run_name='__main__', alter_sys=True)")

if __name__ == "__main__":
    os.execv(PY, [PY, "-c", BOOT, str(TEMPLATE), *sys.argv[1:]])
