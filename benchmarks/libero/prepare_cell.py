#!/usr/bin/env python3
"""Prepare a clean, self-contained LIBERO-10 cell (Drill or native RAX) on top of a public RAX checkout.

Usage:
    python3 benchmarks/libero/prepare_cell.py \\
        --rax ~/rax/rax-dexjoco \\
        --dest ~/runs/lb-kitchen4_bowl_drawer-drill \\
        --task kitchen4_bowl_drawer \\
        --mode drill \\
        --episodes 16 \\
        --demos ~/data/libero-demos/kitchen4_bowl_drawer
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAX_LB = HERE / "rax_libero"
DRILL_DIR = HERE / "drill"

GENERIC_SKILL_SUBS = {
    "agent_skills/auto-research/autonomous-control/SKILL.md": [
        (
            'ctx.call("dexjoco_step", actions=action_rows)  # official rows: flange xyz, rotvec, hand joints',
            'ctx.call("libero_step", actions=action_rows)  # official rows: gripper-centre xyz, quaternion wxyz, gripper',
        ),
        ('ctx.call("dexjoco_hold", steps=10)', 'ctx.call("libero_hold", steps=10)'),
    ],
    "agent_skills/auto-research/gemini/SKILL.md": [
        ("`dexjoco_pixel_to_position`", "`libero_pixel_to_position`"),
    ],
    "agent_skills/auto-research/transfer-handoff/SKILL.md": [
        (
            "(`dexjoco_step` rows or `dexjoco_hold`), the flange orientation, the\n  hand joint targets of each grasp phase",
            "(`libero_step` rows or `libero_hold`), the gripper orientation, the\n  gripper commands of each grasp phase",
        ),
    ],
}

DRILL_BACKEND_PATCHES = [
    (
        "    @staticmethod\n    def validate(name, arguments):\n        T.validate_request(name, arguments)\n",
        "    @staticmethod\n    def validate(name, arguments):\n"
        "        from services.libero import shared_budget as SB  # Drill shared budget\n"
        "        SB.validate(name, arguments)\n",
    ),
    (
        "        self.contract.require_robot(name, arguments)\n        T.validate_request(name, arguments)\n",
        "        self.contract.require_robot(name, arguments)\n"
        "        from services.libero import shared_budget as SB  # Drill shared budget\n"
        "        SB.validate(name, arguments)\n"
        "        if name == T.REST and SB.total():\n"
        "            return SB.rest(self, arguments)\n",
    ),
    (
        "        self._require_budget()\n        self._loop_gate(name)\n",
        "        self._require_budget()\n"
        "        self._loop_gate(name)\n"
        "        SB.motion_gate(self, name, arguments)\n",
    ),
]

DRILL_SUPERVISOR_PATCHES = [
    (
        '        self.phase = "development"\n        self.state["exploration_started"] += 1',
        "        from services.libero.shared_budget import native_admission\n"
        "        native_admission(self.config.root, index)\n"
        '        self.phase = "development"\n        self.state["exploration_started"] += 1',
    ),
    (
        "        runner.preflight()  # No episode/attempt is consumed by local preflight.",
        "        runner.preflight()  # No episode/attempt is consumed by local preflight.\n"
        "        if not formal:\n"
        "            from services.libero.shared_budget import native_admission\n"
        "            if self.exploration_pool is not None:\n"
        '                raise RuntimeError("shared-budget mode does not support exploration_pool")\n'
        "            native_admission(self.config.root, index)",
    ),
]

DRILL_FRONTEND_PATCHES = [
    (
        "        if self.contract.bundle_tools:\n            value.update({",
        "        from services.libero.shared_budget import public_status\n"
        "        public_status(self.s.config.root, value)\n"
        "        if self.contract.bundle_tools:\n            value.update({",
    ),
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{path}: expected 1 occurrence of anchor {old[:80]!r}, found {count}")
    path.write_text(text.replace(old, new))


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fill_units(text: str, units: int) -> str:
    return (
        text.replace("manual-flex16-v2", f"manual-flex{units}-v2")
        .replace("16 episode-equivalent units", f"{units} episode-equivalent units")
        .replace("share 16 total units", f"share {units} total units")
        .replace("16-unit budget", f"{units}-unit budget")
        .replace("16 units", f"{units} units")
    )


def prepare_cell(
    *,
    rax_source: Path,
    dest: Path,
    task: str,
    mode: str = "drill",
    episodes: int = 16,
    formal_episodes: int = 50,
    demos: Path | None = None,
    episode_seconds: int | None = None,
    envs_dir: Path | None = None,
) -> dict:
    if mode not in ("drill", "rax"):
        raise ValueError(f"mode must be 'drill' or 'rax', got {mode!r}")

    tasks_mod = _load_module(RAX_LB / "tasks.py", "libero_tasks")
    tasks_mod.official(task)  # validate task name

    rax_source = rax_source.resolve()
    dest = dest.resolve()
    if dest.exists():
        raise SystemExit(f"Destination already exists (refusing to overwrite): {dest}")
    if any((d / ".git").exists() for d in [dest, *dest.parents]):
        raise SystemExit(f"Refusing to create a run cell inside a git working tree: {dest}")
    if not (rax_source / "services/benchmarks.py").is_file():
        raise SystemExit(f"Not a valid RAX checkout: {rax_source}")

    dest.mkdir(parents=True)
    rax = dest / "rax"
    shutil.copytree(
        rax_source,
        rax,
        symlinks=True,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", "runtime"),
    )
    runtime = rax / "runtime"
    runtime.mkdir()
    src_envs = envs_dir.resolve() if envs_dir else (rax_source / "runtime/envs")
    if src_envs.exists():
        (runtime / "envs").symlink_to(src_envs)

    # 1. Install the LIBERO backend (generates services/libero/backend.py from robotwin's backend)
    installer = _load_module(RAX_LB / "install.py", "libero_install")
    installer.install(rax, real_mode=True)

    # 2. Update RAX's generic skill references to LIBERO tools
    for rel, pairs in GENERIC_SKILL_SUBS.items():
        target = rax / rel
        if target.is_file():
            for old, new in pairs:
                _replace_once(target, old, new)

    # 3. Install Drill manual-flex skill, shared budget, and hooks when mode == 'drill'
    rest_store = dest / "observer/rest-store"
    drill_record = None
    if mode == "drill":
        rest_store.mkdir(parents=True)
        control = rax / "agent_skills/control/libero"
        skill_dst = control / "manual-flex"
        shutil.copytree(
            DRILL_DIR / "manual-flex",
            skill_dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        skill_md = skill_dst / "SKILL.md"
        skill_md.write_text(_fill_units(skill_md.read_text(), episodes))

        shutil.copyfile(DRILL_DIR / "shared_budget.py", rax / "services/libero/shared_budget.py")
        for rel, pairs in (
            ("services/libero/backend.py", DRILL_BACKEND_PATCHES),
            ("services/controller/supervisor.py", DRILL_SUPERVISOR_PATCHES),
            ("services/controller/frontend.py", DRILL_FRONTEND_PATCHES),
        ):
            for old, new in pairs:
                _replace_once(rax / rel, old, new)

        proto_path = rax / "services/libero/protocol.json"
        proto = json.loads(proto_path.read_text())
        proto.update(
            {
                "shared_units": episodes,
                "rest_store": str(rest_store),
                "restore_exact": True,
                "keep_episode_starts": True,
                "episode_seconds": episode_seconds if episode_seconds is not None else 7200,
            }
        )
        proto_path.write_text(json.dumps(proto, indent=2) + "\n")

        agents = rax / "auto_research_agent/AGENTS.md"
        agents.write_text(_fill_units((DRILL_DIR / "banner.md").read_text(), episodes) + "\n" + agents.read_text())
        (rax / "auto_research_agent/START_PROMPT.md").write_text(
            _fill_units((DRILL_DIR / "start_prompt.txt").read_text(), episodes)
        )
        drill_record = {
            "shared_units": episodes,
            "rest_store": str(rest_store),
            "skill_sha256": _sha256(skill_md),
            "shared_budget_sha256": _sha256(rax / "services/libero/shared_budget.py"),
        }
    elif episode_seconds is not None:
        proto_path = rax / "services/libero/protocol.json"
        proto = json.loads(proto_path.read_text())
        proto["episode_seconds"] = episode_seconds
        proto_path.write_text(json.dumps(proto, indent=2) + "\n")

    # 4. Optionally install pre-generated demonstrations into the cell's private runtime
    demos_installed = None
    if demos is not None:
        demos = demos.resolve()
        if not (demos / "manifest.json").is_file() or not (demos / "experts").is_dir():
            raise SystemExit(f"Invalid LIBERO demo directory (expected manifest.json and experts/): {demos}")
        dst_demos = runtime / "reference-demos/libero" / task
        dst_demos.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(demos, dst_demos)
        demos_installed = str(dst_demos)

    record = {
        "benchmark": "libero",
        "task": task,
        "official_task": tasks_mod.official(task),
        "mode": mode,
        "episodes": episodes,
        "formal_episodes": formal_episodes,
        "dest": str(dest),
        "rax": str(rax),
        "runtime": str(runtime),
        "demos": demos_installed,
        "drill": drill_record,
        "next_command": (
            f"cd {rax} && RAX_RUNTIME_ROOT={runtime} "
            f"python3 scripts/configure_auto_research.py "
            f"--benchmark libero --task {task} --episodes {episodes} "
            f"--formal-episodes {formal_episodes} --sim-gpu 0 "
            f"{'--expert-demonstrations 3 ' if demos_installed else '--expert-demonstrations 0 '}"
            "--agent-cli codex --agent-provider openai"
        ),
    }
    (dest / "CELL.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rax",
        type=Path,
        default=Path(os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco")),
        help="Path to a RAX dexjoco/native checkout",
    )
    parser.add_argument("--dest", type=Path, required=True, help="Fresh private cell directory to create")
    parser.add_argument("--task", required=True, help="LIBERO-10 short task name (e.g. kitchen4_bowl_drawer)")
    parser.add_argument("--mode", choices=("drill", "rax"), default="drill", help="Drill (default) or native RAX baseline")
    parser.add_argument("--episodes", type=int, default=16, help="Total shared episode-equivalent units (default: 16)")
    parser.add_argument("--formal-episodes", type=int, default=50, help="Held-out official initial states (default: 50)")
    parser.add_argument("--demos", type=Path, default=None, help="Optional demo directory (manifest.json + experts/)")
    parser.add_argument("--episode-seconds", type=int, default=None, help="Override per-episode wall-clock limit")
    parser.add_argument("--envs", type=Path, default=None, help="Optional shared runtime/envs directory to symlink")
    args = parser.parse_args()
    record = prepare_cell(
        rax_source=args.rax,
        dest=args.dest,
        task=args.task,
        mode=args.mode,
        episodes=args.episodes,
        formal_episodes=args.formal_episodes,
        demos=args.demos,
        episode_seconds=args.episode_seconds,
        envs_dir=args.envs,
    )
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
