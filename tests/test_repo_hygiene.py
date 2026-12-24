"""Repository hygiene checks: Python/shell syntax and zero leaked private paths or secrets."""
from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

TEXT_SUFFIXES = {
    ".py",
    ".sh",
    ".md",
    ".txt",
    ".json",
    ".toml",
    ".yml",
    ".yaml",
    ".html",
    ".xml",
}

FORBIDDEN_PATTERNS = [
    (re.compile(r"/home/ywang"), "hardcoded /home/ywang path"),
    (re.compile(r"/data/ywang"), "hardcoded /data/ywang path"),
    (re.compile(r"/mnt/workspace/"), "hardcoded /mnt/workspace/ path"),
    (re.compile(r"sub2api", re.I), "internal proxy reference (sub2api)"),
    (re.compile(r"cocomatrix", re.I), "internal infra reference (cocomatrix)"),
    (re.compile(r"jd-h200", re.I), "internal host reference (jd-h200)"),
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}"), "possible Anthropic API key"),
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "possible GitHub PAT"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "possible GitHub fine-grained PAT"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "possible AWS access key"),
]


def _iter_repo_files():
    for path in sorted(REPO_ROOT.rglob("*")):
        if ".git" in path.parts or "__pycache__" in path.parts or ".pytest_cache" in path.parts:
            continue
        if path.is_file():
            yield path


def test_all_python_files_parse():
    py_files = [p for p in _iter_repo_files() if p.suffix == ".py"]
    assert len(py_files) >= 120, f"Expected full repo Python files, found only {len(py_files)}"
    errors = []
    for path in py_files:
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            errors.append(f"{path.relative_to(REPO_ROOT)}: {exc}")
    assert not errors, "Python syntax errors:\n" + "\n".join(errors)


def test_all_shell_scripts_parse():
    sh_files = [p for p in _iter_repo_files() if p.suffix == ".sh"]
    assert len(sh_files) >= 5
    errors = []
    for path in sh_files:
        res = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        if res.returncode != 0:
            errors.append(f"{path.relative_to(REPO_ROOT)}: {res.stderr.strip()}")
    assert not errors, "Shell syntax errors:\n" + "\n".join(errors)


def test_no_private_paths_or_secrets():
    self_path = Path(__file__).resolve()
    violations = []
    for path in _iter_repo_files():
        if path.resolve() == self_path:
            continue
        if path.suffix not in TEXT_SUFFIXES and path.name not in ("LICENSE", ".gitignore"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for lineno, line in enumerate(text.splitlines(), 1):
            for pattern, desc in FORBIDDEN_PATTERNS:
                if pattern.search(line):
                    violations.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {desc}: {line.strip()[:120]}")
    assert not violations, "Private path / secret hygiene violations:\n" + "\n".join(violations)
