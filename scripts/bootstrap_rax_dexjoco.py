#!/usr/bin/env python3
"""Bootstrap a fresh RAX (`dexjoco/native`) checkout for Drill's DexJoCo tasks (idempotent).

Upstream RAX:
    git clone --branch dexjoco/native https://github.com/robot-agent-exploration/rax.git ~/rax/rax-dexjoco

This script installs the `IMPRINT wide layouts` hooks (`services/dexjoco/wide_layouts.py` and the
matching task/session/checks hooks) that `imprint/harness/dexjoco11/prepare_root.py` and
`imprint/harness/dexjoco_long/prepare_root.py` require, without modifying any official task's
default behavior.

Usage:
    python3 scripts/bootstrap_rax_dexjoco.py /path/to/rax-dexjoco
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WIDE_SRC = REPO_ROOT / "imprint/harness/hanoi_wide/wide_layouts.py"
PATCH_CHECKOUT = REPO_ROOT / "harness-src/imprint/harness/newstruct/patch_checkout.py"


def _patch_once(path: Path, anchor: str, replacement: str, marker: str) -> bool:
    text = path.read_text()
    if marker in text:
        return False
    count = text.count(anchor)
    if count != 1:
        raise RuntimeError(f"{path}: expected 1 match for anchor {anchor!r}, found {count}")
    path.write_text(text.replace(anchor, replacement))
    return True


def bootstrap(checkout: Path, *, with_d3_patch: bool = True) -> dict:
    checkout = checkout.resolve()
    required = [
        checkout / "services/dexjoco/tasks.py",
        checkout / "services/dexjoco/session.py",
        checkout / "services/dexjoco/checks.py",
        checkout / "services/workspace/recipes.py",
    ]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise SystemExit(f"Not a valid RAX dexjoco/native checkout; missing: {', '.join(missing)}")

    changed: list[str] = []
    wide_dst = checkout / "services/dexjoco/wide_layouts.py"
    shutil.copy2(WIDE_SRC, wide_dst)
    changed.append("services/dexjoco/wide_layouts.py")

    patches = [
        (
            "services/dexjoco/tasks.py",
            '    """Harness task -> (official env name, official config regime)."""\n',
            '    """Harness task -> (official env name, official config regime)."""\n'
            "    from services.dexjoco.wide_layouts import WIDE_TASKS  # IMPRINT wide layouts\n"
            "    if task in WIDE_TASKS:\n"
            "        return WIDE_TASKS[task]\n",
            "IMPRINT wide layouts",
        ),
        (
            "services/dexjoco/tasks.py",
            '    return sorted([*OFFICIAL_TASKS, *(f"{name}{RANDOM_SUFFIX}" for name in OFFICIAL_TASKS)])\n',
            "    from services.dexjoco.wide_layouts import WIDE_TASKS  # IMPRINT wide task names\n"
            '    return sorted([*OFFICIAL_TASKS, *(f"{name}{RANDOM_SUFFIX}" for name in OFFICIAL_TASKS), *WIDE_TASKS])\n',
            "IMPRINT wide task names",
        ),
        (
            "services/dexjoco/session.py",
            "        env.env = self.tap\n",
            "        env.env = self.tap\n"
            "        from services.dexjoco.wide_layouts import install  # IMPRINT wide layouts\n"
            "        install(self.tap.unwrapped, self.task)\n",
            "IMPRINT wide layouts",
        ),
        (
            "services/dexjoco/checks.py",
            "    env.env = tap\n",
            "    env.env = tap\n"
            "    from services.dexjoco.wide_layouts import install  # IMPRINT wide layouts\n"
            "    install(tap.unwrapped, task)\n",
            "IMPRINT wide layouts",
        ),
    ]
    for rel, anchor, replacement, marker in patches:
        if _patch_once(checkout / rel, anchor, replacement, marker):
            changed.append(rel)

    if with_d3_patch:
        import subprocess

        subprocess.run(
            [sys.executable, "-B", str(PATCH_CHECKOUT), str(checkout), "d3"],
            check=True,
            capture_output=True,
            text=True,
        )
        changed.append("patch_checkout(d3)")

    return {"checkout": str(checkout), "applied": changed}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="Path to a cloned RAX dexjoco/native checkout")
    parser.add_argument(
        "--skip-d3-patch",
        action="store_true",
        help="Install wide_layouts hooks only (skip patch_checkout.py d3)",
    )
    args = parser.parse_args()
    result = bootstrap(args.checkout, with_d3_patch=not args.skip_d3_patch)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
