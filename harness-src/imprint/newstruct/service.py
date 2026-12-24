"""The inner loop as a service outside the agent's sandbox (DESIGN.md M4).

The learning agent's sandbox cannot run the simulator (the DexJoCo sources and models are, and must stay, unreadable
to it). This server runs next to a RAX session, listens on a unix socket inside the agent workspace, and executes
the inner-loop commands on programs in that workspace, under guard.py (the program's code may touch its workspace
and numpy/scipy only, and sees the robot through runtime.robot_view). It returns JSON only (outcomes, check evidence, costs, NSLOG
lines); it never returns simulator files. Every request and its sim rollouts are appended to an operator ledger
outside the workspace (``--ledger``), so the cost of the inner loop is counted.

    python -m newstruct.service --workspace WS --task TASK --ledger LEDGER.jsonl [--workers 8] [--rollout-budget N]

``--rollout-budget N``: at most N simulated episodes for the whole session (RolloutBudget below); every reply then
carries ``"budget": {"total", "used", "remaining"}``.
``--practice``: segment practice (practice.py, PRACTICE.md): the requests stage / trial / ledger below, and whole
episodes (run, batch, deploy) feed the practice ledger. ``--step-budget N`` (implies --practice): at most N simulated
control steps for the whole session (StepBudget below); every reply then carries ``"budget": {"total_steps",
"used_steps", "remaining_steps", "restores", "resets"}`` and its own ``charged_steps``, ``restores``, ``resets``.
``--unit-budget U`` (real mode only; exclusive with --step-budget and --rollout-budget): at most U whole-episode rollout
units (UnitBudget below, units.py): a whole run 1, a rollout of a part of the program its share of the phases; steps,
operator, observation and label charges are recorded, not budgeted; every reply carries ``units``, ``units_used``,
``units_left``. ``--step-cap-total N`` (with it only): an optional safety cap in control steps, default none.
``--restore-cost-steps K`` (default 0): K steps charged per state restore and per whole-episode reset.
``--state-capacity`` (default 300): stored states kept. Without these options every request behaves as before.

Requests (one JSON object per line; the client is ``harness/newstruct/tools/ns.py``):
    {"cmd": "ping"}                                       # no simulator
    {"cmd": "info"}                                       # world keys, layout keys and examples, state/row layout
    {"cmd": "run",    "program": "code/ns", "layout": {...} | null, "library": "code/ns/library.json" | null}
    {"cmd": "solve",  "program": "code/ns", "draw": 32, "narrow": false, "seed": 0, "search": true, "out": "output/x.json"}
    {"cmd": "sens",   "program": "code/ns", "draw": 8, "seed": 0}
    {"cmd": "batch",  "programs": ["code/ns", ...], "variants": [{}, {"name": value}, ...],
                      "layouts": [...] | "layouts_file": "output/lays.json" | "draw": 40, "seed": 0, "narrow": false,
                      "library": ..., "log": false, "out": "output/b.json"}         # plain episodes in parallel
    {"cmd": "batch",  "jobs": [{"program", "layout", "params", "library"}, ...] | "output/jobs.json", "out": ...}
    {"cmd": "library","results": "output/x.json", "out": "code/ns/library.json"}
    {"cmd": "deploy", "program": "code/ns", "library": ..., "draws": 4, "seed": 0}   # cameras + the program's own G
    {"cmd": "stage",  "program": "code/ns", "upto": "<rest boundary>", "layout": {...} | null, "seed": 0}   # --practice
    {"cmd": "trial",  "program": "code/ns", "state": "<id>", "through": "segment" | "<phase>" | "end",
                      "params": {...} | null, "variants": [{...}, ...], "repeat": 1, "store": true}        # --practice
    {"cmd": "ledger", "program": "code/ns"}                                                              # --practice
    {"cmd": "tune",   "program": "code/ns", "steps": 30000, "segments": [...] | null, "only": [...] | null, "seed": 0,
                      "draw": 16 | "layouts": [...] | "layouts_file": ..., "allocation": "thompson" | "uniform",
                      "search": true, "mode": "segment" | "whole", "apply": true,
                      "out": "output/tune.json"}                                        # --practice (autotune.py)
Layouts are drawn by the agent's own seeds from the task's training ranges; formal layouts are never used.
Each connection is served in its own thread: the in-process simulator (run, info, sens) is used by one request
at a time (stage and trial use it too); deploy episodes run in a child process, one deploy request at a time;
solve/batch run on one persistent worker pool (released after --pool-idle s unused), a concurrent one on fresh workers. A client
that disconnects early never stops the service.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import socket
import threading
import time
import traceback
from fractions import Fraction
from pathlib import Path

import numpy as np


class BudgetRefused(Exception):
    pass


class RolloutBudget:
    """At most ``total`` simulated episodes for the whole session (``--rollout-budget``).

    An episode is one plain rollout: ``run`` 1, ``batch`` one per job, ``deploy`` one per draw (1 with a layout),
    ``solve`` without search one per layout. ``solve`` with search and ``sens`` are refused (their rollouts are many
    partial episodes per layout). Before a request runs, its upper bound is reserved; a request whose bound exceeds
    what is left is refused and costs nothing; when it ends, what it used is charged (``charged`` in its ledger line)
    and the reservation released. ``used`` is read back from the ledger at startup (``charged``, else ``rollouts``
    for a line written without a budget), so a restarted service keeps the count. A request in progress when the
    service is killed is not in the ledger and is not counted."""

    def __init__(self, total, ledger: Path):
        self.total = int(total)
        if self.total < 0:
            raise ValueError("rollout budget must be >= 0")
        self.lock = threading.Lock()
        self.reserved = 0
        self.used = 0
        if ledger.exists():
            for line in ledger.read_text().splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                n = d.get("charged") if "charged" in d else d.get("rollouts")
                self.used += int(n) if isinstance(n, (int, float)) and n > 0 else 0

    def state(self) -> dict:
        with self.lock:
            out = {"total": self.total, "used": self.used, "remaining": self.total - self.used - self.reserved}
            if self.reserved:
                out["reserved"] = self.reserved  # held by requests in progress
            return out

    def reserve(self, n: int, cmd: str):
        with self.lock:
            left = self.total - self.used - self.reserved
            if n > left:
                busy = f", {self.reserved} more held by requests in progress" if self.reserved else ""
                raise BudgetRefused(f"refused, nothing was run or charged: this {cmd} needs up to {n} simulated "
                                    f"episodes; used {self.used} of {self.total}{busy}, {max(left, 0)} left")
            self.reserved += n

    def settle(self, reserved: int, charged: int):
        with self.lock:
            self.reserved -= reserved
            self.used += charged


class StepBudget:
    """At most ``total`` simulated control steps for the whole session (``--step-budget``).

    Every request is charged the control steps it simulated: a whole episode what it ran (not the 1500-step cap),
    ``stage`` and ``trial`` their steps, plus ``--restore-cost-steps`` per state restore and per whole-episode reset
    (0 by default: restores are free but counted). Before a request runs, its upper bound is reserved (1500 steps per
    episode it can start; a trial run: what is left of the episode from its state); a request whose bound exceeds
    what is left is refused and costs nothing. ``solve`` with search and ``sens`` are refused, as under the rollout
    budget. ``used``, ``restores`` and ``resets`` are read back from the ledger at startup (``charged_steps``,
    ``restores``, ``resets`` of its lines), so a restarted service keeps the count; a request in progress when the
    service is killed is not in the ledger and is not counted."""

    def __init__(self, total, ledger: Path):
        self.total = None if total is None else int(total)  # None: no cap, the steps are only recorded (--unit-budget)
        if self.total is not None and self.total < 0:
            raise ValueError("step budget must be >= 0")
        self.lock = threading.Lock()
        self.reserved = self.used = self.restores = self.resets = 0
        if ledger.exists():
            for line in ledger.read_text().splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                count = lambda k: int(d[k]) if isinstance(d.get(k), (int, float)) and d[k] > 0 else 0
                self.used += count("charged_steps")
                self.restores += count("restores")
                self.resets += count("resets")

    def state(self) -> dict:
        with self.lock:
            out = {"total_steps": self.total, "used_steps": self.used,
                   "remaining_steps": None if self.total is None else self.total - self.used - self.reserved,
                   "restores": self.restores, "resets": self.resets}
            if self.reserved:
                out["reserved_steps"] = self.reserved  # held by requests in progress
            return out

    def reserve(self, n: int, cmd: str):
        with self.lock:
            if self.total is None:
                return
            left = self.total - self.used - self.reserved
            if n > left:
                busy = f", {self.reserved} more held by requests in progress" if self.reserved else ""
                raise BudgetRefused(f"refused, nothing was run or charged: this {cmd} needs up to {n} control "
                                    f"steps; used {self.used} of {self.total}{busy}, {max(left, 0)} left")
            self.reserved += n

    def settle(self, reserved: int, charged: int, restores: int = 0, resets: int = 0):
        with self.lock:
            self.reserved -= 0 if self.total is None else reserved
            self.used += charged
            self.restores += restores
            self.resets += resets


class UnitBudget:
    """At most ``total`` whole-episode rollout units for the whole session (``--unit-budget``; real mode; units.py).

    A whole run (``run``, an episode of ``batch`` or ``deploy``, a labelled run-through) is 1 unit; a rollout of a part of
    the program (``stage``, ``trial``, a ``tune`` sample) is (stop - start) / N units; resets, operator time,
    observations and labels are not part of it (they are recorded in control steps, StepBudget). Before a request runs
    its upper bound in units is reserved; a request whose bound exceeds what is left is refused and costs nothing; when
    it ends, what it used is charged and the reservation released. The arithmetic is exact (Fractions). ``used`` is read
    back from the ledger at startup (the ``units`` of its lines), so a restarted service keeps the count; a request in
    progress when the service is killed is not in the ledger and is not counted."""

    def __init__(self, total, ledger: Path):
        from .units import from_ledger, parse_units
        self.total = parse_units(total)
        from .discovery_gate import enabled
        self.discovery_root = ledger.parent if enabled(ledger.parent) else None
        self.lock = threading.Lock()
        self.reserved = self.used = Fraction(0)
        if ledger.exists():
            for line in ledger.read_text().splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                self.used += from_ledger(d.get("units"))

    def effective_total(self) -> Fraction:
        if self.discovery_root is not None:
            from .discovery_gate import LIMIT, success_evidence
            if not success_evidence(self.discovery_root):
                return min(self.total, Fraction(LIMIT))
        return self.total

    def left(self) -> Fraction:
        with self.lock:
            return self.effective_total() - self.used - self.reserved

    def state(self) -> dict:
        from .units import num
        with self.lock:
            out = {"total_units": num(self.total), "used_units": num(self.used),
                   "remaining_units": num(self.effective_total() - self.used - self.reserved)}
            if self.discovery_root is not None:
                out["currently_available_total_units"] = num(self.effective_total())
                out["discovery_limit_units"] = 12
            if self.reserved:
                out["reserved_units"] = num(self.reserved)  # held by requests in progress
            return out

    def reserve(self, n: Fraction, cmd: str):
        from .units import num
        with self.lock:
            left = self.effective_total() - self.used - self.reserved
            if n > left:
                busy = f", {num(self.reserved)} more held by requests in progress" if self.reserved else ""
                raise BudgetRefused(f"refused, nothing was run or charged: this {cmd} needs up to {num(n)} rollout "
                                    f"units; used {num(self.used)} of {num(self.total)}{busy}, {num(max(left, 0))} currently available; "
                                    "any configured pre-success ceiling remains active until a connected success is recorded")
            self.reserved += n

    def settle(self, reserved: Fraction, charged: Fraction):
        with self.lock:
            self.reserved -= reserved
            self.used += charged


class Service:
    def __init__(self, workspace, task, ledger, workers, persistent=True, pool_idle=600, rollout_budget=None,
                 step_budget=None, restore_cost_steps=0, practice=False, state_capacity=300, real_mode=None,
                 unit_budget=None, step_cap_total=None):
        self.ws, self.task, self.ledger, self.workers = Path(workspace).resolve(), task, Path(ledger), workers
        from .caps import step_cap
        self.step_cap = step_cap(task)  # the task's episode cap in control steps (1500 unless the task has its own)
        self.rollouts = None if rollout_budget is None else RolloutBudget(rollout_budget, self.ledger)
        self.budget = None
        limit = os.environ.get('NEWSTRUCT_TRIAL_LIMIT')
        if limit:
            from .budget import Budget
            self.budget = Budget(self.ledger.with_name('trial_budget.json'), int(limit))
        # Segment practice (practice.py): None = off, and every request is handled exactly as before.
        self.steps, self.practice, self.real, self.units = None, None, None, None
        if unit_budget is not None:
            if real_mode is None:
                raise ValueError("--unit-budget is for real mode only (--real-mode)")
            if step_budget is not None or rollout_budget is not None:
                raise ValueError("--unit-budget cannot be combined with --step-budget or --rollout-budget")
        elif step_cap_total is not None:
            raise ValueError("--step-cap-total is the safety cap of a --unit-budget session")
        if real_mode is not None and step_budget is None and unit_budget is None:
            raise ValueError("--real-mode needs --step-budget (every charge is in control steps) or --unit-budget")
        if practice or step_budget is not None or unit_budget is not None:
            if self.rollouts is not None or self.budget:
                raise ValueError("--practice / --step-budget (control steps) cannot be combined with "
                                 "--rollout-budget or NEWSTRUCT_TRIAL_LIMIT (episodes)")
            from .practice import Practice
            self.practice = Practice(state_capacity, restore_cost_steps, step_cap=self.step_cap)
            from .autotune import Tuner
            self.tuner = Tuner(self.practice)  # the tune request (autotune.py)
            self.steps = None if step_budget is None else StepBudget(step_budget, self.ledger)
            if unit_budget is not None:  # the steps are recorded (and optionally capped); the budget is in units
                from .shared_budget import MARKER, PracticeBudget
                self.units = (PracticeBudget(self.ledger) if (self.ledger.parent / MARKER).is_file()
                              else UnitBudget(unit_budget, self.ledger))
                if (self.ledger.parent / MARKER).is_file():
                    os.environ["NEWSTRUCT_EXECUTION_CONTRACT"] = "advisory-v2"
                self.steps = StepBudget(step_cap_total, self.ledger)
            if real_mode is not None:  # Drill v2 (realmode.py): every request is answered there
                from .realmode import RealMode
                self.real = RealMode(self, **real_mode)
        self.sim = None
        self.sim_lock, self.deploy_lock, self.ledger_lock = threading.Lock(), threading.Lock(), threading.Lock()
        # Pooled requests (solve, batch): one persistent worker pool (search.Pool: no per-request spawn, import and Sim
        # build), released after ``pool_idle`` s unused; a request that arrives while it is busy runs on fresh workers
        # (the per-request path, identical results), at most one such at a time. persistent=False: always fresh.
        self.persistent, self.pool_idle = persistent, pool_idle
        self.pool, self.pool_used = None, time.time()
        self.pool_lock, self.spawn_slot = threading.Lock(), threading.BoundedSemaphore(1)
        if persistent and pool_idle:
            threading.Thread(target=self._reap, daemon=True).start()

    def _reap(self):
        while True:
            time.sleep(30)
            if self.pool is None or time.time() - self.pool_used < self.pool_idle:
                continue
            if self.pool_lock.acquire(blocking=False):
                try:
                    if self.pool is not None and time.time() - self.pool_used >= self.pool_idle:
                        self.pool.close()
                        self.pool = None
                finally:
                    self.pool_lock.release()

    def _pooled(self, cmd, req, jobs=None):
        if cmd == "solve":
            run = self._solve
        else:
            def run(r, pool):
                return self._batch(r, pool, jobs)
        if self.persistent and self.pool_lock.acquire(blocking=False):
            try:
                if self.pool is None:
                    from .search import Pool
                    self.pool = Pool(self.task, self.workers, guard=str(self.ws))
                return run(req, self.pool)
            finally:
                self.pool_used = time.time()
                self.pool_lock.release()
        with self.spawn_slot:
            return run(req, None)

    def path(self, rel, must_exist=True):
        p = (self.ws / rel).resolve()
        if self.ws not in p.parents and p != self.ws:
            raise ValueError(f"{rel}: outside the workspace")
        if must_exist and not p.exists():
            raise FileNotFoundError(rel)
        return p

    def _sim(self):
        if self.sim is None:
            from .sim import Sim
            self.sim = Sim(self.task)
        return self.sim

    def _layouts(self, req):
        rng = np.random.default_rng(int(req.get("seed", 0)) + 1_000_003)  # never the formal seeds
        with self.sim_lock:
            sim = self._sim()
            return [sim.draw_layout(rng, wide_range=not req.get("narrow")) for _ in range(int(req.get("draw", 8)))]

    def handle(self, req) -> dict:
        if self.practice is not None:
            return self._handle_practice(req)
        if self.budget:
            from .budget import trial_count
            state = self.budget.reserve(trial_count(self, req))
            return {**self._handle(req), 'budget': state}
        if self.rollouts is None:
            return self._handle(req)
        # Rollout budget: bound (and validate) first; a refused or invalid request runs nothing and costs nothing.
        cmd = req.get("cmd")
        need, jobs = self._bound(req)
        self.rollouts.reserve(need, cmd)
        charged = need  # an admitted request that fails is charged its bound (its episodes may have run) ...
        try:
            resp = self._handle(req, jobs)
            charged = self._episodes(cmd, resp)
            resp["charged"] = charged
            return resp
        except BaseException as e:
            charged = min(need, int(getattr(e, "ns_charged", need)))  # ... unless it says how many ran
            e.ns_charged = charged
            raise
        finally:
            self.rollouts.settle(need, charged)

    def _handle_practice(self, req) -> dict:
        """Practice mode: validate and bound first (a refused or invalid request runs nothing and costs nothing), run,
        then charge the control steps the request used (its ``_use``: steps, restores, resets)."""
        cmd = req.get("cmd")
        unit_need = Fraction(0)
        if self.units is not None:  # --unit-budget: the upper bound in units is what admits a request
            need, unit_need = self.real.bounds(req)
            jobs = None
            self.units.reserve(unit_need, cmd)
        else:
            need, jobs = self._step_bound(req)
        try:
            if self.steps is not None:
                self.steps.reserve(need, cmd)  # a --step-cap-total (the safety cap), else only recorded
        except BaseException:
            if self.units is not None:
                self.units.settle(unit_need, Fraction(0))
            raise
        charged, use, unit_charged = need, {}, unit_need
        try:
            resp = self._handle(req, jobs)
            use = resp.pop("_use", None) or {}
            charged = self._step_cost(use)
            unit_charged = Fraction(use.get("units", 0))
            if self.steps is not None:
                resp.update(charged_steps=charged, restores=use.get("restores", 0), resets=use.get("resets", 0))
            if self.units is not None:
                from .units import num
                resp["units"] = num(unit_charged)
            return resp
        except BaseException as e:
            if hasattr(e, "ns_use"):  # it says what ran before it failed; otherwise the bound is charged
                use = e.ns_use
                charged = min(need, self._step_cost(use))
                unit_charged = min(unit_need, Fraction(use.get("units", 0)))
            e.ns_charged_steps, e.ns_use, e.ns_units = charged, use, unit_charged
            raise
        finally:
            if self.steps is not None:
                self.steps.settle(need, charged, use.get("restores", 0), use.get("resets", 0))
            if self.units is not None:
                self.units.settle(unit_need, unit_charged)

    def _step_cost(self, use) -> int:
        k = self.practice.restore_cost
        if self.real is not None:  # real mode: the operator's and the observations' charges replace the restore cost
            return sum(int(use.get(key, 0)) for key in ("steps", "label_steps", "operator_steps", "observe_steps"))
        return (int(use.get("steps", 0)) + k * (int(use.get("restores", 0)) + int(use.get("resets", 0)))
                + int(use.get("label_steps", 0)))  # tune: the fixed cost of each labelled run-through (autolabel.py)

    def _step_bound(self, req):
        """(upper bound of the control steps ``req`` can be charged, prepared batch jobs or None); validation as
        ``_bound``. Without a step budget only the practice requests are validated here."""
        cmd = req.get("cmd")
        if self.real is not None:
            return self.real.bound(req), None
        if cmd in ("stage", "trial", "ledger"):
            self._check_program(req["program"])
            return self.practice.bound(cmd, self.path(req["program"]), self._rel(req["program"]), req), None
        if cmd == "tune":  # its own allowance, never more than what is left of the step budget
            from .practice import View
            self._check_program(req["program"])
            if req.get("allowance_units") is not None:
                raise ValueError("tune: allowance_units is for a real-mode session with --unit-budget")
            self.tuner.options(View(self.path(req["program"]), self._rel(req["program"])), req)
            self.path(req.get("out") or "output/tune.json", must_exist=False)
            if req.get("layouts_file"):
                self.path(req["layouts_file"])
            need = int(req["steps"])
            if self.steps is not None:
                need = max(0, min(need, self.steps.state()["remaining_steps"]))
            return need, {"tune_limit": need}
        if self.steps is None:
            return 0, None
        if cmd == "sens":
            raise BudgetRefused("sens is not available under a step budget (it runs layouts x samples x phases "
                                "partial episodes); compare parameter values with trial --variants from one state")
        if cmd == "solve" and req.get("search", True):
            raise BudgetRefused("solve with search is not available under a step budget (the search runs many "
                                "episodes per layout); use trial --variants, solve --no-search or batch")
        n, jobs = self._bound(req)
        return n * (self.step_cap + self.practice.restore_cost), jobs

    def _rel(self, rel) -> str:
        """A program's workspace path in one spelling (the practice ledger's key)."""
        return self.path(rel).relative_to(self.ws).as_posix()

    @staticmethod
    def _episodes(cmd, resp) -> int:
        """Simulated episodes a finished request used (budget units)."""
        if cmd == "run":
            return 1
        if cmd == "solve":
            return int(resp.get("layouts", 0))
        if cmd in ("batch", "deploy"):
            return int(resp.get("rollouts", 0))
        return 0

    def _check_program(self, rel) -> dict:
        """A program's files, checked without running any of its code: spec.json and params.json parse, every block
        file compiles. Returns its params table. (Errors that only show when a block runs come back from the
        episode and are charged.)"""
        root = self.path(rel)
        json.loads((root / "spec.json").read_text())
        params = json.loads((root / "params.json").read_text())
        for name in ("ground", "verify", "primitives", "costs"):
            f = root / f"{name}.py"
            if f.exists():
                compile(f.read_text(), str(f), "exec")
        return params

    def _bound(self, req):
        """(upper bound of the simulated episodes ``req`` can use, prepared batch jobs or None). Raises for a request
        the budget does not allow and for errors found before any simulation (missing files, a program that does not
        load, unknown parameters)."""
        cmd = req.get("cmd")
        if cmd in ("ping", "info", "library") or cmd not in ("run", "batch", "deploy", "solve", "sens"):
            return 0, None
        if cmd == "sens":
            raise BudgetRefused("sens is not available under a rollout budget (it runs layouts x samples x phases "
                                "partial episodes); compare parameter values with batch --variants on shared layouts")
        if cmd == "solve" and req.get("search", True):
            raise BudgetRefused("solve with search is not available under a rollout budget (the search runs many "
                                "episodes per layout); use solve --no-search (one episode per layout) or batch")
        if req.get("library"):
            self.path(req["library"])
        if cmd == "batch":
            jobs = self._batch_jobs(req)
            params = {}
            for j in jobs:
                if j["program"] not in params:
                    params[j["program"]] = self._check_program(j["program"])
                unknown = sorted(set(j.get("params") or {}) - set(params[j["program"]]))
                if unknown:
                    raise KeyError(f"params not in {j['key'][0]}/params.json: {unknown}")
                if j.get("library"):
                    self.path(j["library"])
            return len(jobs), jobs
        self._check_program(req["program"])
        if cmd == "run":
            return 1, None
        if cmd == "deploy":
            n = 1 if req.get("layout") else int(req.get("draws", 4))
        else:  # solve without search
            n = int(req.get("draw", 8))
        if n < 0:
            raise ValueError(f"{cmd}: a negative number of layouts")
        return n, None

    def _handle(self, req, jobs=None) -> dict:
        cmd = req.get("cmd")
        if self.real is not None:
            return self.real.command(req)
        if cmd == "ping":  # no simulator: is the service up, and for which task
            return {"ok": True, "task": self.task, "rollouts": 0,
                    **({"practice": True} if self.practice is not None else {})}
        if self.practice is not None and cmd in ("stage", "trial"):
            root, rel = self.path(req["program"]), self._rel(req["program"])
            with self.sim_lock:
                return self.practice.command(cmd, self._sim(), root, rel, req)
        if self.practice is not None and cmd == "ledger":
            reply = self.practice.report(self.path(req["program"]), self._rel(req["program"]))
            tuned = self.tuner.summary(self.path(req["program"]), self._rel(req["program"]))
            if tuned:  # only for a program that tune has run on
                reply["tune"] = tuned
            return reply
        if self.practice is not None and cmd == "tune":
            return self._tune(req, jobs["tune_limit"])
        if cmd in ("solve", "batch"):
            return self._pooled(cmd, req, jobs)
        if cmd == "deploy":
            with self.deploy_lock:
                return self._deploy(req)
        if cmd in ("info", "run", "sens"):
            with self.sim_lock:
                return self._in_process(cmd, req)
        if cmd == "library":
            from .library import Library
            res = json.loads(self.path(req["results"]).read_text())
            lib = Library.build(res)
            lib.save(self.path(req["out"], must_exist=False))
            return {"entries": len(lib.entries), "from": len(res), "rollouts": 0}
        raise ValueError(f"unknown cmd {cmd!r}")

    def _tune(self, req, limit) -> dict:
        """The automatic inner loop (autotune.py): at most ``limit`` charged control steps."""
        from .autotune import DRAW
        root, rel = self.path(req["program"]), self._rel(req["program"])
        try:
            if req.get("layouts_file"):
                lays = json.loads(self.path(req["layouts_file"]).read_text())
            else:
                lays = req.get("layouts") or self._layouts({"seed": req.get("layout_seed", req.get("seed", 0)),
                                                            "draw": req.get("draw", DRAW), "narrow": req.get("narrow")})
            if type(lays) is not list or not lays or not all(type(lay) is dict for lay in lays):
                raise ValueError("tune: layouts is a non-empty list of layout objects")
        except Exception as e:
            e.ns_use = {}  # nothing has run
            raise
        out = req.get("out") or "output/tune.json"
        with self.sim_lock:
            reply = self.tuner.command(self._sim(), root, rel, req, limit, lays, self.path(out, must_exist=False))
        reply["out"] = out
        return reply

    def _in_process(self, cmd, req) -> dict:
        if cmd == "info":  # the world a program sees in the inner loop, and the layout keys and ranges
            sim = self._sim()
            sim.reset(None)
            lay = sim.draw_layout(np.random.default_rng(0))
            narrow = sim.draw_layout(np.random.default_rng(0), wide_range=False)
            world = sim.objects()
            return {"task": self.task, "world_keys": {k: ("pose [x y z qw qx qy qz]" if np.shape(v) == (7,) else
                                                          {kk: "position [x y z]" for kk in v} if isinstance(v, dict)
                                                          else str(type(v).__name__)) for k, v in world.items()},
                    "layout_keys": sorted(lay), "layout_example": lay, "narrow_example": narrow,
                    "state": "46-d proprio: R pos 3, R quat wxyz 4, L pos 3, L quat 4, R hand 16, L hand 16",
                    "row": "44-d: R xyz 3, R rotvec 3, R hand 16, L xyz 3, L rotvec 3, L hand 16 (one 0.02 s step)",
                    "step_cap": self.step_cap, "rollouts": 0,
                    **({"practice": {"restore_cost_steps": self.practice.restore_cost,
                                     "state_capacity": self.practice.store.capacity}}
                       if self.practice is not None else {})}
        if cmd == "run":
            from .library import Library
            from .robot import SimRobot
            from .runtime import Program, run
            sim = self._sim()
            sim.reset(req.get("layout"))
            sink = []
            try:  # before the first step: a failure here ran no episode (rollout budget: not charged)
                lib = Library.load(self.path(req["library"])) if req.get("library") else None
                prog = Program(self.path(req["program"]))
            except Exception as e:
                e.ns_charged = 0
                e.ns_use = {"resets": 1}
                raise
            if self.practice is not None:  # the same episode and reply, and the practice ledger is fed
                return self.practice.run_episode(sim, self.path(req["program"]), self._rel(req["program"]), prog, lib)
            out = run(prog, SimRobot(sim), library=lib, sink=sink)
            return {"layout": sim.layout, "log": sink, **out, "rollouts": 1}
        if cmd == "sens":
            from .runtime import Program
            from .search import sensitivity
            rng = np.random.default_rng(int(req.get("seed", 0)) + 1_000_003)
            sim = self._sim()
            lays = [sim.draw_layout(rng, wide_range=not req.get("narrow")) for _ in range(int(req.get("draw", 8)))]
            rates = sensitivity(Program(self.path(req["program"])), sim, lays)
            return {"sensitivity": rates, "rollouts": sum(v["n"] for v in rates.values())}
        raise ValueError(f"unknown cmd {cmd!r}")

    def _solve(self, req, pool=None):
        from .search import solve_many
        lays = self._layouts(req)
        res = solve_many(self.task, self.path(req["program"]), lays, search=req.get("search", True),
                         workers=self.workers, seed=int(req.get("seed", 0)), guard=str(self.ws), pool=pool)
        out = self.path(req["out"], must_exist=False)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, default=str))
        first = {}
        for r in res:
            if r["first_failure"]:
                first[r["first_failure"]] = first.get(r["first_failure"], 0) + 1
        return {"layouts": len(res), "official_success": sum(r["official_success"] for r in res),
                "first_failure": first, "rollouts": sum(r["rollouts"] for r in res), "out": req["out"],
                **({"_use": {"steps": sum(int(r["steps"]) for r in res), "resets": len(res)}}
                   if self.steps is not None else {})}

    def _batch(self, req, pool=None, jobs=None):
        """Plain episodes in parallel: explicit ``jobs``, or programs x variants x layouts. Per-job results go to
        ``out``; the reply summarises each (program, variant). ``jobs``: already prepared by ``_batch_jobs``."""
        jobs = self._batch_jobs(req) if jobs is None else jobs
        from .search import run_many
        if self.practice is None:
            res = run_many(self.task, jobs, workers=self.workers, guard=str(self.ws), pool=pool)
            return self._batch_summary(req, jobs, res)
        # practice mode: each job also returns a private record (per-phase steps), taken out again before the reply
        res = run_many(self.task, [{**j, "practice": True} for j in jobs], workers=self.workers, guard=str(self.ws),
                       pool=pool)
        use, views = {"steps": 0, "resets": 0}, {}
        for j, r in zip(jobs, res):
            one = self.practice.feed(views, j["program"], Path(j["program"]).relative_to(self.ws).as_posix(),
                                     r.pop("_practice", None) if isinstance(r, dict) else None, j.get("params"))
            use = {k: use[k] + one[k] for k in use}
        return {**self._batch_summary(req, jobs, res), "_use": use}

    def _batch_jobs(self, req):
        """The jobs of a batch request (programs x variants x layouts, or explicit ``jobs``)."""
        lib = str(self.path(req["library"])) if req.get("library") else None
        jobs = req.get("jobs")
        if isinstance(jobs, str):
            jobs = json.loads(self.path(jobs).read_text())
        if jobs is not None:
            if not isinstance(jobs, list) or not all(isinstance(j, dict) for j in jobs):
                raise ValueError("jobs: a list of {program, layout, params, library}")
            jobs = [{"program": str(self.path(j["program"])), "layout": j.get("layout"), "params": j.get("params"),
                     "library": str(self.path(j["library"])) if j.get("library") else lib, "log": bool(req.get("log")),
                     "key": j.get("key", [j["program"], json.dumps(j.get("params") or {}, sort_keys=True)])}
                    for j in jobs]
        else:
            programs = req.get("programs") or [req["program"]]
            variants = req.get("variants") or [{}]
            if req.get("layouts_file"):
                lays = json.loads(self.path(req["layouts_file"]).read_text())
            else:
                lays = req.get("layouts") or self._layouts(req)
            jobs = [{"program": str(self.path(p)), "layout": lay, "params": v, "library": lib,
                     "log": bool(req.get("log")), "key": [p, json.dumps(v, sort_keys=True)], "layout_index": k}
                    for p in programs for v in variants for k, lay in enumerate(lays)]
        if not jobs or len(jobs) > 2000:
            raise ValueError(f"batch: 1..2000 jobs (got {len(jobs)})")
        return jobs

    def _batch_summary(self, req, jobs, res):
        groups = {}
        for j, r in zip(jobs, res):
            r["program"], r["params"] = j["key"][0], json.loads(j["key"][1])
            if "layout_index" in j:
                r["layout_index"] = j["layout_index"]
            g = groups.setdefault(tuple(j["key"]), {"program": j["key"][0], "params": json.loads(j["key"][1]), "n": 0,
                                                    "official_success": 0, "first_failure": {}, "errors": 0})
            g["n"] += 1
            if r.get("error"):
                g["errors"] += 1
                g.setdefault("first_error", r["error"])
                continue
            g["official_success"] += bool(r["official_success"])
            if r["first_failure"]:
                g["first_failure"][r["first_failure"]] = g["first_failure"].get(r["first_failure"], 0) + 1
        reply = {"groups": list(groups.values()), "rollouts": len(jobs)}
        if req.get("out"):
            out = self.path(req["out"], must_exist=False)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(res, default=str))
            reply["out"] = req["out"]
        else:
            reply["episodes"] = [{k: r.get(k) for k in ("layout", "first_failure", "official_success", "steps", "error")}
                                 for r in res]
        return reply

    def _deploy(self, req):
        """The program as deployed: rendered cameras, its own perception (ground.locate), the library; one episode
        per drawn layout. Images of the first observation are saved under output/deploy/ for perception work."""
        from .deploy import pack
        out_dir = self.path("output/deploy", must_exist=False)
        out_dir.mkdir(parents=True, exist_ok=True)
        packed = pack(self.path(req["program"]), out_dir / "pack",
                      self.path(req["library"]) if req.get("library") else None)
        rng = np.random.default_rng(int(req.get("seed", 0)) + 2_000_003)
        with self.sim_lock:
            sim = self._sim()
            lays = ([req["layout"]] if req.get("layout") else
                    [sim.draw_layout(rng) for _ in range(int(req.get("draws", 4)))])
        # The episodes run in a child process (guarded like the workers): each builds a rendered env, and what that
        # leaves in a long-lived process (~0.1-0.25 GB per episode even when closed) is returned when it exits.
        import multiprocessing as mp
        import os
        import sys
        ws = str(self.ws) + os.sep
        sys.path[:] = [e for e in sys.path if not os.path.realpath(e or ".").startswith(ws)]
        ctx = mp.get_context("spawn")
        q = ctx.Queue()
        proc = ctx.Process(target=_deploy_child, args=(self.task, str(self.ws), str(packed / "ns"), str(out_dir),
                                                        lays, q, self.practice is not None), daemon=True)
        proc.start()
        try:
            while True:
                try:
                    status, value = q.get(timeout=5)
                    break
                except queue.Empty:
                    if not proc.is_alive():
                        raise RuntimeError(f"deploy process exited (code {proc.exitcode})")
        finally:
            proc.join(timeout=10)
            if proc.is_alive():
                proc.terminate()
        if status == "err":
            msg, begun = value if isinstance(value, tuple) else (value, len(lays))
            err = RuntimeError(msg)
            err.ns_charged = begun  # episodes that began before the failure (rollout budget)
            if self.practice is not None:  # step budget: each of them as a whole episode
                err.ns_use = {"steps": begun * self.step_cap, "resets": begun}
            raise err
        results = value
        reply = {"episodes": results, "official_success": sum(bool(r["official_success"]) for r in results),
                 "rollouts": len(results)}
        if self.practice is not None:
            use, views = {"steps": 0, "resets": 0}, {}
            for r in results:
                one = self.practice.feed(views, self.path(req["program"]), self._rel(req["program"]),
                                         r.pop("_practice", None))
                use = {k: use[k] + one[k] for k in use}
            reply["_use"] = use
        return reply

    def log(self, req, resp, seconds):
        with self.ledger_lock, self.ledger.open("a") as f:
            f.write(json.dumps({"t": time.time(), "cmd": req.get("cmd"), "req": req, "seconds": round(seconds, 1),
                                "rollouts": resp.get("rollouts"), "error": resp.get("error"),
                                **({"charged": resp.get("charged", 0)} if self.rollouts is not None else {}),
                                **({k: resp.get(k, 0) for k in ("charged_steps", "restores", "resets")}
                                   if self.steps is not None else {}),
                                **({"units": resp.get("units", 0), "units_used": resp.get("units_used", 0)}
                                   if self.units is not None else {}),
                                **({"client": resp["client"]} if resp.get("client") else {})}, default=str) + "\n")


def _deploy_child(task, workspace, prog_dir, out_dir, layouts, q, practice=False):
    """The episodes of one deploy request, in their own process behind the guard (Service._deploy). ``practice``:
    each result also carries a private record of its phases (per-phase steps from the runtime's own log events)."""
    from .guard import install
    install(workspace)
    begun = 0
    try:
        from .bridge.ctx_shim import ShimContext
        from .bridge.rax_robot import RaxRobot
        from .deploy import run_deployed
        events = []
        if practice:  # this process only: note the events the runtime prints
            from . import runtime
            printed = runtime.log

            def noting(event, sink=None):
                events.append(event)
                return printed(event, sink)
            runtime.log = noting
        results = []
        for k, lay in enumerate(layouts):
            begun = k + 1
            del events[:]
            ctx = ShimContext(task)
            try:
                ctx.start(layout=lay)
                rax = RaxRobot(ctx, out_dir=str(Path(out_dir) / f"ep{k}"), echo=False)
                out = run_deployed(rax, Path(prog_dir))
            finally:
                ctx.close()
            results.append({"layout": lay, **{k2: out.get(k2) for k2 in ("first_failure", "success",
                                                                          "official_success", "steps")}})
            if practice:
                from .practice import phase_rows
                from .caps import step_cap
                steps = out.get("steps")
                results[-1]["_practice"] = {"steps": step_cap(task) if steps is None else int(steps), "began": True,
                                            "phases": phase_rows(events), "official": bool(out.get("official_success"))}
        q.put(("ok", json.loads(json.dumps(results, default=str))))
    except BaseException as e:
        import traceback
        q.put(("err", (f"{type(e).__name__}: {e}\n" + "".join(traceback.format_exc(limit=-6).splitlines(True)[-14:]),
                       begun)))


def bind_unix(srv, sock_path: Path):
    """Bind a unix socket; a path longer than the kernel's 107 bytes is bound relative to its directory."""
    if len(str(sock_path)) <= 100:
        srv.bind(str(sock_path))
        return
    cwd = os.getcwd()
    os.chdir(sock_path.parent)
    try:
        srv.bind(sock_path.name)
    finally:
        os.chdir(cwd)


def _connection(svc: Service, conn):
    """One request: read a line, answer it, log it. Nothing a client does (a bad line, hanging up early) reaches the
    accept loop."""
    req, resp, t0 = None, None, time.time()
    try:
        with conn, conn.makefile("rw") as f:
            line = f.readline()
            t0 = time.time()
            try:
                req = json.loads(line)
                if not isinstance(req, dict):
                    raise ValueError("a request is one JSON object")
                resp = svc.handle(req)
            except Exception as e:  # report to the agent
                req = req if isinstance(req, dict) else {"raw": line[:200]}
                resp = {"error": f"{type(e).__name__}: {e}"}
                if not isinstance(e, BudgetRefused) and svc.real is None:  # real mode: no harness frames in a reply
                    resp["trace"] = traceback.format_exc(limit=3)
                if svc.rollouts is not None:
                    resp["charged"] = int(getattr(e, "ns_charged", 0))
                if svc.steps is not None:
                    use = getattr(e, "ns_use", None) or {}
                    resp.update(charged_steps=int(getattr(e, "ns_charged_steps", 0)),
                                restores=int(use.get("restores", 0)), resets=int(use.get("resets", 0)))
                if svc.units is not None:
                    from .units import num
                    resp["units"] = num(getattr(e, "ns_units", 0))
            if svc.rollouts is not None:
                resp["budget"] = svc.rollouts.state()
            if svc.steps is not None:
                resp["budget"] = svc.steps.state()
            if svc.units is not None:  # the budget is in units; the steps are the secondary record
                st = svc.units.state()
                sec = svc.steps.state()
                resp.update(units_used=st["used_units"], units_left=st["remaining_units"])
                resp["budget"] = {**st, "used_steps": sec["used_steps"], "restores": sec["restores"],
                                  "resets": sec["resets"],
                                  **({"total_steps": sec["total_steps"], "remaining_steps": sec["remaining_steps"]}
                                     if sec["total_steps"] is not None else {})}
            f.write(json.dumps(resp, default=str) + "\n")
            f.flush()
    except OSError as e:  # the client went away (e.g. its command was stopped): the result is only logged
        resp = {**(resp or {}), "client": f"{type(e).__name__}: {e}"}
    except Exception as e:
        resp = {**(resp or {}), "error": f"{type(e).__name__}: {e}"}
    finally:
        try:
            svc.log(req if isinstance(req, dict) else {"raw": None}, resp or {}, time.time() - t0)
        except Exception:
            traceback.print_exc()


def serve(svc: Service, sock_path: Path):
    if sock_path.exists():
        sock_path.unlink()
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    bind_unix(srv, sock_path)
    os.chmod(sock_path, 0o600)
    srv.listen(16)
    print(f"newstruct service on {sock_path}", flush=True)
    while True:
        try:
            conn, _ = srv.accept()
        except OSError:
            traceback.print_exc()
            time.sleep(0.5)
            continue
        threading.Thread(target=_connection, args=(svc, conn), daemon=True).start()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--task", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--spawn-per-request", action="store_true",
                    help="fresh worker processes for every solve/batch request (the old behaviour) instead of two "
                         "persistent pools")
    ap.add_argument("--pool-idle", type=float, default=600, help="seconds unused before the worker pool is released")
    ap.add_argument("--socket", default=".ns/service.sock", help="relative to the workspace")
    ap.add_argument("--rollout-budget", type=int, default=None,
                    help="at most this many simulated episodes for the whole session (counted from the ledger)")
    ap.add_argument("--practice", action="store_true",
                    help="segment practice: the stage / trial / ledger requests (practice.py)")
    ap.add_argument("--step-budget", type=int, default=None,
                    help="at most this many simulated control steps for the whole session (counted from the ledger); "
                         "implies --practice")
    ap.add_argument("--unit-budget", default=None,
                    help="real mode: at most this many whole-episode rollout units for the session (a whole run 1, a "
                         "rollout of a part of the program (stop - start) / N); steps are recorded, not budgeted; "
                         "exclusive with --step-budget and --rollout-budget")
    ap.add_argument("--step-cap-total", type=int, default=None,
                    help="with --unit-budget: an optional safety cap in control steps (default none)")
    ap.add_argument("--unit-open-end", choices=["share", "whole"], default="share",
                    help="with --real-mode: a rollout from a state in the middle of the program to the program's end "
                         "counts its share of the phases (share, default) or 1 (whole)")
    ap.add_argument("--restore-cost-steps", type=int, default=0,
                    help="control steps charged per state restore and per whole-episode reset (default 0)")
    ap.add_argument("--state-capacity", type=int, default=300, help="stored states kept (practice)")
    ap.add_argument("--real-mode", action="store_true",
                    help="Drill v2 (realmode.py): the program's own perception, no truth in any reply, a simulated "
                         "operator; needs --step-budget")
    ap.add_argument("--commands", default="d1r", help="real mode: w0 (whole episodes) | d0r (+ stage, trial) | d1r (+ tune) | d3 (judged segment practice: stage, trial, practice, digest; needs --unit-budget and a task with a progress definition)")
    ap.add_argument("--operator-pos-sigma", type=float, default=0.01, help="real mode: placement noise of the operator (m)")
    ap.add_argument("--operator-yaw-sigma", type=float, default=5.0, help="real mode: placement noise of the operator (deg)")
    ap.add_argument("--label-cost-steps", type=int, default=150, help="real mode: steps charged per operator label")
    ap.add_argument("--operator-seed", type=int, default=0, help="real mode: seed of the operator's placement-noise stream (default 0)")
    a = ap.parse_args(argv)
    svc = Service(a.workspace, a.task, a.ledger, a.workers, persistent=not a.spawn_per_request,
                  pool_idle=a.pool_idle, rollout_budget=a.rollout_budget, step_budget=a.step_budget,
                  restore_cost_steps=a.restore_cost_steps, practice=a.practice, state_capacity=a.state_capacity,
                  real_mode={"commands": a.commands, "pos_sigma": a.operator_pos_sigma, "yaw_sigma": a.operator_yaw_sigma,
                             "label_cost": a.label_cost_steps, **({"open_end": a.unit_open_end}
                                                                  if a.unit_open_end != "share" else {}),
                             **({"seed": a.operator_seed} if a.operator_seed else {})}
                  if a.real_mode else None,
                  unit_budget=a.unit_budget, step_cap_total=a.step_cap_total)
    if svc.rollouts is not None:
        print(f"rollout budget {svc.rollouts.state()}", flush=True)
    if svc.real is not None:
        print(f"real mode on ({a.commands}: {', '.join(svc.real.allowed)})", flush=True)
    if svc.practice is not None:
        print(f"practice on; step budget {svc.steps.state() if svc.steps is not None else None}; restore cost "
              f"{svc.practice.restore_cost} steps", flush=True)
    if svc.units is not None:
        print(f"unit budget {svc.units.state()}", flush=True)
    from .guard import install
    install(svc.ws)  # the agent's program code runs here and in the solve workers: guard.py
    sock = svc.path(a.socket, must_exist=False)
    sock.parent.mkdir(parents=True, exist_ok=True)
    serve(svc, sock)


if __name__ == "__main__":
    main()
