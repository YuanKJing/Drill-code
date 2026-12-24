#!/usr/bin/env python3
"""Every path the long suite takes from the host, in one place: an environment variable, else the path on the host
the suite was built on. Plain Python (no numpy); used by prepare_root.py, the launchers, check_host.sh and the tests.

    python3 -B host_paths.py show              # the inputs as they resolve here
    python3 -B host_paths.py hide <root>       # paths in use here that the launchers' fixed deny list does not cover

Inputs of a launch (``INPUTS``):
- ``LONG_SOURCE_CHECKOUT``   the pinned RAX checkout that every root copies (../dexjoco11/dist/rax_checkout_pinned.tar.gz)
- ``LONG_ENVS``              the folder with the two Python environments ``host`` and ``dexjoco``
- ``LONG_HARNESS_SRC``       the practice-harness source tree: ``imprint/`` of commit 0851104 (newstruct, harness, experience)
- ``LONG_DEXJOCO_SRC``       the official DexJoCo source tree (its ``dexjoco/dexjoco/sim/envs/xmls`` is the scene folder)
- ``LONG_MICROWAVE_DEMOS``   the three official bimanual_microwave_cook experts in the public form (manifest.json, experts/)
- ``LONG_HANOI_DEMOS``       the three official bimanual_hanoi_random experts (manifest.json, experts/)
- ``LONG_COOK_PACK_GOAL``    the rendered goal image of bimanual_cook_pack (goals/cook_pack_goal.jpg)
- ``LONG_STACK6_GOAL``       the approved rendered goal image of bimanual_block_stack6 (goals/stack6_goal.jpg)
Reference data of the operator tests only (``REFERENCE``): ``LONG_REF_COOK_PACK_RUNS``, ``LONG_REF_SERVE_RUNS``,
``LONG_REF_MICROWAVE_CANDIDATES``, ``LONG_REF_HANOI_DATA``, ``LONG_REF_PACK_DEMO``.
``LONG_HIDE_EXTRA``: further paths (space separated) the learner's sandbox must not read on this host.

prepare_root.py exports the resolved values to the per-task scripts it calls (their own defaults read the same
variables), so one setting reaches all of them.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
_HOME_RAX = Path.home() / 'rax'


def _default_checkout():
    return os.environ.get('DRILL_RAX_DEXJOCO') or str(_HOME_RAX / 'rax-dexjoco')


def _default_demos_root():
    return Path(os.environ.get('DRILL_DEXJOCO_DEMOS') or (_HOME_RAX / 'runtime-dexjoco/reference-demos/dexjoco'))


DEFAULTS = {
    'LONG_SOURCE_CHECKOUT': _default_checkout(),
    'LONG_ENVS': os.environ.get('DRILL_DEXJOCO_ENVS') or str(Path(_default_checkout()) / 'runtime/envs'),
    'LONG_HARNESS_SRC': str(REPO_ROOT / 'harness-src/imprint'),
    'LONG_DEXJOCO_SRC': os.environ.get('DRILL_DEXJOCO_SRC') or str(Path(_default_checkout()) / 'DexJoCo'),
    'LONG_MICROWAVE_DEMOS': str(_default_demos_root() / 'bimanual_microwave_cook'),
    'LONG_HANOI_DEMOS': str(_default_demos_root() / 'bimanual_hanoi_random'),
    'LONG_COOK_PACK_GOAL': str(HERE / 'goals/cook_pack_goal.jpg'),
    'LONG_STACK6_GOAL': str(HERE / 'goals/stack6_goal.jpg'),
    # operator tests only (optional; set via environment when running operator reference checks)
    'LONG_REF_COOK_PACK_RUNS': '',
    'LONG_REF_SERVE_RUNS': '',
    'LONG_REF_MICROWAVE_CANDIDATES': '',
    'LONG_REF_HANOI_DATA': '',
    'LONG_REF_PACK_DEMO': '',
}
INPUTS = tuple(k for k in DEFAULTS if not k.startswith('LONG_REF_'))
REFERENCE = tuple(k for k in DEFAULTS if k.startswith('LONG_REF_'))
STACK6_GOAL_SHA = '9a9e996429581cd0ddc4fda36bb6a2795742c9ca1ce53dc3b2b38328da480ecf'
COOK_PACK_GOAL_SHA = 'abaf921825edaa95a6c15c56b9ee09ec2e5d2bf00aaf12ee4f57c8b951a84167'


def get(name):
    val = os.environ.get(name) or DEFAULTS[name]
    return Path(val) if val else Path()


def export():
    """Put every resolved input into this process's environment (the per-task scripts called from here read them)."""
    for name in DEFAULTS:
        val = os.environ.get(name) or DEFAULTS[name]
        if val:
            os.environ[name] = str(Path(val))


def code_top():
    """The folder that holds ``imprint/`` with this directory in it (the repository, or the copy on another host)."""
    return HERE.parents[2]


def fixed_hide(root=None):
    """The launchers' fixed deny list (launch_drill.sh; paths that exist)."""
    home = Path.home()
    out = [home / 'rax', home / '.config/rax', home / '.config/rax-newstruct', home / '.config/rax-newstruct-official',
           home / 'rapid_port']
    for pattern in ('microwave-pilot-*', 'assembly-manual-*', 'assembly-original-*', 'assembly-guidance-*', 'block-stack-*', 'cook-pack-*',
                    'dexjoco11-*', 'dexjoco-long-*', 'hanoi7-*'):
        out += sorted(home.glob(pattern))
    if root:
        out.append(Path(root))
    return [p for p in out if p.exists()]


def in_use():
    """Operator paths in use on this host that a learner must not read: the code, every input of a launch, the test
    reference data (the environments are not in it: RAX lets the learner's processes use the interpreters)."""
    paths = [Path(p) for p in (os.environ.get('LONG_HIDE_EXTRA') or '').split()]
    paths.append(code_top())
    for k in DEFAULTS:
        if k in ('LONG_ENVS', 'LONG_DEXJOCO_SRC'):
            continue
        val = os.environ.get(k) or DEFAULTS[k]
        if val:
            paths.append(Path(val))
    return [p for p in paths if p.exists()]


def hide_extra(root=None):
    """``in_use`` minus what the fixed list already covers (a path is covered by itself or by an ancestor). On the
    host the suite was built on this is empty: every input lies under a path of the fixed list."""
    fixed = [p.resolve() for p in fixed_hide(root)]
    out = []
    for p in in_use():
        r = p.resolve()
        if not any(r == f or f in r.parents for f in fixed + out):
            out.append(r)
    return out


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'show'
    if cmd == 'show':
        for name in DEFAULTS:
            p = get(name)
            print(f'{name}={p}' + ('' if p.exists() else '   (MISSING)') + ('   [environment]' if os.environ.get(name) else ''))
        print('code top:', code_top())
    elif cmd == 'hide':
        print(' '.join(str(p) for p in hide_extra(sys.argv[2] if len(sys.argv) > 2 else None)))
    else:
        raise SystemExit('usage: host_paths.py show | hide [<root>]')
