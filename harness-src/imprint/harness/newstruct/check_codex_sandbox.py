"""Fail closed when a prepared Codex session lacks the required filesystem denials."""
import sys
import tomllib
from pathlib import Path


def check(root):
    root = Path(root)
    cfg = tomllib.loads((root / 'codex-home/config.toml').read_text())
    fs = cfg['permissions'][cfg['default_permissions']]['filesystem']
    hidden = [Path(p).resolve() for p in (root / 'imprint_hidden.txt').read_text().splitlines()]
    from harness import agent_host
    # RAX carves readable reference data and environments out of hidden trees.
    kept = [Path(p) for p, access in fs.items() if access in ('read', 'write')]
    hidden = [part for p in hidden for part in agent_host.carve(p, [*agent_host.reexposed_paths(), *kept])]
    denied = [Path(p) for p, access in fs.items() if access == 'deny']
    missing = [p for p in hidden if not any(p == q or q in p.parents for q in denied)]
    # Codex's deny list names every entry of a directory it cannot hide whole (a directory that holds the re-exposed
    # workspace) as it was when the config was written; a file created in such a directory afterwards (this launch's own
    # marker file, the log of a cell started later) cannot be in it. Only a path that existed when the config was written
    # counts as a missing denial.
    written = (root / 'codex-home/config.toml').stat().st_mtime
    late = [p for p in missing if p.exists() and p.lstat().st_ctime > written]
    missing = [str(p) for p in missing if p not in late]
    if late:
        print(f'note: {len(late)} path(s) created after the config was written are not in its deny list (Codex lists the entries of a '
              f'carved directory one by one): {[str(p) for p in late][:3]}')
    ws = str((root / 'agent-workspace').resolve())
    if missing or fs.get(ws) != 'write' or cfg['approval_policy'] != 'never':
        raise SystemExit(f'SANDBOX WRONG: missing denials {missing}, workspace={fs.get(ws)}')
    print('SANDBOX CONFIG OK: Codex hidden paths and workspace permissions verified (not an execution probe)')


if __name__ == '__main__':
    check(sys.argv[1])
