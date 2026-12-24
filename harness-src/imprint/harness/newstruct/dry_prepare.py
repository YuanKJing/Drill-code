"""Dry run of a session's deployment without any login, network, frontend, simulator or model: the steps
``harness/claude_cli/auto_research.deploy`` takes for a fresh Claude session, minus the experiment-token check and
the login record (prepare_workspace: template, skills, TASK.md, demonstrations, published run tree, reference
links, configuration.json; claude_workspace: CLAUDE.md and .claude/skills; write_home: claude-home/settings.json with
the sandbox, mcp.json, .claude.json). What remains untested is everything after: start_frontend and the agent CLI.

    cd <checkout> && RAX_RUNTIME_ROOT=<runtime> PYTHONPATH=<checkout> runtime/envs/host/bin/python \
        <imprint>/harness/newstruct/dry_prepare.py <session root>/operator-input.json

Prints a JSON summary: skills installed, denyRead / allowRead / allowWrite, workspace symlinks, file count and size.
"""
import json
import os
import sys
from pathlib import Path


def main(cfg_path):
    from harness import agent_host
    from harness.claude_cli import auto_research as claude
    from harness.codex_cli.auto_research import prepare_workspace
    from services.controller.config import Configuration, with_task_timeouts
    config = with_task_timeouts(Configuration.from_dict(json.loads(Path(cfg_path).read_text())))
    root = config.root
    if (root / 'agent-workspace').exists():
        raise SystemExit(f'{root} already has a workspace')
    if config.agent_cli == 'codex':
        import importlib, os
        importlib.import_module(os.environ.get('NEWSTRUCT_CODEX_COMPAT', 'codex_compat.py').removesuffix('.py')).install()
        from harness.codex_cli import auto_research as codex
        deployed = codex.deploy(config,
            provider_home=Path(os.environ['NEWSTRUCT_PROVIDER_HOME']),
            profile=os.environ.get('NEWSTRUCT_PROFILE', 'openai'))
        print(json.dumps({'root': str(root), 'agent': 'codex',
                          'workspace': str(deployed['workspace'])}))
        return
    prepared = prepare_workspace(config, claude.HOME_NAME)
    import claude_protocol   # protocol-first (NEWSTRUCT_PROTOCOL_FIRST=1): the banner on top of AGENTS.md, as the real launch does
    claude_protocol.apply_banner(root, prepared['workspace'])
    claude.claude_workspace(prepared['workspace'])
    deployed = {'workspace': prepared['workspace'], 'claude_home': prepared['home'],
                'configuration': prepared['configuration'], 'subagents': claude.subagent_cap(config)}
    claude.write_home(config, deployed)
    ws = Path(prepared['workspace'])
    settings = json.loads((Path(prepared['home']) / 'settings.json').read_text())
    files = [p for p in ws.rglob('*') if p.is_file() and not p.is_symlink()]
    links = {str(p.relative_to(ws)): str(p.readlink()) for p in ws.rglob('*') if p.is_symlink()}
    print(json.dumps({
        'root': str(root), 'task': config.task, 'expert_demonstrations': config.expert_demonstrations,
        'skills': sorted(p.name for p in (ws / '.agents/skills').iterdir()),
        'denyRead': settings['sandbox']['filesystem']['denyRead'],
        'allowRead': settings['sandbox']['filesystem']['allowRead'],
        'allowWrite': settings['sandbox']['filesystem']['allowWrite'],
        'permissions_allow': settings['permissions']['allow'],
        'robot_socket': str(agent_host.socket_path(root)),
        'workspace_links': links, 'workspace_files': len(files),
        'workspace_mb': round(sum(p.stat().st_size for p in files) / 1e6, 1)}, indent=1))


if __name__ == '__main__':
    main(sys.argv[1])
