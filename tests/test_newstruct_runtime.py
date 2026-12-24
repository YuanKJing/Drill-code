"""Offline CPU unit tests for DexJoCo's 5-block newstruct runtime (`harness-src/imprint/newstruct/runtime.py`)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
IMPRINT_SRC = REPO_ROOT / "harness-src/imprint"
if str(IMPRINT_SRC) not in sys.path:
    sys.path.insert(0, str(IMPRINT_SRC))

from newstruct.runtime import Params, Program, run, segments  # noqa: E402


class _FakeRobot:
    """Minimal robot stub satisfying newstruct.runtime.run without MuJoCo."""

    def __init__(self, cap: int = 200):
        self.cap = cap
        self.steps = 0
        self.cmd = None
        self.ended = False
        self.complete = False
        self.calls: list[str] = []

    @property
    def remaining(self) -> int:
        return max(0, self.cap - self.steps)

    def begin(self):
        self.cmd = np.zeros(44, dtype=float)

    def state(self):
        return np.zeros(46, dtype=float)

    def world(self):
        return {"obj": [0.0, 0.0, 0.0]}

    def step(self, rows):
        self.steps += len(rows)
        self.calls.append(f"step:{len(rows)}")

    def hold(self, n):
        self.steps += int(n)
        self.calls.append(f"hold:{int(n)}")


def _make_program(root: Path, *, execution_contract: str | None = None, phases=None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    spec = {
        "task": "toy_task",
        "objects": ["obj"],
        "phases": phases
        if phases is not None
        else [
            {"name": "p1", "primitive": "act", "args": {"need": 0.2}, "check": "c1", "hard": False, "search": ["x"], "retries": 0},
            {"name": "p2", "primitive": "act", "args": {"need": 0.1}, "check": "c2", "rest": True, "retries": 0},
            {"name": "p3", "primitive": "act", "args": {"need": 0.1}, "check": "c2", "retries": 0},
        ],
        "success": "c2",
    }
    if execution_contract:
        spec["execution_contract"] = execution_contract
    (root / "spec.json").write_text(json.dumps(spec, indent=2))
    (root / "params.json").write_text(
        json.dumps(
            {
                "x": {"value": 0.1, "std": 0.1, "range": [0.0, 1.0], "source": "hand"},
                "y": {"value": 0.5, "std": 0.1, "range": [0.0, 1.0], "source": "hand"},
            },
            indent=2,
        )
    )
    (root / "ground.py").write_text("def locate(robot):\n    return {'obj': [0.0, 0.0, 0.0]}\n")
    (root / "primitives.py").write_text(
        "def act(robot, world, args, P):\n"
        "    robot.step([[0.0] * 44])\n"
        "    return {'x': P['x']}\n"
        "PRIMITIVES = {'act': act}\n"
    )
    (root / "verify.py").write_text(
        "def c1(world, state, args, P):\n"
        "    ok = P['x'] >= args.get('need', 0.2)\n"
        "    return ok, {'x': P['x']}\n"
        "def c2(world, state, args, P):\n"
        "    return True, {'ok': True}\n"
        "CHECKS = {'c1': c1, 'c2': c2}\n"
    )
    return root


def test_params_override_delta_and_clipping():
    table = {"a": {"value": 0.5, "range": [0.0, 1.0]}, "v": {"value": [0.1, 0.9], "range": [0.0, 1.0]}}
    p = Params(table, over={"a": 0.8}, delta={"a": 0.5, "v": [0.2, 0.5]})
    assert p["a"] == 1.0  # clipped to upper bound
    assert np.allclose(p["v"], [0.3, 1.0])
    assert "a" in p and "missing" not in p
    assert p.get("missing", 42) == 42


def test_segments_split_at_rest_boundaries(tmp_path):
    prog = Program(_make_program(tmp_path / "prog"))
    segs = segments(prog)
    assert segs == [(0, 1, "p1"), (1, 3, "p2")]


def test_run_legacy_stops_on_failed_check_and_override_passes(tmp_path):
    prog = Program(_make_program(tmp_path / "prog"))
    robot = _FakeRobot()
    sink = []
    res = run(prog, robot, sink=sink)
    assert res["first_failure"] == "p1"
    assert len(res["phases"]) == 1

    robot2 = _FakeRobot()
    sink2 = []
    res2 = run(prog, robot2, P=prog.P(over={"x": 0.3}), sink=sink2)
    assert res2["first_failure"] is None
    assert len(res2["phases"]) == 3
    assert res2["success"] is True


def test_run_advisory_v2_continues_past_failed_check(tmp_path):
    prog = Program(_make_program(tmp_path / "prog_adv", execution_contract="advisory-v2"))
    robot = _FakeRobot()
    sink = []
    res = run(prog, robot, sink=sink)
    assert res["first_failure"] == "p1"
    assert len(res["phases"]) == 3
    assert any(ev.get("event") == "advisory_check" for ev in sink)
