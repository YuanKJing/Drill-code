"""Session-scoped compatibility for Codex 0.169's sandbox helper directory."""
from pathlib import Path


def install():
    from harness import agent_host
    from harness.codex_cli import auto_research as codex
    binary = codex.codex_binary
    def native_binary(path=None):
        found = binary(path)
        if found.suffix == '.js':
            candidates = list(found.parent.parent.glob('node_modules/@openai/codex-linux-*/vendor/*/bin/codex'))
            if len(candidates) != 1:
                raise RuntimeError('Install a native Codex binary for the RAX environment')
            return candidates[0].resolve()
        return found
    codex.codex_binary = native_binary
    original = codex.permissions

    def permissions(config, deployed, socket):
        helper = Path(deployed['codex_home']).resolve() / 'tmp'
        helper.mkdir(parents=True, exist_ok=True, mode=0o700)
        value = original(config, deployed, socket)
        # Codex can re-expose writable children inside denied parents. Only its
        # disposable helper directory is exposed; login/config/history stay hidden.
        value['filesystem'][str(helper)] = 'write'
        return value

    codex.permissions = permissions
    settings = codex.settings
    def private_settings(config, deployed, socket):
        value = settings(config, deployed, socket)
        effort = Path(config.root)/'codex_effort.txt'
        if effort.exists():
            requested = effort.read_text().strip()
            if requested not in ('low', 'medium', 'high', 'xhigh'):
                raise ValueError('Unsupported Codex reasoning effort')
            value['model_reasoning_effort'] = requested
        value['shell_environment_policy'] = {'exclude': ['RAX_MODEL_KEY']}
        return value
    codex.settings = private_settings


if __name__ == '__main__':
    install()
    from harness.codex_cli.auto_research import main
    main()
