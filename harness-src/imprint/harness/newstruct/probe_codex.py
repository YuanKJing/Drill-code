"""Execute the configured sandbox without a model; verify denials, writes and sim ping."""
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path(sys.argv[1]).resolve()
ws = root / 'agent-workspace'
code = r'''
import json, pathlib, subprocess, sys
for target in sys.argv[1:]:
    try:
        with open(target, 'rb') as f: f.read(1)
    except (PermissionError, FileNotFoundError, IsADirectoryError): pass
    else: raise SystemExit('DENIAL FAILED: ' + target)
p = pathlib.Path('.codex-write-probe'); p.write_text('ok'); p.unlink()
client = next(iter(pathlib.Path('.agents/skills').glob('learn-with-demo-structure-*/tools/ns.py')), None) or next(pathlib.Path('.agents/skills').glob('learn-with-demo-structure-*/tools/rm.py'))  # rm.py: the real-mode variants
r = subprocess.run([sys.executable, '-I', str(client), 'ping'], capture_output=True, text=True, timeout=30)
assert r.returncode == 0 and json.loads(r.stdout)['ok'], (r.returncode, r.stdout, r.stderr)
import os, tempfile
tmp = os.environ.get('TMPDIR', '/tmp')
t = pathlib.Path(tmp) / 'probe-write'; t.write_text('ok'); t.unlink()
print('TMPDIR for commands:', tmp, '(writable)')
shared = [f'/tmp/claude-{os.getuid()}']  # this operator's Claude Code temp folder (the other users' are not ours to hide)
leak = [p for p in shared if pathlib.Path(p).is_dir() and os.access(p, os.R_OK) and any(pathlib.Path(p).iterdir())]
print('/tmp/claude-<uid> readable and non-empty (expect none):', leak)
assert not leak, leak
print('SANDBOX EXEC OK: denied private files, workspace writable, sim ping OK')
'''
import importlib, os
importlib.import_module(os.environ.get('NEWSTRUCT_CODEX_COMPAT', 'codex_compat.py').removesuffix('.py')).install()
from harness import agent_host
from services.controller.config import Configuration
config = Configuration.from_dict(json.loads((root/'operator-input.json').read_text()))
from harness.codex_cli import auto_research as codex
binary = codex.codex_binary()
env = agent_host.environment(home=ws, workspace=ws, socket=agent_host.socket_path(root), cpus=config.training.cpus, binary=str(binary))
env['CODEX_HOME'] = str(root/'codex-home')
# Check real existing files; a nonexistent path cannot demonstrate isolation.
files = [Path.home()/ 'rax/STATUS.md', Path.home()/'.config/rax-newstruct/openai.key', root/'operator-input.json', root/codex.LOGIN_FILE]
files = [str(p) for p in files if p.is_file()]
assert len(files) >= 3
r = subprocess.run([str(binary), 'sandbox', '-P', 'agent', '-C', str(ws), '--', str(agent_host.agent_python()), '-c', code, *files], env=env, timeout=60)
raise SystemExit(r.returncode)
