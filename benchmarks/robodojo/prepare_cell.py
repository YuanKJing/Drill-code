#!/usr/bin/env python3
"""Prepare a clean, self-contained RoboDojo cell (Drill or native RAX) on top of public RAX (`robodojo-behavior/native`).

Usage:
    python3 benchmarks/robodojo/prepare_cell.py \\
        --rax ~/rax/rax-robodojo \\
        --dest ~/runs/rd-make_kong-drill \\
        --task make_kong \\
        --mode drill \\
        --episodes 32 \\
        --formal-episodes 50 \\
        --demos ~/data/robodojo-demos/make_kong/experts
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
DRILL_DIR = HERE / "drill"

# Default episode budgets and formal evaluation settings matching the RAX benchmark protocol.
RAX7_DEFAULTS = {
    "make_toast_random": {"episodes": 64, "formal_episodes": 45, "task_rules": "public", "subagents": 0},
    "hang_mugs_random": {"episodes": 64, "formal_episodes": 50, "task_rules": "public", "subagents": 0},
    "sweep_blocks_random": {"episodes": 64, "formal_episodes": 30, "task_rules": "public", "subagents": 0},
    "plug_in_charger": {"episodes": 8, "formal_episodes": 50, "task_rules": "code-summary", "subagents": 1},
    "swap_blocks": {"episodes": 16, "formal_episodes": 50, "task_rules": "public", "subagents": 0},
    "make_kong": {"episodes": 32, "formal_episodes": 50, "task_rules": "public", "subagents": 0},
    "pour_by_language": {"episodes": 8, "formal_episodes": 50, "task_rules": "code-summary", "subagents": 1},
}

START_DEMOS = (
    "This session has three demonstrations of the task with measured proprioception in `runtime/experts/`: read "
    "[learn-from-experts](.agents/skills/learn-from-experts/SKILL.md) before your first episode.\n"
)

DRILL_PATCHES = [
    (
        "services/controller/supervisor.py",
        '            raise RuntimeError("Exploration episodes exhausted")\n',
        '            raise RuntimeError("Exploration episodes exhausted")\n'
        "        from services.robodojo.shared_budget import native_admission  # Drill shared budget\n"
        "        native_admission(self.config.root, index)\n",
    ),
    (
        "services/controller/supervisor.py",
        "        runner.preflight()  # No episode/attempt is consumed by local preflight.\n",
        "        runner.preflight()  # No episode/attempt is consumed by local preflight.\n"
        "        if not formal:  # Drill shared budget: a rehearsal uses one unit\n"
        "            from services.robodojo.shared_budget import native_admission\n"
        "            if self.exploration_pool is not None:\n"
        '                raise RuntimeError("shared-budget mode does not support exploration_pool")\n'
        "            native_admission(self.config.root, index)\n",
    ),
    (
        "services/controller/frontend.py",
        "                'api_budget': self.s.budget()}\n",
        "                'api_budget': self.s.budget()}\n"
        "        from services.robodojo.shared_budget import public_status  # Drill shared budget\n"
        "        public_status(self.s.config.root, value)\n",
    ),
    (
        "services/controller/frontend.py",
        "    def robot(self, name, arguments):\n",
        "    def robot(self, name, arguments):  # Drill shared budget: practice ops, restore bookkeeping, motion gate\n"
        "        from services.robodojo import shared_budget as SB\n"
        "        return SB.robot(self, name, arguments, self._native_robot)\n\n"
        "    def _native_robot(self, name, arguments):\n",
    ),
    (
        "services/controller/backend.py",
        "        self.contract.require_robot(name, arguments)\n        from .gateway import MUTATING\n",
        "        self.contract.require_robot(name, arguments)\n"
        "        from services.robodojo import shared_budget as SB  # Drill shared budget: rest only in interactive episodes\n"
        "        SB.backend_gate(self, name, arguments)\n"
        "        from .gateway import MUTATING\n",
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


def _fill_template(text: str, units: int, has_demos: bool) -> str:
    text = text.replace("{UNITS}", str(units))
    if has_demos:
        return text.replace(
            "{DEMOS}",
            "Use the native `learn-from-experts` skill for the demonstrations in `runtime/experts/`;\n",
        )
    return text.replace("{DEMOS}do not", "Do not")


def prepare_cell(
    *,
    rax_source: Path,
    dest: Path,
    task: str,
    mode: str = "drill",
    episodes: int | None = None,
    formal_episodes: int | None = None,
    demos: Path | None = None,
    envs_dir: Path | None = None,
) -> dict:
    if mode not in ("drill", "rax"):
        raise ValueError(f"mode must be 'drill' or 'rax', got {mode!r}")

    defaults = RAX7_DEFAULTS.get(task, {"episodes": 16, "formal_episodes": 50, "task_rules": "public", "subagents": 0})
    n_episodes = episodes if episodes is not None else defaults["episodes"]
    n_formal = formal_episodes if formal_episodes is not None else defaults["formal_episodes"]

    rax_source = rax_source.resolve()
    dest = dest.resolve()
    if dest.exists():
        raise SystemExit(f"Destination already exists (refusing to overwrite): {dest}")
    if any((d / ".git").exists() for d in [dest, *dest.parents]):
        raise SystemExit(f"Refusing to create a run cell inside a git working tree: {dest}")
    if not (rax_source / "services/robodojo/mcp_server.py").is_file():
        raise SystemExit(f"Not a valid RAX robodojo-behavior/native checkout: {rax_source}")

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

    # 1. Optional demonstrations (copied into cell runtime and provisioned into agent workspaces)
    demos_installed = None
    if demos is not None:
        demos = demos.resolve()
        experts_src = demos / "experts" if (demos / "experts").is_dir() else demos
        if not experts_src.is_dir():
            raise SystemExit(f"Invalid RoboDojo demo directory: {demos}")
        dst_experts = runtime / "reference-demos/robodojo" / task / "experts"
        dst_experts.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(experts_src, dst_experts)
        demos_installed = str(dst_experts)

        demo_py = rax / "services/controller/demonstrations.py"
        _replace_once(
            demo_py,
            "    if record:\n        persist(config.root/'demonstration-context.json', context)\n",
            "    import shutil  # Drill: copy local expert demonstrations into the workspace\n"
            f"    shutil.copytree({str(dst_experts)!r}, workspace/'runtime/experts', dirs_exist_ok=True)\n"
            "    if record:\n        persist(config.root/'demonstration-context.json', context)\n",
        )
        skill_lfe = rax / "agent_skills/control/robodojo/learn-from-experts"
        if skill_lfe.exists():
            shutil.rmtree(skill_lfe)
        shutil.copytree(HERE / "skills/learn-from-experts", skill_lfe)
        _replace_once(rax / "auto_research_agent/AGENTS.md", "## Start here\n", "## Start here\n\n" + START_DEMOS)

    # 2. Install Drill rest-state tool, manual-flex skill, shared budget, and hooks when mode == 'drill'
    drill_record = None
    if mode == "drill":
        skill_dst = rax / "agent_skills/control/robodojo/manual-flex"
        shutil.copytree(
            DRILL_DIR / "manual-flex",
            skill_dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        skill_md = skill_dst / "SKILL.md"
        skill_md.write_text(_fill_template(skill_md.read_text(), n_episodes, bool(demos_installed)))

        agents = rax / "auto_research_agent/AGENTS.md"
        agents.write_text(
            _fill_template((DRILL_DIR / "banner.md").read_text(), n_episodes, bool(demos_installed))
            + "\n"
            + agents.read_text()
        )
        (rax / "auto_research_agent/START_PROMPT.md").write_text(
            _fill_template((DRILL_DIR / "start_prompt.txt").read_text(), n_episodes, bool(demos_installed))
        )

        install_rest = _load_module(HERE / "install_rest.py", "robodojo_install_rest")
        install_rest.install(rax)

        shutil.copyfile(HERE / "drill.py", rax / "services/robodojo/drill.py")
        (rax / "services/robodojo/drill.json").write_text(
            json.dumps({"keep_episode_starts": True, "shared_units": n_episodes}, indent=2) + "\n"
        )
        shutil.copyfile(DRILL_DIR / "shared_budget.py", rax / "services/robodojo/shared_budget.py")
        tool_py = rax / "services/robodojo/rest_tool.py"
        tool_py.write_text(
            tool_py.read_text()
            + "\n\n# Drill shared budget: add practice ops (charge, practice_end) to the robodojo_rest schema\n"
            + "DEFINITION = __import__('services.robodojo.shared_budget', fromlist=['x']).extend(DEFINITION)\n"
        )
        for rel, old, new in DRILL_PATCHES:
            _replace_once(rax / rel, old, new)

        drill_record = {
            "shared_units": n_episodes,
            "skill_sha256": _sha256(skill_md),
            "shared_budget_sha256": _sha256(rax / "services/robodojo/shared_budget.py"),
        }

    record = {
        "benchmark": "robodojo",
        "task": task,
        "mode": mode,
        "episodes": n_episodes,
        "formal_episodes": n_formal,
        "task_rules": defaults["task_rules"],
        "subagents": defaults["subagents"],
        "dest": str(dest),
        "rax": str(rax),
        "runtime": str(runtime),
        "demos": demos_installed,
        "drill": drill_record,
        "next_command": (
            f"cd {rax} && ROBODOJO_RUNTIME_ROOT={runtime} "
            f"python3 scripts/configure_auto_research.py "
            f"--task {task} --episodes {n_episodes} --formal-episodes {n_formal} "
            f"--task-rules {defaults['task_rules']} --subagents {defaults['subagents']} "
            "--sim-gpu 0 --agent-cli codex --agent-provider openai"
        ),
    }
    (dest / "CELL.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rax",
        type=Path,
        default=Path(os.environ.get("DRILL_RAX_ROBODOJO") or (Path.home() / "rax/rax-robodojo")),
        help="Path to a RAX robodojo-behavior/native checkout",
    )
    parser.add_argument("--dest", type=Path, required=True, help="Fresh private cell directory to create")
    parser.add_argument("--task", required=True, help="RoboDojo task name (e.g. make_kong, make_toast_random)")
    parser.add_argument("--mode", choices=("drill", "rax"), default="drill", help="Drill (default) or native RAX baseline")
    parser.add_argument("--episodes", type=int, default=None, help="Shared episode-equivalent budget (default: per-task RAX setting)")
    parser.add_argument("--formal-episodes", type=int, default=None, help="Held-out formal layouts (default: per-task RAX setting)")
    parser.add_argument("--demos", type=Path, default=None, help="Optional demo directory created by make_demos.py")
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
        envs_dir=args.envs,
    )
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
