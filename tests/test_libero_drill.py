"""Offline CPU unit tests for LIBERO-10 backend generation, one-arm advisory-v2 runtime, and shared budget."""
from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types
from fractions import Fraction
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
LB_DIR = REPO_ROOT / "benchmarks/libero"
LB_INSTALL = LB_DIR / "rax_libero/install.py"
LB_TASKS = LB_DIR / "rax_libero/tasks.py"
LB_RUNTIME = LB_DIR / "drill/manual-flex/template/s1/runtime.py"
LB_SHARED_BUDGET = LB_DIR / "drill/shared_budget.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_libero_task_catalog_has_10_official_tasks():
    tasks = _load(LB_TASKS, "test_lb_tasks")
    assert len(tasks.OFFICIAL) == 10
    assert len(tasks.task_names()) == 10
    assert tasks.official("kitchen4_bowl_drawer").startswith("KITCHEN_SCENE4_")
    assert tasks.step_limit("study1_book_caddy") == 520
    with pytest.raises(ValueError):
        tasks.official("unknown_libero_task")


def test_libero_backend_source_generation_is_clean_python():
    installer = _load(LB_INSTALL, "test_lb_install")
    src = installer.backend_source()
    body = src.split("\n", 2)[2]
    assert "class LiberoBackend" in body
    assert "robotwin" not in body.lower()
    ast.parse(src)


def test_libero_template_is_one_arm_advisory_v2(tmp_path):
    tpl = LB_DIR / "drill/manual-flex/template/s1"
    spec = json.loads((tpl / "spec.json").read_text())
    strat = json.loads((tpl / "strategy.json").read_text())
    assert spec["robot"]["step"] == "libero_step"
    assert strat["execution_contract"] == "advisory-v2"
    assert not any("on_fail" in s for s in strat["steps"])

    # Run advisory-v2 runtime with a toy one-arm program
    rt = _load(LB_RUNTIME, "test_lb_runtime")
    assert rt.REST_TOOL == "libero_rest"
    prog = tmp_path / "p1"
    prog.mkdir()
    (prog / "ground.py").write_text("LOCATORS = {'fixed': lambda obs, obj, params: {'center': [0, 0, 0]}}\n")
    (prog / "obs.py").write_text("def decode(reply):\n    return reply\n")
    (prog / "verify.py").write_text(
        "def chk(world, args, theta):\n"
        "    ok = args['name'] != 'fail_me'\n"
        "    return ok, {'ok': ok}\n"
        "CHECKS = {'chk': chk}\n"
    )
    (prog / "primitives.py").write_text("PRIMITIVES = {'m': lambda robot, world, args, theta: (robot.step([[0.0]*8]), {})[1]}\n")
    (prog / "params.json").write_text("{}\n")
    (prog / "spec.json").write_text(
        json.dumps(
            {
                "objects": {"o": {"locator": "fixed"}},
                "subgoals": {
                    "fail_me": {"check": "chk", "args": {"name": "fail_me"}},
                    "ok_next": {"check": "chk", "args": {"name": "ok_next"}},
                },
                "success": ["ok_next"],
                "robot": {"observe": "libero_observe", "step": "libero_step", "hold": "libero_hold"},
            }
        )
    )
    (prog / "strategy.json").write_text(
        json.dumps(
            {
                "execution_contract": "advisory-v2",
                "steps": [
                    {"id": "s1", "primitive": "m", "subgoal": "fail_me"},
                    {"id": "s2", "primitive": "m", "subgoal": "ok_next"},
                ],
            }
        )
    )

    class _Ctx:
        def call(self, name, **args):
            return {}

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        summary = rt.run(_Ctx(), prog)
    assert summary["attempted_subgoals"] == ["fail_me", "ok_next"]
    assert summary["completed_steps"] == 1


def test_libero_shared_budget_basic(tmp_path, monkeypatch):
    svc_pkg = types.ModuleType("services")
    lb_pkg = types.ModuleType("services.libero")
    tasks_mod = types.ModuleType("services.libero.tasks")
    tasks_mod.protocol = lambda: {"real_mode": True, "shared_units": 8}
    monkeypatch.setitem(sys.modules, "services", svc_pkg)
    monkeypatch.setitem(sys.modules, "services.libero", lb_pkg)
    monkeypatch.setitem(sys.modules, "services.libero.tasks", tasks_mod)

    sb = _load(LB_SHARED_BUDGET, "services.libero.shared_budget")
    assert sb.REST == "libero_rest"
    budget = sb.SharedBudget(tmp_path)
    sb.native_admission(tmp_path, 0)
    budget.charge(Fraction(1, 2), "trial", "e1")
    assert Fraction(budget.state()["remaining_exact"]) == Fraction(13, 2)


@pytest.mark.skipif(not os.environ.get("DRILL_TEST_RAX_DEXJOCO"), reason="set DRILL_TEST_RAX_DEXJOCO to test against public RAX")
def test_libero_prepare_cell_against_public_rax():
    rax_src = Path(os.environ["DRILL_TEST_RAX_DEXJOCO"]).resolve()
    with tempfile.TemporaryDirectory(dir="/var/tmp") as td:
        for mode in ("drill", "rax"):
            dest = Path(td) / f"lb-{mode}"
            out = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(LB_DIR / "prepare_cell.py"),
                    "--rax",
                    str(rax_src),
                    "--dest",
                    str(dest),
                    "--task",
                    "kitchen4_bowl_drawer",
                    "--mode",
                    mode,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            rec = json.loads(out.stdout)
            assert rec["benchmark"] == "libero"
            assert (dest / "rax/services/libero/backend.py").is_file()
            if mode == "drill":
                assert (dest / "rax/services/libero/shared_budget.py").is_file()
                assert (dest / "rax/agent_skills/control/libero/manual-flex/SKILL.md").is_file()
