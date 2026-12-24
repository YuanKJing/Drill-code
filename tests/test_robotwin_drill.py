"""Offline CPU unit tests for RoboTwin 2.0 backend, advisory-v2 S1 runtime, shared budget, and cell prep."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import multiprocessing as mp
import os
import subprocess
import sys
import tempfile
import types
from fractions import Fraction
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RT_DIR = REPO_ROOT / "benchmarks/robotwin"
RT_RUNTIME = RT_DIR / "drill/manual-flex/template/s1/runtime.py"
RT_SHARED_BUDGET = RT_DIR / "drill/shared_budget.py"
RT_TASKS = RT_DIR / "rax_robotwin/tasks.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _toy_program(root: Path, steps: list[dict], **strategy) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    spec = {
        "objects": {"o": {"locator": "fixed"}},
        "subgoals": {g: {"check": "flag", "args": {"name": g}} for g in ("a_ok", "b_ok", "c_ok", "d_ok", "ready")},
        "success": ["d_ok"],
        "robot": {"observe": "robotwin_observe", "step": "robotwin_step", "hold": "robotwin_hold"},
    }
    (root / "ground.py").write_text("LOCATORS = {'fixed': lambda obs, obj, params: {'center': [0, 0, 0]}}\n")
    (root / "obs.py").write_text("def decode(reply):\n    return reply\n")
    (root / "verify.py").write_text(
        "def flag(world, args, theta):\n"
        "    n = args['name']\n"
        "    held = theta.get('P.x', 0) >= theta.get('P.need', 0.2) if n == 'a_ok' else n != 'ready'\n"
        "    return held, {'held': held}\n"
        "CHECKS = {'flag': flag}\n"
    )
    (root / "primitives.py").write_text(
        "def move(robot, world, args, theta):\n    robot.step([[0.0] * 16])\n    return {}\n"
        "def recover(robot, world, args, theta):\n    robot.hold(1)\n    return {}\n"
        "PRIMITIVES = {'move': move, 'recover': recover}\n"
    )
    (root / "params.json").write_text(
        json.dumps({"P.x": {"value": 0.1, "std": 0.1, "range": [0, 1]}, "P.need": {"value": 0.2}})
    )
    (root / "spec.json").write_text(json.dumps(spec))
    (root / "strategy.json").write_text(json.dumps({**strategy, "steps": steps}))
    return root


def _step(step_id: str, **kw) -> dict:
    return {"id": step_id, "primitive": "move", "subgoal": f"{step_id}_ok", **kw}


class _Ctx:
    def call(self, name, **args):
        return {}


def test_robotwin_task_catalog_has_50_official_tasks():
    tasks = _load(RT_TASKS, "test_rt_tasks")
    assert len(tasks.TASKS) == 50
    assert len(tasks.task_names()) == 100
    assert tasks.official("handover_block") == ("handover_block", "demo_clean")
    assert tasks.official("handover_block_random") == ("handover_block", "demo_randomized")
    with pytest.raises(ValueError):
        tasks.official("nonexistent_task")


def test_robotwin_advisory_v2_runtime_behaviors(tmp_path):
    rt = _load(RT_RUNTIME, "test_rt_advisory_v2")

    def run_prog(name, steps, **strategy):
        root = _toy_program(tmp_path / name, steps, **strategy)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            summary = rt.run(_Ctx(), root)
        events = [json.loads(line[6:]) for line in buf.getvalue().splitlines() if line.startswith("S1LOG ")]
        return summary, events, root

    abcd = [_step("a"), _step("b"), _step("c"), _step("d")]

    # 1. Default advisory-v2 continues past a failed check
    s, ev, _ = run_prog("default", abcd)
    assert s["attempted_subgoals"] == ["a_ok", "b_ok", "c_ok", "d_ok"]
    assert s["completed_steps"] == 3
    assert s["first_failed_subgoal"] == "a_ok"
    assert any(e["s1"] == "advisory_check" for e in ev)

    # 2. In-place retry ladder succeeds without mutating params.json
    s, _, root = run_prog("retry_ok", [_step("a", search=["P.x"], recover="recover"), _step("b"), _step("c"), _step("d")])
    assert [(x["value"], x["ok"]) for x in s["ladders"]] == [(0.15, False), (0.05, False), (0.2, True)]
    assert s["completed_steps"] == 4
    assert json.loads((root / "params.json").read_text())["P.x"]["value"] == 0.1

    # 3. Exhausted ladder logs advisory_check and continues
    root = _toy_program(tmp_path / "exhaust", [_step("a", search=["P.x"], recover="recover"), _step("b"), _step("c"), _step("d")])
    (root / "params.json").write_text(json.dumps({"P.x": {"value": 0.1, "std": 0.01, "range": [0, 0.15]}, "P.need": {"value": 0.2}}))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        s = rt.run(_Ctx(), root)
    ev = [json.loads(line[6:]) for line in buf.getvalue().splitlines() if line.startswith("S1LOG ")]
    assert len(s["ladders"]) == 6
    assert s["attempted_subgoals"] == ["a_ok", "b_ok", "c_ok", "d_ok"]
    assert any(e["s1"] == "advisory_check" and e.get("kind") == "retry_exhausted_or_refused" for e in ev)

    # 4. Explicit on_fail: abort and hard: true stop
    s, _, _ = run_prog("abort", [_step("a", on_fail="abort"), _step("b")])
    assert s["attempted_subgoals"] == ["a_ok"]
    s, _, _ = run_prog("hard", [_step("a", hard=True), _step("b")])
    assert s["attempted_subgoals"] == ["a_ok"]

    # 5. Failed prerequisite gate is advisory in advisory-v2
    s, ev, _ = run_prog("gate", [_step("b", gate="ready"), _step("c"), _step("d")])
    assert s["attempted_subgoals"] == ["b_ok", "c_ok", "d_ok"]
    assert any(e["s1"] == "advisory_check" and e.get("kind") == "prerequisite" for e in ev)

    # 6. stop-v1 contract stops at first failed check
    s, _, _ = run_prog("stop_v1", abcd, execution_contract="stop-v1")
    assert s["attempted_subgoals"] == ["a_ok"]


def _install_fake_robotwin_service(monkeypatch, units: int | None):
    """Register minimal in-memory services.robotwin.{tasks,tools} and services.simulator.io for offline SB tests."""
    svc_pkg = types.ModuleType("services")
    rt_pkg = types.ModuleType("services.robotwin")
    sim_pkg = types.ModuleType("services.simulator")
    io_mod = types.ModuleType("services.simulator.io")

    def reject_unless(cond, msg):
        if not cond:
            raise ValueError(msg)

    io_mod.reject_unless = reject_unless
    tasks_mod = types.ModuleType("services.robotwin.tasks")
    tasks_mod.protocol = lambda: ({"real_mode": True, "shared_units": units} if units else {"real_mode": True})
    tools_mod = types.ModuleType("services.robotwin.tools")
    tools_mod.validate_request = lambda name, args: (_ for _ in ()).throw(ValueError("native rejected")) if args.get("op") == "charge" else None

    monkeypatch.setitem(sys.modules, "services", svc_pkg)
    monkeypatch.setitem(sys.modules, "services.robotwin", rt_pkg)
    monkeypatch.setitem(sys.modules, "services.robotwin.tasks", tasks_mod)
    monkeypatch.setitem(sys.modules, "services.robotwin.tools", tools_mod)
    monkeypatch.setitem(sys.modules, "services.simulator", sim_pkg)
    monkeypatch.setitem(sys.modules, "services.simulator.io", io_mod)
    return _load(RT_SHARED_BUDGET, "services.robotwin.shared_budget")


def _race_worker(sb_path_str: str, root_str: str, units: int, queue):
    svc_pkg = types.ModuleType("services")
    rt_pkg = types.ModuleType("services.robotwin")
    tasks_mod = types.ModuleType("services.robotwin.tasks")
    tasks_mod.protocol = lambda: {"shared_units": units}
    sys.modules["services"] = svc_pkg
    sys.modules["services.robotwin"] = rt_pkg
    sys.modules["services.robotwin.tasks"] = tasks_mod
    sb = _load(Path(sb_path_str), "services.robotwin.shared_budget")
    try:
        sb.SharedBudget(Path(root_str)).charge(Fraction(1, 4), "race", "e1")
        queue.put(1)
    except sb.Refused:
        queue.put(0)


def test_robotwin_shared_budget_accounting_gates_and_concurrency(tmp_path, monkeypatch):
    sb = _install_fake_robotwin_service(monkeypatch, units=16)

    class _Sim:
        def __init__(self):
            self.active, self.episode_id, self.stored = True, "e1", {"ep100s0"}

        def request(self, kind, action=None, name="", target=None):
            if kind == "observe":
                return {}
            if action == "list":
                return {"rests": sorted(self.stored)}
            if action == "restore":
                assert name in self.stored
                return {"restored": name}
            return {"ok": True}

    class _Backend:
        def __init__(self, root):
            self.sim = _Sim()
            self.config = types.SimpleNamespace(root=root)
            self.mode = "exploration"
            self._episode_layout = 100
            self._evaluation = None

        def _exploring(self):
            return self.sim.active and self.mode == "exploration"

        def _observation_packet(self, obs):
            return {"observation": True}, []

    ws = tmp_path / "ws"
    root = tmp_path / "session"
    root.mkdir()
    (root / "agent-workspace").symlink_to(ws)
    _toy_program(ws / "code/s1", [_step("a"), _step("b", rest_after=True), _step("c"), _step("d")])
    _toy_program(ws / "code/s3", [_step("a"), _step("b"), _step("c")])

    budget = sb.SharedBudget(root)
    sb.native_admission(root, 0)
    sb.native_admission(root, 0)  # idempotent
    assert budget.state()["native_used"] == 1

    b = _Backend(root)
    with pytest.raises(ValueError, match="phase count"):
        sb.rest(b, {"op": "charge", "steps": 1, "of": 3, "cmd": "t", "program": "code/s1"})
    with pytest.raises(ValueError):
        sb.rest(b, {"op": "charge", "steps": 1, "of": 4, "cmd": "t", "program": "../outside"})

    # Uncharged restore blocks motion until charged
    sb.rest(b, {"op": "restore", "name": "ep100s0"})
    with pytest.raises(RuntimeError, match="practice state"):
        sb.motion_gate(b, "robotwin_step", {"actions": [[0] * 16]})

    sb.rest(b, {"op": "charge", "steps": 1, "of": 4, "cmd": "seg", "program": "code/s1"})
    sb.motion_gate(b, "robotwin_step", {"actions": [[0] * 16] * 3})
    sb.rest(b, {"op": "practice_end"})
    with pytest.raises(RuntimeError):
        sb.motion_gate(b, "robotwin_step", {"actions": [[0] * 16]})

    # Exact fraction math: 1 native + 1/4 + 3*(1/3) = 9/4 used; add 13 natives -> 3/4 left
    for _ in range(3):
        sb.rest(b, {"op": "charge", "steps": 1, "of": 3, "cmd": "third", "program": "code/s3"})
    for idx in range(1, 14):
        sb.native_admission(root, idx)
    assert Fraction(budget.state()["remaining_exact"]) == Fraction(3, 4)

    # Below 1 unit: native episode refused, exploration_remaining capped to 0
    with pytest.raises(sb.Refused, match="no episode started"):
        sb.native_admission(root, 14)
    st = {"exploration_remaining": 5}
    sb.public_status(root, st)
    assert st["exploration_remaining"] == 0

    # Concurrent race: 6 processes requesting 1/4 unit when 3/4 left -> exactly 3 succeed
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    procs = [ctx.Process(target=_race_worker, args=(str(RT_SHARED_BUDGET), str(root), 16, q)) for _ in range(6)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    assert sum(q.get() for _ in procs) == 3
    assert Fraction(budget.state()["remaining_exact"]) == 0


@pytest.mark.skipif(not os.environ.get("DRILL_TEST_RAX_DEXJOCO"), reason="set DRILL_TEST_RAX_DEXJOCO to test against public RAX")
def test_robotwin_prepare_cell_against_public_rax():
    rax_src = Path(os.environ["DRILL_TEST_RAX_DEXJOCO"]).resolve()
    with tempfile.TemporaryDirectory(dir="/var/tmp") as td:
        for mode in ("drill", "rax"):
            dest = Path(td) / f"rt-{mode}"
            out = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(RT_DIR / "prepare_cell.py"),
                    "--rax",
                    str(rax_src),
                    "--dest",
                    str(dest),
                    "--task",
                    "handover_block_random",
                    "--mode",
                    mode,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            rec = json.loads(out.stdout)
            assert rec["benchmark"] == "robotwin"
            assert (dest / "rax/services/robotwin/backend.py").is_file()
            if mode == "drill":
                assert (dest / "rax/services/robotwin/shared_budget.py").is_file()
                assert (dest / "rax/agent_skills/control/robotwin/manual-flex/SKILL.md").is_file()
