"""Offline CPU unit tests for RoboDojo Drill runtime, shared budget, frontend/backend gates, and cell prep."""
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
RD_DIR = REPO_ROOT / "benchmarks/robodojo"
RD_RUNTIME = RD_DIR / "drill/manual-flex/template/s1/runtime.py"
RD_SHARED_BUDGET = RD_DIR / "drill/shared_budget.py"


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
        "robot": {"observe": "robodojo_observe", "step": "robodojo_step", "hold": "robodojo_step"},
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
        "def move(robot, world, args, theta):\n    robot.step([[0.0] * 14])\n    return {}\n"
        "def recover(robot, world, args, theta):\n    robot.step([[0.0] * 14])\n    return {}\n"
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


def test_robodojo_advisory_v2_runtime_and_template(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tpl = RD_DIR / "drill/manual-flex/template/s1"
    strat = json.loads((tpl / "strategy.json").read_text())
    assert strat["execution_contract"] == "advisory-v2"
    assert not any("on_fail" in s for s in strat["steps"])

    rt = _load(RD_RUNTIME, "test_rd_runtime")

    def run_prog(name, steps, **strategy):
        root = _toy_program(tmp_path / name, steps, **strategy)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            summary = rt.run(_Ctx(), root)
        events = [json.loads(line[6:]) for line in buf.getvalue().splitlines() if line.startswith("S1LOG ")]
        return summary, events, root

    abcd = [_step("a"), _step("b"), _step("c"), _step("d")]
    s, ev, _ = run_prog("default", abcd)
    assert s["attempted_subgoals"] == ["a_ok", "b_ok", "c_ok", "d_ok"]
    assert s["completed_steps"] == 3
    assert any(e["s1"] == "advisory_check" for e in ev)

    s, _, root = run_prog("retry", [_step("a", search=["P.x"], recover="recover"), _step("b"), _step("c"), _step("d")])
    assert [(x["value"], x["ok"]) for x in s["ladders"]] == [(0.15, False), (0.05, False), (0.2, True)]
    assert json.loads((root / "params.json").read_text())["P.x"]["value"] == 0.1

    s, _, _ = run_prog("abort", [_step("a", on_fail="abort"), _step("b")])
    assert s["attempted_subgoals"] == ["a_ok"]
    s, _, _ = run_prog("stop_v1", abcd, execution_contract="stop-v1")
    assert s["attempted_subgoals"] == ["a_ok"]


def _race_worker_rd(sb_path: str, drill_dir: str, root_str: str, queue):
    # Copy shared_budget next to drill.json in worker's isolated temp path
    sb = _load(Path(drill_dir) / "shared_budget.py", "test_rd_sb_worker")
    try:
        sb.SharedBudget(Path(root_str)).charge(Fraction(1, 4), "race", "e1")
        queue.put(1)
    except sb.Refused:
        queue.put(0)


def test_robodojo_shared_budget_frontend_backend_and_race(tmp_path, monkeypatch):
    svc_pkg = types.ModuleType("services")
    sim_pkg = types.ModuleType("services.simulator")
    io_mod = types.ModuleType("services.simulator.io")

    def reject_unless(cond, msg):
        if not cond:
            raise ValueError(msg)

    io_mod.reject_unless = reject_unless
    monkeypatch.setitem(sys.modules, "services", svc_pkg)
    monkeypatch.setitem(sys.modules, "services.simulator", sim_pkg)
    monkeypatch.setitem(sys.modules, "services.simulator.io", io_mod)

    pkg_dir = tmp_path / "pkg"
    pkg_dir.mkdir()
    (pkg_dir / "drill.json").write_text(json.dumps({"keep_episode_starts": True, "shared_units": 8}))
    sb_copy = pkg_dir / "shared_budget.py"
    sb_copy.write_text(RD_SHARED_BUDGET.read_text())
    sb = _load(sb_copy, "test_rd_shared_budget")

    assert sb.total() == 8
    ws = tmp_path / "ws"
    root = tmp_path / "session"
    root.mkdir()
    _toy_program(ws / "code/s1", [_step("a"), _step("b", rest_after=True), _step("c"), _step("d")])

    def _txt(val):
        return {"content": [{"type": "text", "text": json.dumps(val)}]}

    class _Sim:
        def __init__(self):
            self.episode_id, self.step_id, self.stored = "e1", 0, {"ep100s0"}

    class _Frontend:
        def __init__(self):
            self.workspace = ws
            self.sim = _Sim()
            self.s = types.SimpleNamespace(
                state={"active": {"mode": "interactive", "episode": 1}},
                config=types.SimpleNamespace(root=root, exploration_seeds=tuple(range(100, 108))),
                backend=types.SimpleNamespace(robot=types.SimpleNamespace(sim=self.sim)),
            )

        def native(self, name, args):
            if name == sb.REST and args["op"] == "restore":
                return _txt({"restored": args["name"]})
            return _txt({"ok": True})

    fe = _Frontend()
    sb.native_admission(root, 0)
    sb.native_admission(root, 0)
    assert sb.SharedBudget(root).state()["native_used"] == 1

    # Restore without charge blocks motion
    sb.robot(fe, sb.REST, {"op": "restore", "name": "ep100s0"}, fe.native)
    with pytest.raises(RuntimeError, match="practice state"):
        sb.robot(fe, "robodojo_step", {"actions": [[0.0] * 14]}, fe.native)

    # Charge unlocks motion; practice_end locks again
    sb.robot(fe, sb.REST, {"op": "charge", "steps": 1, "of": 4, "cmd": "seg", "program": "code/s1"}, fe.native)
    sb.robot(fe, "robodojo_step", {"actions": [[0.0] * 14] * 2}, fe.native)
    sb.robot(fe, sb.REST, {"op": "practice_end"}, fe.native)
    with pytest.raises(RuntimeError):
        sb.robot(fe, "robodojo_step", {"actions": [[0.0] * 14]}, fe.native)

    # Backend gate refuses robodojo_rest during rehearsal/formal (reads state.json under backend.config.root)
    (root / "state.json").write_text(json.dumps({"active": {"mode": "rehearsal"}}))
    rehearsal_backend = types.SimpleNamespace(config=types.SimpleNamespace(root=root))
    with pytest.raises(PermissionError):
        sb.backend_gate(rehearsal_backend, sb.REST, {"op": "list"})

    # Consume 6 more natives -> 3/4 unit left; race 6 workers for 1/4 each -> exactly 3 win
    for i in range(1, 7):
        sb.native_admission(root, i)
    assert Fraction(sb.SharedBudget(root).state()["remaining_exact"]) == Fraction(3, 4)

    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    procs = [ctx.Process(target=_race_worker_rd, args=(str(sb_copy), str(pkg_dir), str(root), q)) for _ in range(6)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    assert sum(q.get() for _ in procs) == 3
    assert Fraction(sb.SharedBudget(root).state()["remaining_exact"]) == 0


@pytest.mark.skipif(not os.environ.get("DRILL_TEST_RAX_ROBODOJO"), reason="set DRILL_TEST_RAX_ROBODOJO to test against public RAX")
def test_robodojo_prepare_cell_against_public_rax():
    rax_src = Path(os.environ["DRILL_TEST_RAX_ROBODOJO"]).resolve()
    with tempfile.TemporaryDirectory(dir="/var/tmp") as td:
        for mode in ("drill", "rax"):
            dest = Path(td) / f"rd-{mode}"
            out = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(RD_DIR / "prepare_cell.py"),
                    "--rax",
                    str(rax_src),
                    "--dest",
                    str(dest),
                    "--task",
                    "make_kong",
                    "--mode",
                    mode,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            rec = json.loads(out.stdout)
            assert rec["benchmark"] == "robodojo"
            if mode == "drill":
                assert (dest / "rax/services/robodojo/rest.py").is_file()
                assert (dest / "rax/services/robodojo/shared_budget.py").is_file()
                assert (dest / "rax/agent_skills/control/robodojo/manual-flex/SKILL.md").is_file()
