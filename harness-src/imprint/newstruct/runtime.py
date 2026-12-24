"""Fixed runtime of a five-block program (DESIGN.md step ②).

A program directory holds the blocks the learning agent writes:

- ``spec.json``      task, objects, the ordered phases and the final success check (S, and which checks belong to V);
- ``ground.py``      G: ``locate(robot) -> world`` (object poses from cameras; deployment and perception tests);
- ``verify.py``      V: ``CHECKS[name](world, state, args, P) -> (ok, evidence)``;
- ``primitives.py``  P: ``PRIMITIVES[name](robot, world, args, P)`` (moves the robot; object-relative);
- ``costs.py``       the per-phase cost for the inner loop: ``COSTS[phase](trace, world0, args, P) -> float``
                     (``trace`` = [(step, state46, true objects)], simulator only);
- ``params.json``    T: ``{name: {value, std, range, source, note}}``; ``source`` says where a value came from
                     (demo brief, search, exploration episode, hand-set).

A phase in spec.json: ``{"name", "primitive", "args", "check", "hard": bool, "search": [param names],
"retries": int, "on_fail": "abort" | "continue"}``. ``hard`` phases are the only ones the inner loop's CEM samples,
and only over their ``search`` parameters. Optional ``"rest": true``: the phase starts at a rest boundary (every task
object static, no hand on one); ``segments`` splits the program there (segment practice).

The runtime runs the phases in order, refreshes the world after every phase, evaluates the phase's check, retries
or aborts, and prints one ``NSLOG {json}`` line per event; the first failed check is the component diagnosis the
learner starts from (DESIGN.md step ⑥).
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from .motion import Pose
from .robot import EpisodeEnded


DEFAULT_EXECUTION_CONTRACT = "legacy"  # private v2 distributions set advisory-v2


class Params:
    """Parameter values: the program's params.json, overridden by ``over`` (search samples) plus ``delta``
    (a residual from the library)."""

    def __init__(self, table: dict, over: dict | None = None, delta: dict | None = None):
        self.table, self.over, self.delta = table, dict(over or {}), dict(delta or {})

    def __getitem__(self, name):
        if name not in self.table:
            raise KeyError(f"parameter {name!r} is not in params.json")
        v = np.asarray(self.over.get(name, self.table[name]["value"]), float)
        if name in self.delta:
            v = v + np.asarray(self.delta[name], float)
        lo, hi = self.table[name].get("range", (None, None)) or (None, None)
        if lo is not None:
            v = np.clip(v, lo, hi)
        return float(v) if v.ndim == 0 else v

    def values(self, names) -> dict:
        return {n: self[n] for n in names}

    def get(self, name, default=None):
        return self[name] if name in self.table else default

    def __contains__(self, name):
        return name in self.table


class Program:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.spec = json.loads((self.path / "spec.json").read_text())
        self.params = json.loads((self.path / "params.json").read_text())
        tag = f"nsprog_{abs(hash(str(self.path)))}"
        self.mod = {name: self._load(f"{tag}_{name}", name) for name in ("ground", "verify", "primitives", "costs")}
        self.phases = self.spec["phases"]
        self.phase_index = {p["name"]: i for i, p in enumerate(self.phases)}

    def _load(self, modname, name):
        f = self.path / f"{name}.py"
        if not f.exists():
            return None
        spec = importlib.util.spec_from_file_location(modname, f)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[modname] = mod
        spec.loader.exec_module(mod)
        return mod

    @property
    def checks(self):
        return self.mod["verify"].CHECKS

    @property
    def primitives(self):
        return self.mod["primitives"].PRIMITIVES

    @property
    def costs(self):
        return getattr(self.mod["costs"], "COSTS", {}) if self.mod["costs"] else {}

    def locate(self, robot):
        # its own gateway: locate also runs inside a primitive's robot.world() call (deployed), while the primitive's
        # cached gateway is executing (one generator cannot be re-entered)
        world = _block(self, self.mod["ground"].__dict__, "locate", "ground")(robot_view(robot, cache=False))
        g = _guard()
        return g.plain(world, "world (ground.locate)") if g is not None else world

    def P(self, over=None, delta=None) -> Params:
        return Params(self.params, over, delta)


def _guard():
    """The service's guard (newstruct/guard.py) when it is installed in this process; None in a deployed bundle."""
    g = sys.modules.get("newstruct.guard")
    return g if g is not None and g.installed() else None


def _block(prog: Program, table, name, what):
    """``table[name]``: a block's entry point; under the guard a plain function from the program's own files."""
    g = _guard()
    if g is not None and type(table) is not dict:
        raise TypeError(f"{what} table must be a plain dict")
    fn = table[name]
    if g is not None:
        g.check_block_callable(fn, prog.path, f"{what} {name!r}")
    return fn


def cost_of(prog: Program, phase: dict, trace, world0, P):
    """The phase's cost from ``costs.py`` (``None`` when it has none); under the guard a plain number."""
    costs = prog.costs
    name = phase["name"] if phase["name"] in costs else phase["primitive"] if phase["primitive"] in costs else None
    if name is None:
        return None
    value = _block(prog, costs, name, "cost")(trace, world0, phase.get("args", {}), P)
    g = _guard()
    if g is not None:
        value = g.plain(value, f"cost {name!r}")
        if type(value) not in (int, float):
            raise TypeError(f"cost {name!r} must return a number")
    return float(value)


# ------------------------------------------------------------------ what program blocks see of the robot
def _rows(rows):
    a = np.array(rows, dtype=float)
    if a.ndim == 1:
        a = a[None]
    if a.ndim != 2 or a.shape[1] != 44:
        raise ValueError(f"rows must be 44-d (got shape {a.shape})")
    return list(a)


def _pose(p):
    if p is None:
        return None
    if type(p) is Pose and type(p.rot) is Rotation and p.rot.single:  # the usual case: same numbers, new object
        return Pose(np.array(p.pos, dtype=float).reshape(3), p.rot)
    return Pose(np.array(p.pos, dtype=float).reshape(3), Rotation.from_quat(np.array(p.rot.as_quat(), dtype=float)))


def _hand(h):
    return None if h is None else np.array(h, dtype=float).reshape(16)


_GETS = frozenset({"remaining", "ended", "complete", "cmd"})
_CALLS0 = frozenset({"state", "world", "observe", "calibration", "frame"})


def _request(request, _type=type, _len=len, _tuple=tuple, _list=list, _int=int, _str=str, _none=type(None),
             _nd=np.ndarray, _f64=np.dtype(np.float64), _Pose=Pose, _Rot=Rotation, _gets=_GETS, _calls0=_CALLS0):
    """A robot request ``(name, args)`` checked by exact type only (no program method is called); every reference it
    needs is bound here, at definition time."""
    if _type(request) is not _tuple or _len(request) != 2:
        raise TypeError("robot request must be (name, args)")
    name, args = request
    if _type(name) is not _str or _type(args) is not _tuple:
        raise TypeError("robot request must be (name, args)")
    if name in _gets or name in _calls0:
        if _len(args):
            raise TypeError(f"robot.{name} takes no arguments")
        return name, args

    def array(a, n):
        if _type(a) is not _nd or a.dtype != _f64 or a.shape != (n,):
            raise TypeError(f"robot.{name}: expected a float array of {n}")

    def pose(p):
        if p is None:
            return
        if _type(p) is not _Pose or _type(p.rot) is not _Rot or not p.rot.single:
            raise TypeError(f"robot.{name}: expected a Pose")
        array(p.pos, 3)

    if name == "hold" and _len(args) == 1 and _type(args[0]) is _int:
        return name, args
    if name == "step" and _len(args) == 1 and _type(args[0]) is _list:
        for row in args[0]:
            array(row, 44)
        return name, args
    if name == "move" and _len(args) == 6 and _type(args[0]) is _int and _type(args[5]) is _int:
        pose(args[1]), pose(args[2])
        for h in args[3:5]:
            if h is not None:
                array(h, 16)
        return name, args
    raise AttributeError(f"robot.{name} is not available to program blocks")


def _gw_robot(robot, _ok=_request, _getattr=getattr, _gets=_GETS, _error=BaseException):
    """The only path from program code into the robot (the guard authorizes this generator's frame as its gateway).
    The robot lives in this frame alone; each request is checked before it reaches the robot."""
    request = yield None
    while True:
        try:
            name, args = _ok(request)
            if name in _gets:
                value = _getattr(robot, name)
                result = ("ok", value.copy() if name == "cmd" else value)
            elif name == "move":
                n, R, L, Rh, Lh, hold = args
                result = ("ok", robot.move(n, R=R, L=L, Rh=Rh, Lh=Lh, hold=hold))
            else:
                result = ("ok", _getattr(robot, name)(*args))
        except _error as e:
            result = ("err", e)
        request = yield result


def robot_view(robot, cache=True):
    """The robot as program blocks see it: ``state() step(rows) move(n, R=, L=, Rh=, Lh=, hold=) hold(n) world()
    remaining ended complete cmd`` (and ``observe() calibration() frame()`` where the robot has cameras), nothing else
    (no simulator, no environment). Arguments become plain arrays before they reach the robot; ``cmd`` is a copy.
    The robot itself is reachable only from the frame of a ``_gw_robot`` generator."""
    view = robot.__dict__.get("_program_view") if cache and hasattr(robot, "__dict__") else None
    if view is not None:
        return view
    gate = _gw_robot(robot)
    next(gate)
    g = _guard()
    if g is not None:
        g.authorize(gate)
    send = gate.send

    def call(name, *args):
        status, value = send((name, args))
        if status == "err":
            raise value
        return value

    class RobotView:
        __slots__ = ()

        def state(self):
            return np.array(call("state"), dtype=float)

        def step(self, rows):
            return call("step", _rows(rows))

        def move(self, n, R=None, L=None, Rh=None, Lh=None, hold=0):
            return call("move", int(n), _pose(R), _pose(L), _hand(Rh), _hand(Lh), int(hold))

        def hold(self, n):
            return call("hold", int(n))

        def world(self):
            return call("world")

        def observe(self):
            return call("observe")

        def calibration(self):
            return call("calibration")

        def frame(self):
            return call("frame")

        @property
        def remaining(self):
            return int(call("remaining"))

        @property
        def ended(self):
            return bool(call("ended"))

        @property
        def complete(self):
            return bool(call("complete"))

        @property
        def cmd(self):
            return call("cmd")

        def __getattr__(self, name):
            raise AttributeError(f"robot.{name} is not available to program blocks (state, step, move, hold, world, "
                                 f"remaining, ended, complete, cmd; observe, calibration, frame when deployed)")

        def __setattr__(self, name, value):
            raise AttributeError("the robot view is read-only")

        def __repr__(self):
            return "<robot>"

    view = RobotView()
    if cache and hasattr(robot, "__dict__"):
        robot.__dict__["_program_view"] = view
    return view


def log(event: dict, sink=None):
    line = "NSLOG " + json.dumps(event, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    if sink is not None:
        sink.append(event)
    else:
        print(line, flush=True)


def check(prog: Program, name, world, robot, args, P, *, strict=False):
    if not name:
        return True, {}
    result = _block(prog, prog.checks, name, "check")(world, robot.state(), args or {}, P)
    g = _guard()
    if g is not None:
        result = g.plain(result, f"check {name!r} result")
        if type(result) not in (tuple, list) or len(result) != 2:
            raise TypeError(f"check {name!r} must return (ok, evidence)")
    ok, ev = result
    if strict and type(ok) not in (bool, type(None)):
        raise TypeError("gate checks must return True, False, or None (unknown)")
    return (ok if strict else bool(ok)), ev


class GateBlocked(Exception):
    def __init__(self, phase, evidence):
        self.phase, self.evidence = phase, evidence


def validate_gates(prog, phase):
    """Optional necessary-state contracts. Legacy advisory programs are unchanged."""
    if "gate" in phase and type(phase["gate"]) is not bool:
        raise ValueError("gate must be a boolean")
    if phase.get("gate") and phase.get("check") not in prog.checks:
        raise ValueError("gate requires a named outcome check")
    if "requires" in phase and phase["requires"] not in prog.checks:
        raise ValueError("requires must name a check")
    if prog.spec.get("execution_contract") == "gated-v1":
        role = phase.get("role")
        if role not in ("observe", "acquire", "transport", "place", "release", "other"):
            raise ValueError("gated-v1 requires a role on every phase")
        if role == "acquire" and (not phase.get("gate") or not phase.get("retry_policy")):
            raise ValueError("acquire requires gate=true and a physical retry_policy")
        if role in ("transport", "place", "release") and not phase.get("requires"):
            raise ValueError("transport/place/release require a held-state prerequisite")
        if role == "release" and (phase.get("retry_policy") or phase.get("retries", 0)):
            raise ValueError("release cannot be blindly retried; reacquisition is a separate skill")


def run_phase(prog: Program, robot, phase: dict, world, P, sink=None, advisory_checks=False):
    """Run one phase once. Returns (ok, evidence, world_after)."""
    if phase.get("requires"):
        world = robot.world()
        ok, evidence = check(prog, phase["requires"], world, robot, phase.get("args"), P, strict=True)
        log({"event": "gate_check", "phase": phase["name"], "check": phase["requires"],
             "ok": ok, "evidence": evidence}, sink)
        if ok is not True:
            evidence = {"prerequisite": phase["requires"], "status": "unknown" if ok is None else "failed",
                        "evidence": evidence}
            if advisory_checks:
                log({"event": "advisory_check", "phase": phase["name"], "kind": "prerequisite",
                     "evidence": evidence}, sink)
            else:
                log({"event": "phase", "phase": phase["name"], "try": 0, "ok": False,
                     "evidence": evidence, "steps": 0, "remaining": robot.remaining,
                     "dispatched": False, "retry_final": True}, sink)
                raise GateBlocked(phase["name"], evidence)
    observer = getattr(sink, "observer", None)
    if observer is not None:
        observer.emit({"event":"phase_start", "phase":phase["name"]})
    _block(prog, prog.primitives, phase["primitive"], "primitive")(robot_view(robot), world, phase.get("args", {}), P)
    world_after = robot.world()
    ok, ev = check(prog, phase.get("check"), world_after, robot, phase.get("args"), P, strict=bool(phase.get("gate")))
    return ok is True, ev, world_after


END_HOLD = 150  # steps the runtime holds the commanded pose at the end of a full run (unless the episode ended)


def segments(prog: Program) -> list:
    """The program's segments as [(start_index, stop_index, name_of_first_phase)]: a segment starts at a rest boundary
    (phase 0, and every phase declared ``"rest": true``) and runs up to the next one. Without ``rest`` keys: one
    segment, the whole program."""
    starts = [i for i, ph in enumerate(prog.phases) if i == 0 or ph.get("rest") is True]
    return [(a, b, prog.phases[a]["name"]) for a, b in zip(starts, starts[1:] + [len(prog.phases)])]


def retry_policy(prog, phase):
    """Validate a physical recovery contract before executing any phase. No simulator restores."""
    policy = phase.get("retry_policy")
    if policy is None:
        return None
    if not isinstance(policy, dict) or phase.get("retries", 0):
        raise ValueError("retry_policy is an object and cannot be combined with legacy retries")
    if phase.get("check") not in prog.checks:
        raise ValueError("retry_policy needs a phase outcome check")
    if policy.get("recover") not in prog.primitives:
        raise ValueError("retry_policy needs a recovery primitive")
    if any(policy.get(k) not in prog.checks for k in ("can_recover", "ready")):
        raise ValueError("retry_policy needs can_recover and ready checks")
    variants = policy.get("variants")
    if not isinstance(variants, list) or not 1 <= len(variants) <= 8:
        raise ValueError("retry_policy needs 1..8 explicit parameter variants")
    reserve = policy.get("min_remaining")
    if type(reserve) is not int or reserve < 1:
        raise ValueError("retry_policy needs positive min_remaining steps")
    for variant in variants:
        if not isinstance(variant, dict):
            raise ValueError("each retry variant must be a parameter override object")
        for key, value in variant.items():
            if key not in prog.params:
                raise ValueError(f"unknown retry parameter {key}")
            arr = np.asarray(value, dtype=float)
            expected = np.asarray(prog.params[key]["value"], dtype=float)
            if arr.shape != expected.shape or not np.all(np.isfinite(arr)):
                raise ValueError(f"invalid retry value for {key}")
            lo, hi = prog.params[key].get("range", (None, None)) or (None, None)
            if (lo is not None and np.any(arr < lo)) or (hi is not None and np.any(arr > hi)):
                raise ValueError(f"retry value for {key} lies outside its declared range")
    return policy


def run_with_recovery(prog, robot, phase, world, P, sink, advisory_checks=False):
    """Bounded physical retry within one live rollout. All decisions use program observations/checks.

    The recovery primitive must return the scene to a usable start, not merely reverse the arm's path.
    Successful overrides remain in P for following phases of THIS rollout; params.json is not changed.
    Exhaustion or a refused recovery normally halts. Operator-judged segments explicitly enabled by the
    service continue to the next phase; this does not override the recovery applicability/readiness guards.
    """
    policy = retry_policy(prog, phase)
    candidates = [None, *policy["variants"]]
    original = dict(P.over)
    previous = dict(P.over)
    records = []
    for attempt, variant in enumerate(candidates):
        step0 = robot.remaining
        candidate = Params(P.table, {**original, **(variant or {})}, P.delta)
        if attempt:
            reason = None
            evidence = {}
            if robot.ended or robot.remaining < policy["min_remaining"]:
                reason = "insufficient remaining steps"
            else:
                allowed, evidence = check(prog, policy["can_recover"], world, robot, phase.get("args"),
                                          Params(P.table, previous, P.delta))
                if not allowed:
                    reason = "can_recover rejected"
            if reason:
                log({"event": "retry_stop", "phase": phase["name"], "reason": reason, "evidence": evidence}, sink)
                log({"event": "phase", "phase": phase["name"], "try": attempt, "ok": False,
                     "evidence": {"retry_stop": reason, "evidence": evidence}, "steps": step0 - robot.remaining,
                     "remaining": robot.remaining, "retry_final": True, "dispatched": False}, sink)
                return False, {"retry_stop": reason, "evidence": evidence}, world, records
            args = {**phase.get("args", {}), "retry_context": {"previous": previous,
                    "candidate": dict(candidate.over), "attempt": attempt}}
            observer = getattr(sink, "observer", None)
            if observer is not None:
                observer.emit({"event":"recovery_start", "phase":phase["name"], "try":attempt, "params":variant})
            _block(prog, prog.primitives, policy["recover"], "primitive")(robot_view(robot), world, args, candidate)
            world = robot.world()
            ready, evidence = check(prog, policy["ready"], world, robot, phase.get("args"), candidate)
            log({"event": "recovery", "phase": phase["name"], "try": attempt, "ok": ready,
                 "evidence": evidence, "steps": step0 - robot.remaining}, sink)
            if not ready or robot.ended or robot.remaining < policy["min_remaining"]:
                # A recovery that did not establish its precondition never dispatches another attempt.
                reason = "recovery not ready" if not ready else "insufficient remaining steps after recovery"
                log({"event": "retry_stop", "phase": phase["name"], "reason": reason}, sink)
                log({"event": "phase", "phase": phase["name"], "try": attempt, "ok": False,
                     "evidence": {"retry_stop": reason, "evidence": evidence}, "steps": step0 - robot.remaining,
                     "remaining": robot.remaining, "retry_final": True, "dispatched": False}, sink)
                return False, {"retry_stop": reason, "evidence": evidence}, world, records
        ok, evidence, world = run_phase(prog, robot, phase, world, candidate, sink, advisory_checks=advisory_checks)
        row = {"event": "phase", "phase": phase["name"], "try": attempt, "ok": ok, "evidence": evidence,
               "steps": step0 - robot.remaining, "remaining": robot.remaining, "params": variant or {},
               "retry_final": bool(ok or attempt == len(candidates) - 1)}
        log(row, sink)
        records.append({k: row[k] for k in ("try", "ok", "steps", "params")})
        previous = dict(candidate.over)
        if ok:
            P.over.update(variant or {})
            return True, evidence, world, records
    return False, evidence, world, records


def run(prog: Program, robot, P: Params | None = None, start: int = 0, stop: int | None = None,
        sink=None, world=None, library=None, lookup: str = "nn", early_stop: bool = False,
        advisory_checks: bool = False) -> dict:
    """Run phases [start, stop). ``library``: a residual Library; each phase then gets the offsets looked up for the
    perceived layout. A full run (``stop`` None) ends by holding the commanded pose for ``min(END_HOLD, remaining)``
    steps unless the episode has ended. ``early_stop``: stop at the first phase whose check fails after its retries,
    whatever its ``on_fail`` says, and skip the end of a full run (success check, hold) after such a stop.
    ``advisory_checks`` is the operator-judged segment contract: own check failures never stop a segment;
    retry guards still control recovery applicability, and exceptions/environment limits still end execution.
    Defaults to False, preserving all native, formal and existing task behavior.
    Returns {phases: [...], first_failure, success, steps}."""
    P = P or prog.P()
    flexible = prog.spec.get("execution_contract", os.environ.get("NEWSTRUCT_EXECUTION_CONTRACT", DEFAULT_EXECUTION_CONTRACT)) == "advisory-v2"
    for phase in prog.phases[start:stop]:
        validate_gates(prog, phase)
        retry_policy(prog, phase)  # fail before motion on a malformed recovery contract
        if phase.get("retry_policy") is not None and library is not None:
            raise ValueError("retry_policy cannot be combined with a residual library")
    if robot.cmd is None:
        robot.begin()
    world = robot.world() if world is None else world
    deltas = library.lookup(world, lookup) if library is not None else {}
    out = {"phases": [], "first_failure": None, "success": False}
    phases = prog.phases[start:stop]
    recovery_halted = False
    try:
        for ph in phases:
            # Opt-in v2: retries run normally; failed/unknown evidence then continues.
            # A learner can explicitly retain a stopping policy on a particular phase.
            phase_advisory = advisory_checks or (flexible and not (
                ph.get("on_fail") == "abort" or ph.get("hard") is True))
            if ph.get("retry_policy") is not None:
                ok, ev, world, attempts = run_with_recovery(prog, robot, ph, world, P, sink, advisory_checks=phase_advisory)
                out["phases"].append({"name": ph["name"], "ok": ok, "evidence": ev, "attempts": attempts})
                if not ok:
                    out["first_failure"] = (out["first_failure"] or ph["name"]) if phase_advisory else ph["name"]
                    if not phase_advisory:
                        recovery_halted = True
                        break
                    log({"event": "advisory_check", "phase": ph["name"], "kind": "retry_exhausted_or_refused",
                         "evidence": ev}, sink)
                continue
            tries = 1 + int(ph.get("retries", 0))
            ok, ev = False, {}
            for k in range(tries):
                step0 = robot.remaining
                Pp = Params(P.table, P.over, {**P.delta, **deltas.get(ph["name"], {})})
                ok, ev, world = run_phase(prog, robot, ph, world, Pp, sink, advisory_checks=phase_advisory)
                log({"event": "phase", "phase": ph["name"], "try": k, "ok": ok, "evidence": ev,
                     "steps": step0 - robot.remaining, "remaining": robot.remaining}, sink)
                if ok:
                    break
            out["phases"].append({"name": ph["name"], "ok": ok, "evidence": ev})
            if not ok:
                out["first_failure"] = out["first_failure"] or ph["name"]
                if phase_advisory:
                    log({"event": "advisory_check", "phase": ph["name"], "kind": "outcome", "evidence": ev}, sink)
                    continue
                if ph.get("gate") or (flexible and (ph.get("hard") or ph.get("on_fail") == "abort")):
                    recovery_halted = True
                    log({"event": "gate_blocked", "phase": ph["name"], "reason": "outcome failed", "evidence": ev}, sink)
                if recovery_halted or early_stop or ph.get("on_fail", "abort") == "abort":
                    break
        halted = recovery_halted or (early_stop and not (advisory_checks or flexible) and out["first_failure"] is not None)
        if stop is None and not halted and prog.spec.get("success"):
            ok, ev = check(prog, prog.spec["success"], world, robot, {}, P)
            out["success"] = ok
            log({"event": "success_check", "ok": ok, "evidence": ev}, sink)
        if stop is None and not halted and not robot.ended:
            # End rule: hold the commanded pose so the task's own check sees the scene settle, whatever the program's
            # checks said (a failed check of the program does not mean the task failed).
            left = robot.remaining if robot.remaining is not None else END_HOLD
            if left > 0:
                robot.hold(min(END_HOLD, left))
    except GateBlocked as e:
        out["first_failure"] = e.phase
        out["phases"].append({"name": e.phase, "ok": False, "evidence": e.evidence})
        log({"event": "gate_blocked", "phase": e.phase, "reason": "prerequisite", "evidence": e.evidence}, sink)
    except EpisodeEnded as e:
        log({"event": "episode_ended", "reason": str(e)}, sink)
    out["official_success"] = bool(getattr(robot, "complete", False))
    out["steps"] = 1500 - robot.remaining
    log({"event": "end", **{k: out[k] for k in ("first_failure", "success", "official_success", "steps")}}, sink)
    return out
