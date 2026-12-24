#!/usr/bin/env python3
"""The gated patches of a RAX checkout for the new-structure conditions (apply_newstruct.sh steps 2 and 3; idempotent).

    <checkout host python> patch_checkout.py <rax-dexjoco checkout> <n0|n1|n3|d0|d1|w0|d0r|d1r|w3|d1r3|d3|rax>

``services/workspace/recipes.py``: one SkillRule per variant. n0 / n1 / n3: all three at once, gated on no expert
episodes and the marker NEWSTRUCT_<V> in the task's experts dir. A drill variant (d0: Drill v1; d1: Drill v1b/v1c,
d0 plus ``tune``) and a real-mode variant (w0, d0r, d1r: Drill v2): its own rule, patched in only by a launch of that variant, gated on no expert episodes and the
marker NEWSTRUCT_<V> in the task's demo folder (the parent of the experts dir).
``services/controller/config.py``: ``AGENT_EFFORTS = ('xhigh', 'max')`` becomes ``('medium', 'xhigh', 'max')``. That tuple is
the only list of accepted efforts: ``scripts/configure_auto_research.py`` (argparse choices), ``Configuration.__post_init__``
and the dashboard's ``Sessions`` check import it, and ``harness/claude_cli/auto_research.py`` ``agent_command`` passes the
session's value on as ``claude --effort <value>`` (Codex: ``model_reasoning_effort``). The default stays xhigh. Applied by
every launch.
``harness/agent_host.py`` ``hidden_paths(root)``: adds the paths in ``<session root>/imprint_hidden.txt`` when that file
exists. ``environment(...)``: when ``<session root>/imprint_private_tmp`` exists (written by the launchers when
NEWSTRUCT_PRIVATE_TMP=1), sets ``CLAUDE_CODE_TMPDIR`` to the session's own robot-socket directory (``/tmp/rax-<uid>/<hash>``,
the one directory the sandbox re-allows inside the denied ``/tmp/rax-<uid>``), so Claude Code's temp root becomes
``<that directory>/claude-<uid>`` instead of the shared ``/tmp/claude-<uid>``. ``check_gating.py`` strips exactly these
insertions to compare with the checkout before.
Variant ``rax``: the config.py and agent_host.py patches only (no SkillRule): for the RAX-style (b) launch.
"""
import sys
from pathlib import Path

N3_RULE = ("    SkillRule('learn-with-demo-structure-n3', lambda s: not (not s.expert_demonstrations\n"
           "                                                            and _imprint_marker(s, 'NEWSTRUCT_N3'))),\n")
# variant -> the comment line that starts its rule (check_gating.py finds the rule by it)
DRILL = {"d0": "    # IMPRINT Drill v1 (D0, segment practice): only without RAX's expert episodes, and only while the task's\n",
         "d1": "    # IMPRINT Drill v1b (D1, segment practice with tune): only without RAX's expert episodes, while the task's\n",
         "w0": "    # IMPRINT Drill v2 (W0, real mode, whole episodes): only without RAX's expert episodes, while the task's\n",
         "d0r": "    # IMPRINT Drill v2 (D0R, real mode, segment practice): only without RAX's expert episodes, while the task's\n",
         "d1r": "    # IMPRINT Drill v2 (D1R, real mode, segment practice with tune): only without RAX's expert episodes, while the task's\n",
         "w3": "    # IMPRINT Drill v2 with demonstrations (W3, real mode, whole episodes): only without RAX's expert episodes, while the task's\n",
         "d1r3": "    # IMPRINT Drill v2 with demonstrations (D1R3, real mode, segment practice with tune): only without RAX's expert episodes, while the task's\n",
         "d3": "    # IMPRINT Drill v3 with demonstrations (D3, real mode, judged segment practice): only without RAX's expert episodes, while the task's\n"}
HELPER_ANCHOR = "\n# Skills a setup does not use.\n"


def drill_rule(variant: str) -> str:
    v = variant.upper()
    return (DRILL[variant]
            + f"    # demo folder (the parent of its experts dir) carries NEWSTRUCT_{v}.\n"
            + f"    SkillRule('learn-with-demo-structure-{variant}', lambda s: not (not s.expert_demonstrations\n"
            + f"                                                            and _imprint_task_marker(s, 'NEWSTRUCT_{v}'))),\n")


def patch_recipes(p: Path, variant: str):
    s = p.read_text()
    if "'learn-with-demo-structure-n0'" not in s:
        old = "    SkillRule('learn-from-experts', lambda s: not s.expert_demonstrations),\n"
        new = old + "    # IMPRINT new structure (N0/N1/N3): only without RAX's expert episodes, and only while the task's experts dir\n" \
                    "    # carries the variant's marker.\n" + "".join(
            f"    SkillRule('learn-with-demo-structure-{v}', lambda s: not (not s.expert_demonstrations\n"
            f"                                                            and _imprint_marker(s, 'NEWSTRUCT_{v.upper()}'))),\n"
            for v in ('n0', 'n1', 'n3'))
        assert s.count(old) == 1, 'recipes.py anchor'
        s = s.replace(old, new, 1)
        if '_imprint_marker(setup, name)' not in s:
            helper = '''

def _imprint_marker(setup, name):
    """True when the task's experts directory carries the IMPRINT marker file `name`."""
    try:
        from services.dexjoco.demonstrations import expert_root
        return (expert_root(setup.task) / name).is_file()
    except Exception:
        return False
'''
            assert HELPER_ANCHOR in s, 'recipes.py helper anchor'
            s = s.replace(HELPER_ANCHOR, helper + HELPER_ANCHOR, 1)
        p.write_text(s)
        print('patched', p)
    if variant in DRILL and f"'learn-with-demo-structure-{variant}'" not in s:
        # after the N3 rule; gated like the others, on a marker in the task's demo folder (not in experts/)
        assert s.count(N3_RULE) == 1, f'recipes.py {variant} anchor'
        s = s.replace(N3_RULE, N3_RULE + drill_rule(variant), 1)
        if '_imprint_task_marker(setup, name)' not in s:
            helper = '''

def _imprint_task_marker(setup, name):
    """True when the task's demo folder (the parent of its experts directory) carries the IMPRINT marker file `name`."""
    try:
        from services.dexjoco.demonstrations import expert_root
        return (expert_root(setup.task).parent / name).is_file()
    except Exception:
        return False
'''
            assert HELPER_ANCHOR in s, 'recipes.py helper anchor'
            s = s.replace(HELPER_ANCHOR, helper + HELPER_ANCHOR, 1)
        p.write_text(s)
        print('patched', p, f'({variant} rule)')


def patch_host(p: Path):
    s = p.read_text()
    if 'IMPRINT_HIDDEN' not in s:
        s = patch_host_hidden(p, s)
    patch_host_tmp(p, s)


def patch_host_hidden(p: Path, s: str) -> str:
    old = ("    paths = [*repositories(), Path(root).resolve().parent, SOCKETS,\n"
           "             *(link.resolve() for link in sorted(PROJECT.iterdir()) if link.is_symlink())]\n")
    new = ("    paths = [*repositories(), Path(root).resolve().parent, SOCKETS,\n"
           "             *(link.resolve() for link in sorted(PROJECT.iterdir()) if link.is_symlink()),\n"
           "             *imprint_hidden(root)]\n")
    helper = '''IMPRINT_HIDDEN = 'imprint_hidden.txt'


def imprint_hidden(root):
    """IMPRINT: further paths to hide, one absolute path per line in <session root>/imprint_hidden.txt (written by
    imprint/harness/newstruct/launch_newstruct.sh before the agent starts); none when the file is absent."""
    listing = Path(root)/IMPRINT_HIDDEN
    if not listing.is_file():
        return []
    lines = (line.strip() for line in listing.read_text().splitlines())
    return [Path(line) for line in lines if line and not line.startswith('#') and Path(line).is_absolute()]


def hidden_paths(root, *, carved=False, kept=()):
'''
    assert s.count(old) == 1 and s.count('def hidden_paths(root, *, carved=False, kept=()):\n') == 1, 'agent_host anchors'
    s = s.replace(old, new, 1).replace('def hidden_paths(root, *, carved=False, kept=()):\n', helper, 1)
    p.write_text(s)
    print('patched', p)
    return s


TMP_OLD = ("                      'HF_HUB_OFFLINE': '1', **thread_variables(cpus)})\n"
           "    return variables\n")
TMP_NEW = ("                      'HF_HUB_OFFLINE': '1', **thread_variables(cpus)})\n"
           "    # IMPRINT private temp begin\n"
           "    if (Path(workspace).parent/'imprint_private_tmp').is_file():\n"
           "        # Claude Code's temp root inside this session's own socket directory (the one directory under\n"
           "        # SOCKETS that the sandbox re-allows); written by the IMPRINT launchers (NEWSTRUCT_PRIVATE_TMP=1)\n"
           "        variables['CLAUDE_CODE_TMPDIR'] = str(Path(socket).parent)\n"
           "    # IMPRINT private temp end\n"
           "    return variables\n")


def patch_host_tmp(p: Path, s: str):
    if 'imprint_private_tmp' in s:
        return
    assert s.count(TMP_OLD) == 1, 'agent_host environment anchor'
    p.write_text(s.replace(TMP_OLD, TMP_NEW, 1))
    print('patched', p, '(private temp)')


EFFORTS_OLD = "AGENT_EFFORTS = ('xhigh', 'max')\n"
EFFORTS_NEW = "AGENT_EFFORTS = ('medium', 'xhigh', 'max')  # IMPRINT: medium added (imprint/harness/newstruct/patch_checkout.py)\n"


def patch_effort(p: Path):
    s = p.read_text()
    if EFFORTS_NEW in s:
        return
    assert s.count(EFFORTS_OLD) == 1, 'config.py AGENT_EFFORTS anchor'
    p.write_text(s.replace(EFFORTS_OLD, EFFORTS_NEW, 1))
    print('patched', p)


if __name__ == '__main__':
    ck, variant = Path(sys.argv[1]), sys.argv[2]
    assert variant in ('rax', 'n0', 'n1', 'n3', *DRILL), variant
    patch_effort(ck / 'services/controller/config.py')
    if variant != 'rax':
        patch_recipes(ck / 'services/workspace/recipes.py', variant)
    patch_host(ck / 'harness/agent_host.py')
