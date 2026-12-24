#!/usr/bin/env python3
"""Preflight environment checker for Drill simulation benchmarks (DexJoCo, RoboTwin 2.0, LIBERO-10, RoboDojo).

Usage:
    python3 scripts/check_env.py                # inspect all benchmarks
    python3 scripts/check_env.py dexjoco        # inspect one benchmark
    python3 scripts/check_env.py robotwin libero robodojo
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _status(label: str, path: Path | None, *, exists: bool | None = None, hint: str = "") -> bool:
    ok = path.exists() if (exists is None and path is not None) else bool(exists)
    tag = "OK  " if ok else "MISS"
    loc = str(path) if path is not None else "(unset)"
    extra = f"  ({hint})" if hint and not ok else ""
    print(f"  [{tag}] {label}: {loc}{extra}")
    return ok


def check_dexjoco() -> None:
    print("\n=== DexJoCo (11 official + 6 long-horizon tasks) ===")
    rax = Path(os.environ.get("D11_SOURCE_CHECKOUT") or os.environ.get("LONG_SOURCE_CHECKOUT") or os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco"))
    envs = Path(os.environ.get("D11_ENVS") or os.environ.get("LONG_ENVS") or (rax / "runtime/envs"))
    dexjoco = Path(os.environ.get("LONG_DEXJOCO_SRC") or os.environ.get("DRILL_DEXJOCO_SRC") or (rax / "DexJoCo"))
    demos = Path(os.environ.get("D11_DEMOS") or os.environ.get("DRILL_DEXJOCO_DEMOS") or (Path.home() / "rax/runtime-dexjoco/reference-demos/dexjoco"))
    _status("RAX dexjoco/native checkout", rax, hint="clone https://github.com/robot-agent-exploration/rax --branch dexjoco/native")
    wide = rax / "services/dexjoco/wide_layouts.py"
    _status("RAX wide_layouts bootstrap", wide, hint="run: python3 scripts/bootstrap_rax_dexjoco.py <rax>")
    _status("RAX Python environments", envs, hint="run RAX setup scripts inside <rax>")
    _status("DexJoCo source tree", dexjoco, hint="set LONG_DEXJOCO_SRC or DRILL_DEXJOCO_SRC")
    _status("DexJoCo reference demos", demos, hint="optional for --no-demos; see docs/SETUP.md")
    _status("Drill harness source", REPO_ROOT / "harness-src/imprint")


def check_robotwin() -> None:
    print("\n=== RoboTwin 2.0 (50 official tasks) ===")
    rax = Path(os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco"))
    rt_root = Path(os.environ.get("ROBOTWIN_ROOT") or (Path.home() / "RoboTwin"))
    rt_py = Path(os.environ.get("ROBOTWIN_PYTHON")) if os.environ.get("ROBOTWIN_PYTHON") else None
    _status("RAX dexjoco/native checkout", rax, hint="clone https://github.com/robot-agent-exploration/rax --branch dexjoco/native")
    _status("ROBOTWIN_ROOT", rt_root, hint="install RoboTwin 2.0 and export ROBOTWIN_ROOT")
    _status("ROBOTWIN_PYTHON", rt_py, exists=bool(rt_py and rt_py.is_file()), hint="export ROBOTWIN_PYTHON=/path/to/robotwin/bin/python")


def check_libero() -> None:
    print("\n=== LIBERO-10 (10 official tasks) ===")
    rax = Path(os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco"))
    port = Path(os.environ.get("LIBERO_PORT_ROOT") or (Path.home() / "libero"))
    lb_root = Path(os.environ.get("LIBERO_ROOT") or (port / "LIBERO-PRO"))
    lb_py = Path(os.environ.get("LIBERO_PYTHON") or (port / "venv/bin/python"))
    lb_data = Path(os.environ.get("LIBERO_DATASETS") or (port / "datasets/libero_10"))
    _status("RAX dexjoco/native checkout", rax, hint="clone https://github.com/robot-agent-exploration/rax --branch dexjoco/native")
    _status("LIBERO_ROOT", lb_root, hint="export LIBERO_ROOT=/path/to/LIBERO-PRO")
    _status("LIBERO_PYTHON", lb_py, hint="export LIBERO_PYTHON=/path/to/venv/bin/python")
    _status("LIBERO_DATASETS", lb_data, hint="export LIBERO_DATASETS=/path/to/datasets/libero_10")


def check_robodojo() -> None:
    print("\n=== RoboDojo (7 RAX benchmark tasks + custom) ===")
    rax = Path(os.environ.get("DRILL_RAX_ROBODOJO") or (Path.home() / "rax/rax-robodojo"))
    data = Path(os.environ.get("ROBODOJO_DATA_ROOT") or (Path.home() / "RoboDojo/data/RoboDojo"))
    _status("RAX robodojo-behavior/native checkout", rax, hint="clone https://github.com/robot-agent-exploration/rax --branch robodojo-behavior/native")
    _status("ROBODOJO_DATA_ROOT (for demos)", data, hint="optional if running without demonstrations")


def check_common() -> None:
    print("=== Host & Agent CLIs ===")
    print(f"  [OK  ] Python: {sys.version.split()[0]} ({sys.executable})")
    for tool in ("git", "bwrap", "claude", "codex", "nvidia-smi"):
        found = shutil.which(tool)
        _status(f"CLI `{tool}`", Path(found) if found else None, exists=bool(found))
    creds = [k for k in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY") if os.environ.get(k)]
    print(f"  [{'OK  ' if creds else 'INFO'}] Credential env vars set: {', '.join(creds) if creds else '(none currently exported)'}")


def main() -> None:
    valid = ("dexjoco", "robotwin", "libero", "robodojo")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "benchmarks",
        nargs="*",
        help=f"Benchmarks to check: {', '.join(valid)} (default: all)",
    )
    args = parser.parse_args()
    unknown = [b for b in args.benchmarks if b not in valid]
    if unknown:
        parser.error(f"invalid benchmark(s): {', '.join(unknown)} (choose from {', '.join(valid)})")
    selected = args.benchmarks or list(valid)
    check_common()
    fn_map = {
        "dexjoco": check_dexjoco,
        "robotwin": check_robotwin,
        "libero": check_libero,
        "robodojo": check_robodojo,
    }
    for name in selected:
        fn_map[name]()


if __name__ == "__main__":
    main()
