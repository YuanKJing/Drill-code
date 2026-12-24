"""The isolated analyst (jmy 2026-11-27, harness v2 part 3): a second agent, started by the harness after each
inner-loop run, that reads only the distilled evidence and names the cell (segment x component) the acting agent
should change. Its own Codex home lives inside the session's codex-home (hidden from the acting agent); it has no
robot tools, its sandbox hides what the acting agent's hides plus the acting agent's transcripts, it cannot write
outside its evidence folder, and its model calls go through the run's own budget guard. The acting agent receives
only the schema-checked JSON it returns.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

CODEX = os.environ.get('CODEX_BIN') or shutil.which('codex') or 'codex'
KINDS = ('structure', 'perception', 'primitive', 'check', 'parameter')
PROMPT = """You are the analyst of a robot-learning session. Another agent writes and runs a robot program; you do not
act. The folder you are in holds the evidence (read every file):
- runs.jsonl: every whole run so far: how many of the task's sub-goals the operator found done (progress / of).
- inner_loop.json: the last inner-loop run (segment trials from kept rest states, judged by the operator: pass
  counts per segment, parameter search generations and commits, your program's checks' agreement with the operator,
  failures attributed to cells "segment | step").
- program/: the current program (strategy.json: steps and segments ("rest_after"), params.json, primitives.py,
  ground.py (perception), verify.py (checks), spec.json).
- s1_logs.txt: the step logs of the most recent runs (which step failed first, with its evidence).
Name the one change most likely to raise the success rate, at the cell where the evidence points. Reply with ONLY one
JSON object, no other text:
{"segment": <int>, "step": "<step id>", "component": "structure|perception|primitive|check|parameter",
 "change": "<what to change, concretely, in at most 3 sentences>", "evidence": ["<file: line or fact>", ...],
 "confidence": <0..1>}"""


def _evidence(root: Path, ev: Path):
    work = root / 'agent-workspace'
    if ev.exists():
        shutil.rmtree(ev)
    (ev / 'program').mkdir(parents=True)
    mech = root / 'mechanism.jsonl'
    rows = [json.loads(l) for l in mech.read_text().splitlines()] if mech.is_file() else []
    (ev / 'runs.jsonl').write_text(''.join(json.dumps({k: r.get(k) for k in ('progress', 'of')}) + '\n'
                                           for r in rows if r.get('event') == 'whole_run'))
    last = work / 'memory/practice_last.json'
    (ev / 'inner_loop.json').write_text(last.read_text() if last.is_file() else '{}')
    for f in (work / 'code/s1').iterdir():
        if f.suffix in ('.py', '.json') and f.is_file():
            shutil.copy2(f, ev / 'program' / f.name)
    logs = sorted((root / 'published/runs').glob('interactive-*/calls/*/response.json'), key=lambda p: p.stat().st_mtime)[-40:]
    lines = []
    for p in logs:
        lines += [l for l in p.read_text(errors='replace').split('\\n') if 'S1LOG' in l]
    (ev / 's1_logs.txt').write_text('\n'.join(lines[-300:])[-60000:])


def _config(root: Path, home: Path, ev: Path):
    """The acting agent's Codex configuration, without its robot tools, with its transcripts and workspace writes
    taken away and the evidence folder readable."""
    text = (root / 'codex-home/config.toml').read_text()
    out = []
    for line in text.splitlines():
        if line.startswith('"mcp_servers"'):
            continue
        if line.startswith('"permissions"'):
            line = line.replace(f'"{root}/codex-home" = "deny"', f'"{root}/codex-home/sessions" = "deny", "{ev}" = "write"')
            line = line.replace(f'"{root}/agent-workspace" = "write"', f'"{root}/agent-workspace" = "read"')
        if line.startswith('"projects"'):
            continue
        out.append(line)
    home.mkdir(parents=True, exist_ok=True)
    (home / 'config.toml').write_text('\n'.join(out) + '\n')


def run(root, timeout=900):
    """Run the analyst once; returns (diagnosis or None, record)."""
    root = Path(root)
    base = root / 'codex-home/analyst'
    home, ev = base / 'home', base / 'evidence'
    _evidence(root, ev)
    _config(root, home, ev)
    login = json.loads((root / 'agent-login.json').read_text())
    env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': str(home), 'CODEX_HOME': str(home), 'LANG': 'C.UTF-8',
           'RAX_MODEL_KEY': Path(login['key_file']).read_text().strip()}
    t0, stdout, stderr, code, tries = time.time(), '', '', None, 0
    while tries < 3 and not re.search(r'"component"', stdout):  # a provider error ends a run with no reply: retry
        tries += 1
        try:
            out = subprocess.run([CODEX, '--cd', str(ev), 'exec', '--skip-git-repo-check', PROMPT], env=env, cwd=ev,
                                 capture_output=True, text=True, timeout=timeout)
            stdout, stderr, code = out.stdout, out.stderr, out.returncode
        except subprocess.TimeoutExpired as e:
            stdout, code = (e.stdout or b'').decode() if isinstance(e.stdout, bytes) else (e.stdout or ''), 'timeout'
            break
    found = None
    for m in re.finditer(r'\{.*\}', stdout, re.S):
        try:
            d = json.loads(m.group(0))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get('component') in KINDS:
            found = {k: d.get(k) for k in ('segment', 'step', 'component', 'change', 'evidence', 'confidence')}
    record = {'seconds': round(time.time() - t0, 1), 'returncode': code, 'ok': found is not None, 'tries': tries}
    (base / f'reply-{int(t0)}.txt').write_text(stdout[-20000:] + '\n--- stderr\n' + stderr[-5000:])
    return found, record
