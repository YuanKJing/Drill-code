"""Codex on the official ChatGPT login for the experiment sessions: codex_compat (native binary, the helper directory, the
effort file, RAX_MODEL_KEY kept out of the commands) plus

* ``cli_auth_credentials_store = "file"``: the session's CODEX_HOME holds only a link to the login file (RAX provider
  profile with ``[rax] chatgpt_auth``; no proxy, no key), so Codex must read its login from that file, not a keyring;
* an opt-in "protocol first" (NEWSTRUCT_PROTOCOL_FIRST=1 in launch_newstruct.sh writes ``imprint_protocol_banner.md`` and
  ``imprint_exec_prompt.txt`` into the session folder): the banner goes on top of the workspace's AGENTS.md and the text is
  the operator's start prompt (RAX's ``--exec-prompt``), both saying that the skill's protocol replaces step 1 of the AGENTS.md
  workflow (no manual success, no manual teleoperation). Without those files nothing changes. Reason: in a pilot the agent
  read the skill's paragraph and wrote "user AGENTS manual-first requirement takes precedence";
* a private temp folder for the agent's commands when the session folder has ``imprint_private_tmp_codex`` (written by
  launch_newstruct.sh with NEWSTRUCT_PRIVATE_TMP=1): ``TMPDIR`` = the session's own robot-socket directory
  (/tmp/rax-<uid>/<hash>), the one directory under the denied /tmp/rax-<uid> that the profile makes writable.

Select it with NEWSTRUCT_CODEX_COMPAT=codex_official.py (launch_newstruct.sh); used as the launcher
(``python codex_official.py --config ... --provider-home ... --profile ...``) exactly like codex_compat.py.
"""
from pathlib import Path


def install():
    # Preserve the compatible binary on direct resumes as well as fresh launches.
    from sandbox_preflight import select_bwrap
    select_bwrap()
    import codex_compat
    codex_compat.install()
    from harness.codex_cli import auto_research as codex
    base = codex.settings

    def official_settings(config, deployed, socket):
        value = base(config, deployed, socket)
        value['cli_auth_credentials_store'] = 'file'
        if (Path(config.root) / 'imprint_private_tmp_codex').exists():
            policy = dict(value.get('shell_environment_policy') or {})
            policy['set'] = {**policy.get('set', {}), 'TMPDIR': str(Path(socket).parent)}
            value['shell_environment_policy'] = policy
        return value

    codex.settings = official_settings
    prepare = codex.prepare_workspace

    def prepare_with_protocol(config, home_name):
        prepared = prepare(config, home_name)
        banner = Path(config.root) / 'imprint_protocol_banner.md'
        if banner.is_file():
            agents = Path(prepared['workspace']) / 'AGENTS.md'
            agents.write_text(banner.read_text().rstrip('\n') + '\n\n' + agents.read_text())
        return prepared

    codex.prepare_workspace = prepare_with_protocol


def protocol_args(argv):
    """``--exec-prompt <text>`` from the session's imprint_exec_prompt.txt (RAX's operator start prompt), when that file
    exists and the launch is a fresh one with no prompt of its own."""
    if '--config' in argv and '--exec-prompt' not in argv and '--resume' not in argv:
        text = Path(argv[argv.index('--config') + 1]).resolve().parent / 'imprint_exec_prompt.txt'
        if text.is_file():
            return ['--exec-prompt', text.read_text().strip()]
    return []


if __name__ == '__main__':
    import sys
    sys.argv += protocol_args(sys.argv)
    install()
    from harness.codex_cli.auto_research import main
    main()
