"""Opt-in "protocol first" for CLAUDE sessions (the Claude counterpart of the protocol-first part of codex_official.py).

A Claude workspace reads its instructions as follows (RAX ``harness/claude_cli/auto_research.py``): ``CLAUDE.md`` is the one
line ``@AGENTS.md`` (Claude Code imports the file), so the agent's standing instructions are the workspace's ``AGENTS.md``
(RAX's template, workflow step 1 = "control the robot directly ... confirm success ... before automating"), and the skills
are ``.claude/skills`` -> ``../.agents/skills``. The first user message is ``START_PROMPT.md`` of the workspace, or RAX's
``--exec-prompt`` when the launcher gets one.

With NEWSTRUCT_PROTOCOL_FIRST=1 (launch_newstruct.sh, any agent; default off) the launch writes two files into the session
folder: ``imprint_protocol_banner.md`` and ``imprint_exec_prompt.txt``. This module applies them for Claude exactly as
codex_official.py does for Codex: the banner goes on top of the workspace's AGENTS.md (so on top of what CLAUDE.md imports),
and the text is the operator's start prompt (``--exec-prompt``). Without those files nothing changes.

Use as the launcher (launch_newstruct.sh does, only with NEWSTRUCT_PROTOCOL_FIRST=1 and the Claude agent):

    python claude_protocol.py harness.codex_cli.auto_research --config <operator-input.json> --non-interactive

The first argument is the module name RAX's launcher is normally started with (``python -m harness.codex_cli.auto_research``).
It is kept in the command line because RAX's ``scripts/stop_auto_research_agent.sh`` (harness/session_control.py) signals
only a process whose command line contains that name and the session's operator-input.json; this file removes it again
before it calls RAX's ``main``. ``apply_banner(root, workspace)`` is also what dry_prepare.py calls for a dry launch.
"""
import sys
from pathlib import Path

MODULE = 'harness.codex_cli.auto_research'


def apply_banner(root, workspace):
    """Put ``<root>/imprint_protocol_banner.md`` on top of ``<workspace>/AGENTS.md`` when the file exists. True if applied."""
    banner = Path(root) / 'imprint_protocol_banner.md'
    if not banner.is_file():
        return False
    agents = Path(workspace) / 'AGENTS.md'
    agents.write_text(banner.read_text().rstrip('\n') + '\n\n' + agents.read_text())
    return True


def protocol_args(argv):
    """``--exec-prompt <text>`` from the session's imprint_exec_prompt.txt when that file exists and the launch is a fresh
    one with no prompt of its own (as codex_official.protocol_args)."""
    if '--config' in argv and '--exec-prompt' not in argv and '--resume' not in argv:
        text = Path(argv[argv.index('--config') + 1]).resolve().parent / 'imprint_exec_prompt.txt'
        if text.is_file():
            return ['--exec-prompt', text.read_text().strip()]
    return []


def install():
    from harness.claude_cli import auto_research as claude
    prepare = claude.prepare_workspace   # claude.deploy looks this name up in the claude module at call time

    def prepare_with_protocol(config, home_name):
        prepared = prepare(config, home_name)
        apply_banner(config.root, prepared['workspace'])
        return prepared

    claude.prepare_workspace = prepare_with_protocol


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] != MODULE:
        raise SystemExit(f'usage: claude_protocol.py {MODULE} --config <operator-input.json> [RAX launcher options]')
    del sys.argv[1]
    sys.argv += protocol_args(sys.argv)
    install()
    from harness.codex_cli.auto_research import main
    main()
