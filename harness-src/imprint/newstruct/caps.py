"""The episode step cap, per task (harness side; never shipped in a skill).

The official cap is 1500 control steps, and ``robot.py`` (``STEP_CAP``) and ``runtime.py`` (``out["steps"] = 1500 -
robot.remaining``) say so in code that every skill and bundle ships; those two files stay byte for byte what the old
tasks' skills were built from. A task variant with a longer episode (``bimanual_hanoi3_wide`` /
``bimanual_hanoi4_wide`` / ``bimanual_hanoi7_wide``: ``EPISODE_CAP`` + ``TOLD_CAP`` in harness/hanoi_wide/wide_layouts.py, the one table both the
RAX checkout and this harness read) gets its cap here:

- ``step_cap(task)``: the cap of a task; 1500 for every task without a longer one.
- ``SimRobot.remaining`` is the cap of its Sim (``Sim.step_cap``) minus the steps so far, instead of the module
  constant minus the steps.
- ``runtime.run`` reports ``steps`` as the cap of its robot minus ``remaining`` (``episode_cap``: the Sim's cap for a
  SimRobot, the step limit RAX's replies carry for a deployed robot, else 1500).

Both changes are made in place on the imported objects when this module is imported (``sim.py`` imports it, so every
process that simulates has them) and change no value for a 1500-step task. Each checks the exact source text it
replaces (cap_lines.py) and fails loudly when ``robot.py`` / ``runtime.py`` no longer hold it. A skill built for a
task with a longer cap ships copies of the two files with the same lines rewritten (harness/newstruct/build_skill.py).
"""
from __future__ import annotations

import __future__ as _future
import importlib.util
import inspect
from pathlib import Path

from . import robot as _robot
from . import runtime as _runtime
from .cap_lines import OFFICIAL_CAP, SHIPPED

WIDE = Path(__file__).resolve().parents[1] / "harness/hanoi_wide/wide_layouts.py"


def _load_wide():
    spec = importlib.util.spec_from_file_location("newstruct_wide_layouts", WIDE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wide = _load_wide()


def step_cap(task: str) -> int:
    """Control steps after which an episode of ``task`` ends."""
    if task == "bimanual_block_stack6":
        spec = importlib.util.spec_from_file_location("block_stack_cap", Path(__file__).resolve().parents[1] / "harness/block_stack/task.py")
        config = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(config)
        return config.STEP_CAP
    if task == "bimanual_microwave_cook":
        return 1100
    return int(wide.step_limit(task, OFFICIAL_CAP))


def episode_cap(robot) -> int:
    """The step cap of the episode ``robot`` is in (module docstring)."""
    sim = getattr(robot, "sim", None)
    if sim is not None:
        return int(getattr(sim, "step_cap", OFFICIAL_CAP))
    limit = getattr(getattr(robot, "rax", robot), "step_limit", None)
    return int(limit) if limit else OFFICIAL_CAP


def _install():
    assert _robot.STEP_CAP == OFFICIAL_CAP and Path(_robot.__file__).read_text().count(SHIPPED["robot.py"][0]) == 1, \
        "newstruct/robot.py no longer holds the official cap as cap_lines.py expects"
    _robot.SimRobot.remaining = property(lambda self: episode_cap(self) - self.sim.steps)
    run = _runtime.run
    if getattr(run, "_per_task_cap", False):
        return
    lines, first = inspect.getsourcelines(run)
    old = SHIPPED["runtime.py"][0]
    assert lines.count(old) == 1, "newstruct/runtime.py no longer computes steps as cap_lines.py expects"
    new = "".join(lines).replace(old, '    out["steps"] = _episode_cap(robot) - robot.remaining\n')
    scope = {}
    exec(compile("\n" * (first - 1) + new, _runtime.__file__, "exec", flags=_future.annotations.compiler_flag,
                 dont_inherit=True), vars(_runtime), scope)
    assert scope["run"].__code__.co_freevars == run.__code__.co_freevars == ()
    _runtime._episode_cap = episode_cap
    run.__code__ = scope["run"].__code__
    run._per_task_cap = True


_install()
