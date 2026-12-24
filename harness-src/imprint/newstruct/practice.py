"""Segment practice in the inner-loop simulator service (Drill v1: analysis/ideas4/IMPL_v1.md; usage: PRACTICE.md).

Whole-episode practice reaches phase j only when every earlier phase worked, so late phases get the least practice.
Here a program declares *rest boundaries* (``"rest": true`` on a phase of spec.json: at its start every task object is
static and no hand touches one; phase 0 always is one), the service stores simulator states at those boundaries, and a
trial runs one segment (the phases up to the next boundary) from a stored state, stopping at the first failed check.
Only rest states can be stored and returned to, as on a real robot, where an operator can restore a scene only with the
objects at rest and the hands empty; a state with an object in the hand is reached by running the segment.

What lives here (all held by the service process, nothing on disk):

- ``RestTest``: the harness-side test before a state is stored, from simulator truth: every task object slower than
  ``REST_LIN`` m/s and ``REST_ANG`` rad/s, and no contact between a hand (palm or finger) geom and a task object
  (``hand_contacts``: the detection of analysis/ideas2/check3/perturb_run.py). Task objects: hanoi the three disks,
  assembly the peg and the tray.
- ``StateStore``: id -> {snapshot, robot command, RNG states, layout, phase_index, steps, chain, program_fingerprint,
  created_by}; at most ``capacity`` states, the oldest dropped first, never the initial state of a layout another
  stored state still uses. ``restore`` resets the Sim to the state's layout first (the per-episode model draws: table
  height, masses, colours come back from the layout's seed; ``Sim.snapshot`` holds mjData and the env's counters, not
  the model), then restores the snapshot, the RNG states and the commanded pose.
- ``View``: a program read without running any of its code: per phase a fingerprint of its spec entry (name,
  primitive, args, check, retries, on_fail) and of the code its primitive and check can reach by name inside
  primitives.py / verify.py (the whole file when that cannot be resolved; helper modules always). Parameters are
  tracked by use: an episode notes which params.json names each phase read (``_Table``).
- A stored state is ``stale`` for a program when a phase before its boundary has another fingerprint than when the
  state was made, or read a parameter whose value has changed. Editing the phase being practised does not make its
  own start state stale.
- ``Ledger``: per program and phase {trials, ok, fail, steps, since_version} over stage, trial, run, batch and deploy;
  a phase's counts restart when its fingerprint or a parameter it read changes. Runs whose parameter override touches
  a phase count as ``variant_trials`` of that phase, not as trials of the program on disk.
- ``Practice``: the commands ``stage`` / ``trial`` / ``ledger`` (service.py holds the socket, the locks and the step
  budget). Every reply part is plain JSON data: outcomes, check evidence, steps, ids; never a simulator object.

A trial loads the program afresh: Python state a block keeps between phases (module globals) does not cross a rest
boundary; what a later segment needs must come from ``world`` and ``robot.state()``.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import random
import threading
import zlib
from pathlib import Path

import numpy as np

from .robot import STEP_CAP, SimRobot
from .runtime import Params, Program, run, segments

REST_LIN = 0.01  # m/s: a task object at rest moves slower than this ...
REST_ANG = 0.2   # rad/s: ... and turns slower than this
BLOCK_FILES = ("primitives.py", "verify.py", "ground.py", "costs.py")
BEHAVIOUR_KEYS = ("name", "primitive", "args", "check", "retries", "on_fail")  # spec keys that change what a phase does
DRAW_SEED = 1_000_003  # as service._layouts: never the formal seeds


def _h(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode())
        h.update(b"\0")
    return h.hexdigest()[:16]


def _j(v) -> str:
    return json.dumps(v, sort_keys=True, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))


def layout_key(layout: dict) -> str:
    """Short stable name of a layout dict (the listing's ``layout_key``)."""
    return f"L{zlib.crc32(_j(layout).encode()):08x}"


# ---------------------------------------------------------------------------- rest test (simulator truth)
def hand_bodies(m) -> dict:
    """body id -> "right" | "left" for every body below ``allegro_palm_<side>`` (palm and fingers), as
    perturb_run.Episode.body_hand."""
    par, out = m.body_parentid, {}
    for side in ("right", "left"):
        root = m.body(f"allegro_palm_{side}").id
        for b in range(m.nbody):
            a = b
            while a != root and a != 0:
                a = int(par[a])
            if a == root:
                out[b] = side
    return out


def hand_contacts(m, d, body: int, body_hand: dict) -> list:
    """The hands with a geom in contact with ``body`` (perturb_run.Episode._hand_contacts, same loop)."""
    hands = set()
    for i in range(d.ncon):
        c = d.contact[i]
        b1, b2 = int(m.geom_bodyid[c.geom1]), int(m.geom_bodyid[c.geom2])
        if b1 == body and b2 in body_hand:
            hands.add(body_hand[b2])
        elif b2 == body and b1 in body_hand:
            hands.add(body_hand[b1])
    return sorted(hands)


class RestTest:
    """Is the scene at rest (module docstring)? Built once per Sim (body ids and velocity addresses are the model's)."""

    def __init__(self, sim):
        raw = sim.raw
        self.body_hand = hand_bodies(raw._model)
        if sim.env_name == "bimanual_hanoi":
            self.objects = {n: (int(raw._disk_body_id[n]), int(raw._disk_qvel_adr[n])) for n in raw._disk_names}
        elif sim.env_name == "bimanual_block_stack6":
            self.objects = {n: (raw._model.body(n).id, raw._block_qvel[n]) for n in raw._block_names}
        elif sim.env_name == "bimanual_microwave_cook":
            m = raw._model
            self.objects = {"hot_dog": (int(m.body("hot_dog").id), int(m.joint("hot_dog_free").dofadr[0]))}
            self.door_dof = int(m.joint("microjoint").dofadr[0])
            door = int(m.jnt_bodyid[m.joint("microjoint").id])
            self.button_geom = int(m.geom("start_button").id)
            self.contact_bodies = {}
            for body in range(m.nbody):
                ancestor = body
                while ancestor and ancestor != door:
                    ancestor = int(m.body_parentid[ancestor])
                if ancestor == door:
                    self.contact_bodies[body] = "door"
        else:
            self.objects = {"peg": (int(raw._peg_body_id), int(raw._peg_qvel_adr)),
                            "tray": (int(raw._socket_body_id), int(raw._socket_qvel_adr))}

    def __call__(self, sim) -> dict:
        m, d = sim.raw._model, sim.raw._data
        why = []
        for name, (body, adr) in self.objects.items():
            v = np.asarray(d.qvel[adr:adr + 6], float)  # free joint: linear 3, angular 3
            lin, ang = float(np.linalg.norm(v[:3])), float(np.linalg.norm(v[3:]))
            hands = hand_contacts(m, d, body, self.body_hand)
            if hands:
                why.append(f"{name} is touched by the {' and the '.join(hands)} hand")
            if lin >= REST_LIN:
                why.append(f"{name} is moving ({lin:.3f} m/s)")
            elif ang >= REST_ANG:
                why.append(f"{name} is turning ({ang:.2f} rad/s)")
        if sim.env_name == "bimanual_microwave_cook":
            speed = abs(float(d.qvel[self.door_dof]))
            if speed >= REST_ANG:
                why.append(f"door is turning ({speed:.2f} rad/s)")
            for body, name in self.contact_bodies.items():
                hands = hand_contacts(m, d, body, self.body_hand)
                if hands:
                    why.append(f"{name} is touched by the {' and the '.join(hands)} hand")
            for contact in d.contact[:d.ncon]:
                for target, other in ((contact.geom1, contact.geom2), (contact.geom2, contact.geom1)):
                    if int(target) == self.button_geom and int(m.geom_bodyid[other]) in self.body_hand:
                        why.append("button is touched by a hand")
        return {"ok": not why, "reason": "; ".join(why) or None}


# ---------------------------------------------------------------------------- programs, read statically
class _Code:
    """One block file as top-level statements: which of them a table entry's function can reach by name."""

    def __init__(self, text: str, table: str):
        self.whole, self.bind, self.refs, self.always, self.entry = _h(text), {}, {}, [], {}
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [(a.asname or a.name).split(".")[0] for a in node.names if a.name != "*"]
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = sorted({n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)})
                if names == [table] and isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
                    for k, v in zip(node.value.keys, node.value.values):  # TABLE = {"name": function, ...}
                        if isinstance(k, ast.Constant) and isinstance(k.value, str) and isinstance(v, ast.Name):
                            self.entry[k.value] = v.id
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue  # a docstring
            else:
                names = []
            dump = ast.dump(node)
            if not names:  # runs at import, bound to no name: part of every fingerprint
                self.always.append(dump)
                continue
            refs = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
            for name in names:
                self.bind.setdefault(name, []).append(dump)
                self.refs.setdefault(name, set()).update(refs)

    def fp(self, name) -> str:
        """Fingerprint of the code ``table[name]`` can reach; the whole file's when the entry is not a top-level
        function named in a literal table."""
        start = self.entry.get(name)
        if start is None or start not in self.bind:
            return self.whole
        seen, todo = set(), [start]
        while todo:
            n = todo.pop()
            if n in seen or n not in self.bind:
                continue
            seen.add(n)
            todo.extend(self.refs[n])
        return _h(*self.always, *[d for n in sorted(seen) for d in self.bind[n]])


class View:
    """A program directory read without running its code: phases, parameter values and per-phase fingerprints."""

    def __init__(self, root, rel: str):
        root = Path(root)
        self.rel = rel
        self.spec = json.loads((root / "spec.json").read_text())
        self.params = json.loads((root / "params.json").read_text())
        self.phases = self.spec.get("phases", [])
        names = [ph["name"] for ph in self.phases]
        if len(set(names)) != len(names):
            raise ValueError(f"{rel}/spec.json: phase names must be unique for segment practice")
        self.index = {n: i for i, n in enumerate(names)}
        text = lambda f: (root / f).read_text() if (root / f).exists() else ""
        prim, ver = _Code(text("primitives.py"), "PRIMITIVES"), _Code(text("verify.py"), "CHECKS")
        extra = _h(*[f.name + "\0" + f.read_text() for f in sorted(root.glob("*.py")) if f.name not in BLOCK_FILES])
        self.code = [_h(_j({k: ph.get(k) for k in BEHAVIOUR_KEYS}), prim.fp(ph.get("primitive")),
                        ver.fp(ph.get("check")) if ph.get("check") else "", extra) for ph in self.phases]
        for i, ph in enumerate(self.phases):
            if any(k in ph for k in ("gate", "requires", "role")) or self.spec.get("execution_contract"):
                self.code[i] = _h(self.code[i], _j({k: ph.get(k) for k in ("gate", "requires", "role")}),
                                  str(self.spec.get("execution_contract")),
                                  ver.fp(ph["requires"]) if ph.get("requires") else "")
            policy = ph.get("retry_policy")
            if policy is not None:
                self.code[i] = _h(self.code[i], _j(policy), prim.fp(policy.get("recover")),
                                 ver.fp(policy.get("can_recover")), ver.fp(policy.get("ready")))
        self.table = _h(*[f"{n}={self.value(n)}" for n in sorted(self.params)])

    def value(self, name, over=None) -> str:
        """Canonical text of the value a block reads for parameter ``name`` (clipped to its range; ``over``: an
        override)."""
        if name not in self.params:
            return "missing"
        try:
            return _j(np.asarray(Params(self.params, over)[name]).tolist())
        except Exception:
            return "invalid"

    def boundary(self, name) -> int:
        """Index of the rest boundary ``name`` (phase 0 or a phase declared ``"rest": true``)."""
        if name not in self.index:
            raise KeyError(f"no phase {name!r} in {self.rel}/spec.json (phases: {', '.join(self.index)})")
        i = self.index[name]
        if i and self.phases[i].get("rest") is not True:
            rests = [first for _, _, first in segments(self)]
            raise ValueError(f"phase {name!r} is not a rest boundary (declare \"rest\": true on it in spec.json if "
                             f"every task object is at rest and no hand touches one when it starts); boundaries "
                             f"now: {', '.join(rests)}")
        return i


class _Table(dict):
    """A params.json table that notes the names read from it (``Params`` reads ``table[name]``)."""
    read = None  # a copy made by program code does not note

    def __getitem__(self, name):
        if self.read is not None:
            self.read.add(name)
        return dict.__getitem__(self, name)


class _Sink(list):
    """The runtime's event sink; at each phase event the parameter names read since the last one go to that phase."""

    def __init__(self, table: _Table):
        super().__init__()
        self.table, self.reads = table, {}
        table.read = set()

    def append(self, event):
        if isinstance(event, dict) and event.get("event") == "phase":
            self.reads.setdefault(event["phase"], set()).update(self.table.read)
            self.table.read = set()
        list.append(self, event)
        observer = getattr(self, "observer", None)
        if observer is not None:
            observer.emit(event)


def phase_rows(sink) -> list:
    """[[name, ok, steps, tries], ...] from the runtime's phase events (steps summed over a phase's tries)."""
    rows = []
    for e in sink:
        if not isinstance(e, dict) or e.get("event") != "phase":
            continue
        if rows and rows[-1][0] == e["phase"] and e.get("try", 0) > 0:
            rows[-1][1:] = [bool(e["ok"]), rows[-1][2] + int(e["steps"]), rows[-1][3] + 1]
        else:
            rows.append([e["phase"], bool(e["ok"]), int(e["steps"]), 1])
    return rows


def outcomes(phases, rows, steps, official, early_stop=False) -> list:
    """[(name, ok, steps)] of one run of ``phases`` (spec entries, in order) from its ``phase_rows``: the phases that
    logged an event, and the phase the episode ended in (it has no event; the run did not stop at a failed check, yet
    did not get through): passed when the task itself judged the episode successful, failed otherwise (step cap).
    ``steps``: all control steps of the run."""
    out = [(n, ok, s) for n, ok, s, _ in rows]
    if len(rows) < len(phases):
        stopped = bool(rows) and not rows[-1][1] and (early_stop
                                                       or phases[len(rows) - 1].get("on_fail", "abort") == "abort")
        if not stopped:
            out.append((phases[len(rows)]["name"], bool(official), max(0, int(steps) - sum(r[2] for r in rows))))
    return out


# ---------------------------------------------------------------------------- stored states
class StateStore:
    """Stored rest states of one service process (module docstring). Ids carry two letters drawn at start-up, so an
    id from before a restart never names another state."""

    def __init__(self, capacity: int = 300):
        self.capacity = max(2, int(capacity))
        self.states, self.dropped, self.n = {}, set(), 0
        self.boot = "".join(chr(97 + b % 26) for b in os.urandom(2))
        self.lock = threading.RLock()

    def put(self, sim, robot, phase_index: int, chain: list, created_by: dict) -> str:
        np_state = np.random.get_state()
        env_rng = getattr(sim.raw, "_random", None)
        state = {"snapshot": sim.snapshot(), "cmd": robot.cmd.copy(),
                 "rng": (np_state, random.getstate(), env_rng.get_state() if hasattr(env_rng, "get_state") else None),
                 "layout": dict(sim.layout), "layout_key": layout_key(sim.layout), "phase_index": int(phase_index),
                 "steps": int(sim.steps), "chain": chain, "program_fingerprint": _h(_j(chain)),
                 "created_by": created_by}
        with self.lock:
            self.n += 1
            sid = f"{self.boot}{self.n}"
            self.states[sid] = state
            while len(self.states) > self.capacity:
                used = {s["layout_key"] for s in self.states.values() if s["phase_index"] > 0}
                old = [k for k, s in self.states.items() if k != sid]
                victim = next((k for k in old if not (self.states[k]["phase_index"] == 0
                                                      and self.states[k]["layout_key"] in used)), old[0])
                del self.states[victim]
                self.dropped.add(victim)
            return sid

    def get(self, sid) -> dict:
        with self.lock:
            if sid in self.states:
                return self.states[sid]
            if sid in self.dropped:
                raise KeyError(f"state {sid!r} was dropped (the store keeps the newest {self.capacity}); stage again")
            raise KeyError(f"no stored state {sid!r} (states live in the service process only: after a service "
                           f"restart, stage again); ledger lists the stored states")

    def restore(self, sim, state: dict) -> SimRobot:
        """The Sim back at ``state``; returns a fresh robot holding the stored commanded pose."""
        sim.reset(state["layout"])  # the episode's model (per-episode draws from the layout's seed), then its data
        sim.restore(state["snapshot"])
        np_state, py_state, env_state = state["rng"]
        np.random.set_state(np_state)
        random.setstate(py_state)
        if env_state is not None:
            sim.raw._random.set_state(env_state)
        robot = SimRobot(sim)
        robot.cmd = state["cmd"].copy()
        return robot

    def items(self) -> list:
        with self.lock:
            return list(self.states.items())


# ---------------------------------------------------------------------------- the ledger
class Ledger:
    """Per (program, phase): trials, ok, fail and steps of the phase's current version (module docstring)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.programs = {}

    @staticmethod
    def _changed(e, view: View, i: int) -> bool:
        return (e["code"] != view.code[i] or any(v != view.value(n) for n, v in e["values"].items())
                or (e["table"] is not None and e["table"] != view.table))

    def record(self, view: View, name, ok: bool, steps: int, reads=None, over=None):
        """One outcome of phase ``name``. ``reads``: the parameter names the phase read in this run (None: not
        known, a batch or deploy episode); ``over``: the run's parameter overrides."""
        i = view.index.get(name)
        if i is None:
            return
        with self.lock:
            rows = self.programs.setdefault(view.rel, {})
            e = rows.get(name)
            if e is None or self._changed(e, view, i):  # a new version of the phase: its counts restart
                e = rows[name] = {"version": e["version"] + 1 if e else 1, "code": view.code[i], "values": {},
                                  "table": view.table, "trials": 0, "ok": 0, "fail": 0, "steps": 0,
                                  "variant_trials": 0, "variant_steps": 0}
            if reads is not None:  # from now on only these parameters (and the code) define the version
                e["values"].update({n: view.value(n) for n in reads})
                e["table"] = None
            known = set(reads) if reads is not None else set(e["values"]) if e["table"] is None else None
            if over and (known is None or any(n in over for n in known)):
                e["variant_trials"] += 1
                e["variant_steps"] += int(steps)
                return
            e["trials"] += 1
            e["ok" if ok else "fail"] += 1
            e["steps"] += int(steps)

    def report(self, view: View, restore_cost: int = 0) -> dict:
        zero = {"trials": 0, "ok": 0, "fail": 0, "steps": 0, "variant_trials": 0}
        with self.lock:
            rows = self.programs.get(view.rel, {})
            phases = []
            for i, ph in enumerate(view.phases):
                e = rows.get(ph["name"])
                live = e is not None and not self._changed(e, view, i)
                phases.append({"name": ph["name"], "rest": i == 0 or ph.get("rest") is True,
                               **{k: (e if live else zero)[k] for k in zero},
                               "since_version": 1 if e is None else e["version"] + (not live)})
        seen = [p["steps"] / p["trials"] for p in phases if p["trials"]]
        typical = sum(seen) / len(seen) if seen else None  # for phases without a trial yet
        segs = []
        for a, b, first in segments(view):
            ps = phases[a:b]
            k = math.prod((p["ok"] + 1) / (p["ok"] + p["fail"] + 2) for p in ps)
            cost = None if typical is None else restore_cost + sum(
                p["steps"] / p["trials"] if p["trials"] else typical for p in ps)
            segs.append({"segment": first, "phases": [p["name"] for p in ps], "k_hat": round(k, 4),
                         "trial_cost": None if cost is None else round(cost, 1),
                         "score": None if not cost else round(-math.log(k) / cost * 1000, 4)})
        return {"program": view.rel, "phases": phases, "segments": segs}


# ---------------------------------------------------------------------------- the commands
class Practice:
    """Stored states, the ledger and the ``stage`` / ``trial`` / ``ledger`` commands of one service.
    ``restore_cost``: control steps charged per state restore and per whole-episode reset (0: free, counted)."""

    def __init__(self, capacity: int = 300, restore_cost: int = 0, step_cap: int = STEP_CAP):
        self.store, self.ledger, self.restore_cost = StateStore(capacity), Ledger(), int(restore_cost)
        self.step_cap = int(step_cap)  # the task's episode cap (newstruct.caps): what one episode can be charged
        if self.restore_cost < 0:
            raise ValueError("restore cost must be >= 0")
        self._rest = {}

    def rest(self, sim) -> dict:
        if id(sim) not in self._rest:
            self._rest = {id(sim): RestTest(sim)}
        return self._rest[id(sim)](sim)

    # ------------------------------------------------------------------ before anything runs
    def _through(self, view: View, start: int, through) -> tuple:
        """(stop index or None for the end of the program with its end rule, label) of a trial from ``start``."""
        if through in (None, "segment"):
            return next(b for a, b, _ in segments(view) if a <= start < b), "segment"
        if through == "end":
            return None, "end"
        if through not in view.index:
            raise KeyError(f"through: 'segment', 'end' or a phase name (no phase {through!r} in {view.rel}/spec.json)")
        if view.index[through] <= start:
            raise ValueError(f"through: phase {through!r} is not after the state's phase "
                             f"{view.phases[start]['name']!r}")
        return view.index[through], through

    def _variants(self, view: View, req) -> list:
        base, variants = req.get("params") or {}, req.get("variants") or [{}]
        if type(base) is not dict or type(variants) is not list or not all(type(v) is dict for v in variants):
            raise ValueError("params: a {name: value} object; variants: a list of them")
        overs = [{**base, **v} for v in variants]
        unknown = sorted({n for o in overs for n in o} - set(view.params))
        if unknown:
            raise KeyError(f"params not in {view.rel}/params.json: {unknown}")
        return overs

    def bound(self, cmd, root, rel, req) -> int:
        """Upper bound of the control steps ``req`` can be charged; raises for a request that cannot run (no code of
        the program is run for this)."""
        if cmd == "ledger":
            View(root, rel)
            return 0
        view = View(root, rel)
        if cmd == "stage":
            view.boundary(req.get("upto"))
            return self.step_cap + self.restore_cost
        state = self.store.get(req.get("state"))
        if state["phase_index"] >= len(view.phases):
            raise ValueError(f"state {req.get('state')!r} starts at phase index {state['phase_index']}; "
                             f"{rel} has {len(view.phases)} phases")
        self._through(view, state["phase_index"], req.get("through"))
        runs = len(self._variants(view, req)) * max(1, int(req.get("repeat", 1)))
        if runs > 200:
            raise ValueError(f"trial: at most 200 runs per request (got {runs})")
        return runs * (self.step_cap - state["steps"] + self.restore_cost)

    def stale(self, view: View, state: dict) -> bool:
        """A phase before the state's boundary is no longer what made the state (module docstring)."""
        for i, (name, code, values) in enumerate(state["chain"]):
            if i >= len(view.phases) or view.phases[i]["name"] != name or view.code[i] != code:
                return True
            if any(view.value(n) != v for n, v in values.items()):
                return True
        return False

    # ------------------------------------------------------------------ one run of phases [start, stop)
    def _episode(self, view: View, prog: Program, sim, robot, start: int, stop, over, log=False):
        """Phases [start, stop) (``stop`` None: to the end of the program, with its end rule) from the Sim's current
        state with early stop; the ledger is fed. Returns (row for the reply, chain entries of the phases that
        passed, the exception a block raised or None)."""
        sink = _Sink(_Table(prog.params))
        step0, out, err = sim.steps, None, None
        try:
            out = run(prog, robot, Params(sink.table, over), start=start, stop=stop, sink=sink, early_stop=True)
        except Exception as e:  # a block raised: the steps it ran were still simulated
            err = e
        events = {}
        for e in sink:
            if isinstance(e, dict) and e.get("event") == "phase":
                events[e["phase"]] = e
        rows, chain = phase_rows(sink), []
        phases = [{"name": n, "ok": ok, "evidence": events[n].get("evidence"), "steps": steps,
                   **({"tries": tries} if tries > 1 else {})} for n, ok, steps, tries in rows]
        expected = view.phases[start:stop]
        used = sim.steps - step0
        first = out["first_failure"] if out else None
        won = err is None and first is None and bool(robot.complete)  # the task's own judgement ended the episode
        outs = [tuple(r[:3]) for r in rows] if err is not None else outcomes(expected, rows, used, won, True)
        for k, (n, ok, steps) in enumerate(outs):  # after the rows: the phase the episode ended in, its reads so far
            reads = sink.reads.get(n, set()) if k < len(rows) else set(sink.table.read)
            self.ledger.record(view, n, ok, steps, reads, over)
            if ok and k < len(rows):
                chain.append((n, view.code[view.index[n]], {p: view.value(p, over) for p in sorted(reads)}))
        row = {"ok": err is None and first is None and (won or len(rows) == len(expected)), "first_failure": first,
               "phases": phases, "steps": used}
        if first is None and len(rows) < len(expected) and not won:  # the phase that did not finish
            row["first_failure"] = expected[len(rows)]["name"]
        if err is not None:
            row["error"] = f"{type(err).__name__}: {err}"
        if robot.ended:
            row["episode_ended"] = True
        if out is not None and (robot.ended or (stop is None and row["ok"])):
            row["official_success"] = out["official_success"]
            if stop is None and row["ok"] and not robot.ended:  # the program's own success check ran
                row["success"] = out["success"]
        if log:
            row["log"] = list(sink)
        return row, chain, err

    def _store(self, view: View, sim, robot, row, index: int, chain: list, created_by: dict):
        """Store the state at boundary ``index`` when the scene is at rest; the row says what happened."""
        if robot.ended:
            row.update(stored=False, reason="the episode has ended")
            return
        rest = self.rest(sim) if index else {"ok": True}
        if not rest["ok"]:
            row.update(stored=False, reason="not at rest: " + rest["reason"])
            return
        row.update(state=self.store.put(sim, robot, index, chain, created_by), stored=True)

    # ------------------------------------------------------------------ commands (the caller holds the Sim)
    def command(self, cmd, sim, root, rel, req) -> dict:
        use = {"steps": 0, "restores": 0, "resets": 0}
        try:
            reply = (self._stage if cmd == "stage" else self._trial)(sim, root, rel, req, use)
        except BaseException as e:
            e.ns_use = use  # what ran before the failure is still charged
            raise
        reply["_use"] = use
        return reply

    def _stage(self, sim, root, rel, req, use) -> dict:
        view = View(root, rel)
        index = view.boundary(req.get("upto"))
        layout = req.get("layout")
        if not layout:  # a drawn layout is made explicit: a stored state must name the layout (and seed) it is on
            rng = np.random.default_rng(int(req.get("seed", 0)) + DRAW_SEED)
            layout = sim.draw_layout(rng, wide_range=not req.get("narrow"))
        sim.reset(layout)
        use["resets"] += 1
        prog = Program(root)
        robot = SimRobot(sim)
        row, chain, err = self._episode(view, prog, sim, robot, 0, index, None, req.get("log"))
        use["steps"] += row["steps"]
        if err is not None:
            raise err
        reply = {"program": rel, "phase": view.phases[index]["name"], "layout": sim.layout, "steps": row["steps"],
                 "phases": [{k: v for k, v in p.items() if k != "evidence" or not p["ok"]} for p in row["phases"]],
                 "stored": False, "rollouts": 1}
        if row["ok"]:
            self._store(view, sim, robot, reply, index, chain, {"cmd": "stage"})
        else:
            reply.update(first_failure=row["first_failure"],
                         reason="the episode ended before the boundary" if row.get("episode_ended")
                         else f"the check of phase {row['first_failure']!r} failed")
        if "log" in row:
            reply["log"] = row["log"]
        return reply

    def _trial(self, sim, root, rel, req, use) -> dict:
        view = View(root, rel)
        sid = req.get("state")
        state = self.store.get(sid)
        start = state["phase_index"]
        stop, label = self._through(view, start, req.get("through"))
        overs = self._variants(view, req)
        repeat = max(1, int(req.get("repeat", 1)))
        store = req.get("store", True)
        boundary = stop is not None and stop < len(view.phases) and view.phases[stop].get("rest") is True
        rows = []
        for vi, over in enumerate(overs):
            for r in range(repeat):
                prog = Program(root)  # afresh, before the state's RNG is put back (as an episode loads it first)
                robot = self.store.restore(sim, state)
                use["restores"] += 1
                row, chain, _ = self._episode(view, prog, sim, robot, start, stop, over, req.get("log"))
                use["steps"] += row["steps"]
                if store and row["ok"] and r == 0 and stop is not None and stop < len(view.phases):
                    if boundary:
                        self._store(view, sim, robot, row, stop, list(state["chain"]) + chain,
                                    {"cmd": "trial", "from": sid, "params": over or None})
                    else:
                        row.update(stored=False, reason=f"phase {view.phases[stop]['name']!r} is not a rest boundary")
                rows.append({**({"variant": vi, "params": over} if req.get("variants") else {}),
                             **({"repeat": r} if repeat > 1 else {}), **row})
        return {"program": rel, "state": sid, "phase": view.phases[start]["name"], "through": label,
                "stale": self.stale(view, state), "layout": state["layout"], "trials": rows,
                "passed": sum(bool(r["ok"]) for r in rows), "steps": use["steps"], "restores": use["restores"],
                "rollouts": len(rows)}

    def report(self, root, rel) -> dict:
        """The ``ledger`` command: phases, segments, stored states and where to practise next."""
        view = View(root, rel)
        reply = self.ledger.report(view, self.restore_cost)
        states = []
        for sid, s in self.store.items():
            i = s["phase_index"]
            states.append({"state": sid, "phase_index": i,
                           "phase": view.phases[i]["name"] if i < len(view.phases) else None,
                           "layout_key": s["layout_key"], "steps": s["steps"], "stale": self.stale(view, s),
                           "fingerprint": s["program_fingerprint"], "created_by": s["created_by"]})
        reply["states"] = states
        scored = [s for s in reply["segments"] if s["score"] is not None]
        if scored:
            best = max(scored, key=lambda s: s["score"])
            ready = [s["state"] for s in states if s["phase"] == best["segment"] and not s["stale"]]
            reply["suggestion"] = {"segment": best["segment"], "k_hat": best["k_hat"], "trial_cost": best["trial_cost"],
                                   "states": ready,
                                   "next": (f"trial --state {ready[-1]}" if ready else
                                            f"stage --upto {best['segment']} (no fresh state at this boundary)")}
        else:
            reply["suggestion"] = None  # nothing has run yet
        reply["restore_cost_steps"] = self.restore_cost
        reply["rollouts"] = 0
        return reply

    # ------------------------------------------------------------------ whole episodes feed the ledger
    def run_episode(self, sim, root, rel, prog: Program, lib) -> dict:
        """The ``run`` command in practice mode: the same episode and reply as service._in_process, ledger fed."""
        try:
            view = View(root, rel)
        except Exception:
            view = None
        sink = _Sink(_Table(prog.params))
        try:
            out = run(prog, SimRobot(sim), Params(sink.table), library=lib, sink=sink)
        except BaseException as e:
            e.ns_use = {"steps": sim.steps, "resets": 1}
            raise
        if view is not None:
            rows = phase_rows(sink)
            for k, (n, ok, steps) in enumerate(outcomes(view.phases, rows, out["steps"], out["official_success"])):
                reads = sink.reads.get(n, set()) if k < len(rows) else set(sink.table.read)
                self.ledger.record(view, n, ok, steps, reads, None)
        return {"layout": sim.layout, "log": list(sink), **out, "rollouts": 1,
                "_use": {"steps": sim.steps, "resets": 1}}

    def feed(self, views: dict, root, rel, record, over=None) -> dict:
        """One batch job's or deploy episode's private record ({steps, began, phases: phase_rows, official}; a job
        that raised: {steps, began}) into the ledger; returns its use. ``views``: the caller's cache of Views."""
        if record is None:  # a worker that could not say: charged as a whole episode
            return {"steps": self.step_cap, "resets": 1}
        if "phases" in record:
            if rel not in views:
                try:
                    views[rel] = View(root, rel)
                except Exception:
                    views[rel] = None
            if views[rel] is not None:
                for n, ok, steps in outcomes(views[rel].phases, record["phases"], record.get("steps") or 0,
                                             record.get("official")):
                    self.ledger.record(views[rel], n, ok, steps, None, over)
        return {"steps": int(record.get("steps") or 0), "resets": int(bool(record.get("began", True)))}
