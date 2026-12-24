"""The automatic inner loop of segment practice (Drill v1b: analysis/ideas4/IMPL_v1b.md; usage: PRACTICE.md, "tune").

v1 (practice.py) lets a coding agent run one segment of its program from a stored rest state, but every trial and every
parameter value is chosen by the agent. ``tune`` does both without the agent: for a program whose structure is written
(segments, parameters with ``std`` and ``range`` in params.json, checks), the harness

1. searches each segment's parameters by adaptive sampling (CEM, the rule of search.cem_phase) from that segment's
   stored start states on several layouts, every trial stopping at the first failed check, and
2. decides which segment gets the next generation of trials (Thompson draw on ``-log(k_i) / c_i`` with a Beta posterior
   on each segment's pass rate k_i and its cost c_i per trial; or round-robin),

until the call's allowance of control steps is used or every segment's posterior pass rate is above a threshold.
A trial is scored by the program's own checks exactly as ``trial`` scores it (``ok``); the task's own success signal
is not read apart from what ``trial`` already does (a run the task itself ended as a success is ``ok``).

How it works (one call; ``Tuner`` keeps the state of a program between calls of one service process):

- **Segments** are those of ``runtime.segments``. ``mode="whole"`` is the whole-episode counterpart with the same
  accounting: one "segment", the whole program, each trial a whole episode from a reset as ``run`` executes it (no
  early stop; scored by the program's final success check, or the task ending the episode as a success).
- **A segment's parameters**: the names in its phases' ``search`` lists when the program declares any; otherwise the
  tunable parameters (a numeric ``value``, a ``std`` with a non-zero entry and a ``range``) that its phases have read
  in the trials so far (tracked by use, as the practice ledger does). A parameter read by several segments belongs to
  the first of them; later segments take it as given.
- **Incumbent**: the values in params.json. Its result on a layout (ok, phases passed, the stored end state) is kept
  per segment and layout while the start state and the segment's parameters stay the same; the posterior of a segment
  is Beta(passes + 1, fails + 1) over these results.
- **Start states**: the initial state of a layout comes from ``Practice._stage``; the state at a later boundary is the
  end state the incumbent's trial of the previous segment stored (``Practice._trial``). These runs are charged, feed
  the practice ledger and count for the earlier segment's posterior.
- **One generation** of segment i: the next ``per_gen`` layouts of the pool on which its start state can be made; the
  incumbent and ``pop - 1`` samples from N(mean, std) clipped to the range (mean and std start at the params.json
  value and ``std``) each run from the same stored states; rank by (trials passed, phases passed); the ``elite`` best
  refit mean and std (floor ``STD_FLOOR`` x the declared std). The best sample, when it ranks strictly above the
  incumbent on these states, is confirmed on the other layouts of the pool the incumbent has a result for (given up
  once it has failed on more layouts than the incumbent in all); if it still ranks above the incumbent over all
  compared layouts it replaces it: its values are written to params.json (``value``; the value before the first tune
  is kept under ``tuned.from``), so later staging, the ledger and the stale flags of stored states see the new
  program.
- **Accounting**: every trial is a ``Practice._trial`` / ``_stage`` call and is charged its control steps plus the
  restore cost, as the ``trial`` and ``stage`` requests are. A trial runs only when its upper bound (what is left of
  the episode from its start state + the restore cost) fits in what is left of the allowance.
- **Deterministic** for a fixed seed, program and service history: the search and the allocation draw from two
  generators seeded with (seed, number of the tune call on this program).
"""
from __future__ import annotations

import json
import math
import os
import types
from pathlib import Path

import numpy as np

from .practice import View, _Sink, _Table, _h, _j, layout_key, outcomes, phase_rows
from .robot import SimRobot
from .runtime import Params, Program, run, segments
from .search import _prior

POP, ELITE, PER_GEN, THRESHOLD, DRAW, STD_FLOOR = 6, 2, 3, 0.9, 16, 0.05
LABEL_COST, LABEL_RUNS, ADVISORY_RATE, ADVISORY_N = 150, 3, 0.25, 6  # v1c (autolabel.py)
MODES, ALLOCATIONS, UNITS = ("segment", "whole"), ("thompson", "uniform"), ("auto", "segment", "phase")
WHOLE = "whole"  # the one segment's name in mode "whole"


def tunable(params: dict) -> list:
    """Names of the parameters a search may change: a numeric value, a ``std`` with a non-zero entry, a ``range``."""
    out = []
    for name, row in params.items():
        if type(row) is not dict or row.get("range") is None or "std" not in row:
            continue
        try:
            value = np.asarray(row["value"], float)
            std = np.broadcast_to(np.asarray(row["std"], float), value.shape)
            lo, hi = row["range"]
            np.broadcast_to(np.asarray(lo, float), value.shape), np.broadcast_to(np.asarray(hi, float), value.shape)
        except Exception:
            continue
        if np.any(std > 0):
            out.append(name)
    return out


def _plain(v):
    v = np.asarray(v, float)
    return float(v) if v.ndim == 0 else v.tolist()


class _Out(Exception):
    """The next trial's upper bound does not fit in what is left of the allowance."""

    def __init__(self, need):
        super().__init__(need)
        self.need = int(need)


class Tuner:
    """The ``tune`` command of one service (service.py holds the socket, the simulator lock and the step budget)."""

    def __init__(self, practice):
        self.practice, self.programs = practice, {}

    @staticmethod
    def options(view: View, req: dict) -> dict:
        """The request's options, checked (no program code runs for this)."""
        o = {"steps": req.get("steps"), "mode": req.get("mode") or "segment",
             "allocation": req.get("allocation") or "thompson", "search": req.get("search", True) is not False,
             "apply": req.get("apply", True) is not False, "seed": int(req.get("seed", 0)),
             "threshold": float(req.get("threshold", THRESHOLD)), "pop": int(req.get("pop", POP)),
             "elite": int(req.get("elite", ELITE)), "per_gen": int(req.get("per_gen", PER_GEN)),
             "segments": req.get("segments") or None, "only": req.get("only") or None,
             # v1c (autolabel.py): whole run-throughs as independent evidence, and phases inside a segment as units
             "labels": req.get("labels", True) is not False, "label_cost": int(req.get("label_cost", LABEL_COST)),
             "label_runs": int(req.get("label_runs", LABEL_RUNS)), "advisory": req.get("advisory", True) is not False,
             "advisory_rate": float(req.get("advisory_rate", ADVISORY_RATE)),
             "advisory_n": int(req.get("advisory_n", ADVISORY_N)), "unit": req.get("unit") or "auto"}
        if req.get("allowance_units") is not None:  # real mode, --unit-budget: the allowance in rollout units (units.py)
            from .units import parse_units
            parse_units(req["allowance_units"])
        if req.get("allowance_units") is None or o["steps"] is not None:  # steps may be left out when units are given
            if type(o["steps"]) is not int or o["steps"] <= 0:
                raise ValueError("tune: steps = the allowance of this call in control steps (a positive integer)")
        if o["mode"] not in MODES or o["allocation"] not in ALLOCATIONS:
            raise ValueError(f"tune: mode is one of {MODES}, allocation one of {ALLOCATIONS}")
        if o["seed"] < 0 or not 0 < o["threshold"] < 1 or o["pop"] < 2 or not 1 <= o["elite"] <= o["pop"] \
                or o["per_gen"] < 1 or o["pop"] > 64 or o["per_gen"] > 64:
            raise ValueError("tune: seed >= 0, 0 < threshold < 1, 2 <= pop <= 64, 1 <= elite <= pop, 1 <= per_gen <= 64")
        if not view.phases:
            raise ValueError(f"{view.rel}/spec.json has no phases")
        if o["unit"] not in UNITS or o["label_cost"] < 0 or not 1 <= o["label_runs"] <= 64 \
                or not 0 <= o["advisory_rate"] < 1 or o["advisory_n"] < 1:
            raise ValueError(f"tune: unit is one of {UNITS}, label_cost >= 0, 1 <= label_runs <= 64, "
                             f"0 <= advisory_rate < 1, advisory_n >= 1")
        names = [first for _, _, first in segments(view)]
        if o["unit"] == "auto":  # a chain without a rest boundary is searched phase by phase
            o["unit"] = "phase" if len(names) == 1 and len(view.phases) > 1 else "segment"
        if o["mode"] == "whole":  # the whole-episode counterpart is as in v1b: no labels, one unit
            o["labels"], o["unit"] = False, "segment"
        o["kind"] = "whole" if o["mode"] == "whole" else o["unit"] + ("+labels" if o["labels"] else "")
        if o["segments"] is not None:
            if o["mode"] == "whole":
                raise ValueError("tune: segments cannot be given with mode 'whole'")
            if type(o["segments"]) is not list or not all(s in names for s in o["segments"]):
                raise KeyError(f"tune: segments are named by their first phase; segments of {view.rel}: {names}")
        if o["only"] is not None:
            can = tunable(view.params)
            if type(o["only"]) is not list or not all(n in can for n in o["only"]):
                raise KeyError(f"tune: only = names of tunable parameters (a std and a range in params.json); "
                               f"tunable in {view.rel}: {can}")
        return o

    def command(self, sim, root, rel, req, limit: int, layouts: list, out: Path | None, cls=None, use=None) -> dict:
        use = {"steps": 0, "restores": 0, "resets": 0} if use is None else use
        call = None
        try:
            kind = self.options(View(root, rel), req)["kind"]
            if cls is not None:  # real mode (realmode.py): its own way of running a segment and a labelled run
                call = cls(self, sim, root, rel, req, int(limit), layouts, use)
            elif kind in ("whole", "segment"):  # v1b: segments as units, scored by the checks alone
                call = _Call(self, sim, root, rel, req, int(limit), layouts, use)
            else:
                from .autolabel import LabelCall
                call = LabelCall(self, sim, root, rel, req, int(limit), layouts, use)
            reply, detail = call.loop()
        except BaseException as e:
            e.ns_use = use  # what ran before the failure is still charged
            raise
        finally:
            if call is not None:
                call.close()
        if out is not None:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps({**reply, **detail}, indent=1, default=str) + "\n")
        reply["_use"] = use
        return reply

    def summary(self, root, rel):
        """For the ``ledger`` reply: the last tune result of this program per kind of call ("whole", "segment",
        "segment+labels", "phase", "phase+labels"; None when it was never tuned); ``current`` is false when the
        program has changed since."""
        found = {k: st for (r, k), st in self.programs.items() if r == rel and st.get("last")}
        if not found:
            return None
        view = View(root, rel)
        return {k: {**st["last"], "current": st["sig"] == _sig(view, "whole" if k == "whole" else "segment")}
                for k, st in found.items()}


def _segs(view: View, mode: str) -> list:
    return segments(view) if mode == "segment" else [(0, len(view.phases), WHOLE)]


def _sig(view: View, mode: str) -> str:
    """What a program's tune state is valid for: every phase's code, every parameter value, the boundaries."""
    return _h(mode, *view.code, view.table, _j([first for _, _, first in _segs(view, mode)]))


class _Call:
    """One ``tune`` request."""

    def __init__(self, tuner: Tuner, sim, root, rel, req, limit, layouts, use):
        self.p, self.sim, self.root, self.rel, self.limit, self.use = tuner.practice, sim, Path(root), rel, limit, use
        self.K = self.p.restore_cost
        self.view = View(root, rel)
        self.o = o = Tuner.options(self.view, req)
        self.mode = o["mode"]
        self.segs = _segs(self.view, self.mode)
        if not layouts:
            raise ValueError("tune: no layouts")
        self.layouts = layouts
        self.pool = {layout_key(lay) for lay in layouts}
        st = tuner.programs.get((rel, o["kind"]))
        if st is None or st["sig"] != _sig(self.view, self.mode):  # first call, or the program was edited since
            st = tuner.programs[(rel, o["kind"])] = {"sig": None, "calls": 0, "seg": {}, "init": {}, "reads": {},
                                                    "last": None}
        st["calls"] += 1
        self.st = st
        self.rng = np.random.default_rng([o["seed"], st["calls"], 1])        # the search's samples
        self.rng_pick = np.random.default_rng([o["seed"], st["calls"], 2])   # the allocation's draws
        names = [s[2] for s in self.segs]
        self.selected = [i for i, n in enumerate(names) if o["segments"] is None or n in o["segments"]]
        self.closed, self.blocked, self.turns = set(), set(), {i: 0 for i in self.selected}
        self.now = {i: {"steps": 0, "staging_steps": 0, "trials": 0, "generations": 0, "commits": 0}
                    for i in range(len(self.segs))}
        self.history, self.notes, self.ran, self.short, self.commit_log = [], [], 0, None, []
        self.declared = any(ph.get("search") for ph in self.view.phases)
        self.original = (self.root / "params.json").read_text()
        self.before = {n: _plain(Params(self.view.params)[n]) for n in tunable(self.view.params)}

    # ------------------------------------------------------------------ accounting
    def charged(self) -> int:
        return self.use["steps"] + self.K * (self.use["restores"] + self.use["resets"])

    def left(self) -> int:
        return self.limit - self.charged()

    def _admit(self, need: int):
        if need > self.left():
            raise _Out(need)

    def _add(self, one: dict, i=None, staging=False) -> int:
        cost = one["steps"] + self.K * (one["restores"] + one["resets"])
        for k in self.use:
            self.use[k] += one[k]
        if i is not None:
            s = self.seg(i)
            s["cost_sum"] += cost
            s["cost_n"] += 1
            self.now[i]["steps"] += cost
            self.now[i]["trials"] += 1
            if staging:
                self.now[i]["staging_steps"] += cost
        self.ran += 1
        return cost

    # ------------------------------------------------------------------ state of a segment
    def seg(self, i) -> dict:
        return self.st["seg"].setdefault(self.segs[i][2], {
            "mean": {}, "std": {}, "std0": {}, "lo": {}, "hi": {}, "inc": {}, "ptr": 0, "cost_sum": 0, "cost_n": 0,
            "steps": 0, "trials": 0, "generations": 0, "commits": 0})

    def known(self, i) -> list:
        """The incumbent's results of segment ``i`` on the layouts of this call's pool."""
        return [r for lk, r in self.seg(i)["inc"].items() if lk in self.pool]

    def counts(self, i) -> tuple:
        inc = self.known(i)
        return sum(r["ok"] for r in inc), sum(not r["ok"] for r in inc)

    def k_mean(self, i) -> float:
        s, f = self.counts(i)
        return (s + 1) / (s + f + 2)

    def cost(self, i) -> float:
        known = {j: self.seg(j)["cost_sum"] / self.seg(j)["cost_n"] for j in range(len(self.segs))
                 if self.seg(j)["cost_n"]}
        c = known.get(i, sum(known.values()) / len(known) if known else 1.0)
        return max(c, 1.0)

    def names(self, i) -> list:
        """The parameters segment ``i`` searches (module docstring)."""
        can = tunable(self.view.params)
        a, b, _ = self.segs[i]
        if self.declared:
            want = lambda j: {n for ph in self.view.phases[self.segs[j][0]:self.segs[j][1]] for n in ph.get("search") or []}
        else:
            want = lambda j: {n for ph in self.view.phases[self.segs[j][0]:self.segs[j][1]]
                              for n in self.st["reads"].get(ph["name"], ())}
        earlier = set().union(*[want(j) for j in range(i)]) if i else set()
        mine = want(i) - earlier
        return [n for n in can if n in mine and (self.o["only"] is None or n in self.o["only"])]

    def _note_reads(self, i):
        """Parameter names the phases of segment ``i`` have read so far (from the practice ledger's own tracking)."""
        with self.p.ledger.lock:
            rows = self.p.ledger.programs.get(self.rel, {})
            for ph in self.view.phases[self.segs[i][0]:self.segs[i][1]]:
                e = rows.get(ph["name"])
                if e is not None:
                    self.st["reads"].setdefault(ph["name"], set()).update(e["values"])

    def _drop(self, sid):
        """Forget a stored state this call made and no longer needs."""
        store = self.p.store
        with store.lock:
            if sid is not None and store.states.pop(sid, None) is not None:
                store.dropped.add(sid)

    def _have(self, sid) -> bool:
        return sid is not None and sid in self.p.store.states

    # ------------------------------------------------------------------ one trial
    def initial(self, lay) -> str:
        lk = layout_key(lay)
        sid = self.st["init"].get(lk)
        if self._have(sid):
            return sid
        self._admit(self.K)
        one = {"steps": 0, "restores": 0, "resets": 0}
        try:
            r = self.p._stage(self.sim, self.root, self.rel, {"upto": self.view.phases[0]["name"], "layout": lay}, one)
        finally:
            self._add(one)
        if not r.get("stored"):
            raise RuntimeError(f"tune: the initial state of a layout was not stored: {r.get('reason')}")
        self.st["init"][lk] = r["state"]
        return r["state"]

    def trial(self, i, sid, over=None, staging=False) -> dict:
        """One run of segment ``i`` from the stored state ``sid`` (``over``: a sample's parameter values), exactly a
        ``trial`` request; mode "whole": one whole episode on the layout ``sid``."""
        if self.mode == "whole":
            return self.episode(i, sid, over)
        state = self.p.store.get(sid)
        self._admit(self.p.step_cap - state["steps"] + self.K)
        one = {"steps": 0, "restores": 0, "resets": 0}
        req = {"state": sid, "through": "segment", **({"variants": [over]} if over else {})}
        try:
            reply = self.p._trial(self.sim, self.root, self.rel, req, one)
        finally:
            self._add(one, i, staging)
            self._note_reads(i)
        row = reply["trials"][0]
        n = self.segs[i][1] - self.segs[i][0]
        return {"from": sid, "ok": bool(row["ok"]), "end": row.get("state"), "steps": int(row["steps"]),
                "progress": n if row["ok"] else sum(bool(p["ok"]) for p in row["phases"]),
                "first_failure": row.get("first_failure"), **({"error": row["error"]} if "error" in row else {})}

    def episode(self, i, lay, over) -> dict:
        """Mode "whole": one whole episode as ``run`` executes it (no early stop, the end rule), ledger fed. ``ok``:
        the program's final success check passed, or the task itself ended the episode as a success (the rule of
        ``trial`` for a run the task ends; hanoi ends every successful episode before the final check runs)."""
        self._admit(self.p.step_cap + self.K)
        one = {"steps": 0, "restores": 0, "resets": 1}
        self.sim.reset(lay)
        out, err, sink = None, None, None
        try:
            prog = Program(self.root)
            robot = SimRobot(self.sim)
            sink = _Sink(_Table(prog.params))
            try:
                out = run(prog, robot, Params(sink.table, over), sink=sink)
            except Exception as e:  # a block raised: the steps it ran were still simulated
                err = e
            one["steps"] = int(self.sim.steps)
        finally:
            self._add(one, i)
        rows = phase_rows(sink)
        won = bool(robot.complete)
        recs = [tuple(r[:3]) for r in rows] if err is not None else outcomes(self.view.phases, rows, one["steps"], won)
        for k, (name, ok, steps) in enumerate(recs):
            reads = sink.reads.get(name, set()) if k < len(rows) else set(sink.table.read)
            self.p.ledger.record(self.view, name, ok, steps, reads, over)
            self.st["reads"].setdefault(name, set()).update(reads)
        ok = err is None and (bool(out["success"]) or won)
        return {"from": layout_key(lay), "ok": ok, "end": None, "steps": one["steps"],
                "progress": len(self.view.phases) if ok else sum(bool(r[1]) for r in rows),
                "first_failure": out["first_failure"] if out else None,
                **({"error": f"{type(err).__name__}: {err}"} if err is not None else {})}

    # ------------------------------------------------------------------ start states and the incumbent
    def incumbent(self, j, lay, sid, staging=False) -> dict:
        """The result of segment ``j`` with the values in params.json from state ``sid`` on ``lay`` (kept while the
        start state is the same and the stored end state still exists)."""
        s, lk = self.seg(j), layout_key(lay)
        r = s["inc"].get(lk)
        if r is not None and r["from"] == (sid if self.mode == "segment" else lk) \
                and (r["end"] is None or self._have(r["end"])):
            return r
        r = s["inc"][lk] = self.trial(j, sid, None, staging)
        return r

    def start(self, i, lay):
        """The stored state at the start of segment ``i`` on ``lay`` made by the current program, or None when an
        earlier segment does not get there. Mode "whole": the layout itself."""
        if self.mode == "whole":
            return lay
        sid = self.initial(lay)
        for j in range(i):
            r = self.incumbent(j, lay, sid, staging=True)
            if not r["ok"] or r["end"] is None:
                return None
            sid = r["end"]
        return sid

    # ------------------------------------------------------------------ one generation
    def _extend(self, s, names):
        """Mean, std and range of the names the search has not sampled yet: the prior of search.cem_phase (mean = the
        current value, std = the declared std)."""
        new = [n for n in names if n not in s["mean"]]
        if new:
            shim = types.SimpleNamespace(params=self.view.params, P=lambda over=None: Params(self.view.params, over))
            mean, std, lo, hi = _prior(shim, new, {})
            for n in new:
                s["mean"][n], s["std"][n], s["std0"][n] = mean[n], std[n], std[n].copy()
                s["lo"][n], s["hi"][n] = lo[n], hi[n]

    def generation(self, i):
        s, (a, b, name) = self.seg(i), self.segs[i]
        charged0, L = self.charged(), len(self.layouts)
        rec = {"segment": name, "layouts": 0, "scores": [], "commit": False}
        states, tried, cands, results, done = [], 0, [], [], 0
        try:
            while len(states) < self.o["per_gen"] and tried < L:  # the incumbent on the next layouts of the pool
                lay = self.layouts[s["ptr"] % L]
                sid = self.start(i, lay)
                r = self.incumbent(i, lay, sid) if sid is not None else None
                s["ptr"] += 1  # only once the layout is dealt with: a trial that did not fit is tried again
                tried += 1
                if r is not None:
                    states.append((lay, sid, r))
            names = self.names(i) if self.o["search"] else []
            if states and names:
                self._extend(s, names)
                cands = [{n: np.clip(self.rng.normal(s["mean"][n], s["std"][n]), s["lo"][n], s["hi"][n]) for n in names}
                         for _ in range(self.o["pop"] - 1)]
                results = [[] for _ in cands]
                for lay, sid, _ in states:  # layout by layout, so a generation cut short still compares like with like
                    for c, th in enumerate(cands):
                        results[c].append(self.trial(i, sid, {n: _plain(v) for n, v in th.items()}))
                    done += 1
        except _Out as e:
            self.closed.add(i)
            self.short = e.need
        rec["layouts"] = done if cands else len(states)
        if cands and done:
            inc = [r for _, _, r in states[:done]]
            key = lambda rs: (sum(r["ok"] for r in rs[:done]), sum(r["progress"] for r in rs[:done]))
            keys = [key(inc)] + [key(rs) for rs in results]
            rec["scores"] = [list(k) for k in keys]
            current = {n: np.asarray(Params(self.view.params)[n], float) for n in names}
            thetas = [current] + cands
            order = sorted(range(len(keys)), key=lambda c: (-keys[c][0], -keys[c][1], c))
            for n in names:  # the refit of search.cem_phase
                arr = np.stack([np.asarray(thetas[c][n], float) for c in order[:self.o["elite"]]])
                s["mean"][n] = arr.mean(0)
                s["std"][n] = np.maximum(arr.std(0), STD_FLOOR * s["std0"][n])
            best = order[0] if order[0] else order[1]  # the best sample (index 0 is the incumbent)
            keep = set()
            if keys[best] > keys[0]:
                extra = []
                try:
                    won = self.confirm(i, cands[best - 1], states[:done], results[best - 1][:done], extra)
                except _Out as e:  # not confirmed within the allowance: no commit
                    won = None
                    self.closed.add(i)
                    self.short = e.need
                rec["confirm"] = [len(extra), sum(r["ok"] for r in extra)]
                if won is not None:
                    self.commit(i, cands[best - 1], *won)
                    keep = {r["end"] for r in won[1]}
                    rec["commit"] = True
                results.append(extra)  # dropped below unless kept
            for rs in results:
                for r in rs:
                    if r["end"] not in keep:
                        self._drop(r["end"])
            s["generations"] += 1
            self.now[i]["generations"] += 1
        elif cands:  # cut short before one layout was complete: nothing to compare
            for rs in results:
                for r in rs:
                    self._drop(r["end"])
        rec["steps"] = self.charged() - charged0
        rec["posterior"] = list(self.counts(i))
        rec["at"] = self.charged()
        if rec["steps"] or rec["layouts"]:
            self.history.append(rec)
        return rec["steps"]

    def confirm(self, i, theta, states, results, extra: list):
        """Before a sample that won its generation replaces the incumbent: it also runs on the other layouts of the
        pool the incumbent has a result for, from the same start states, and is given up as soon as it has failed on
        more layouts than the incumbent has in all. Returns (states, results) over every compared layout when it
        still ranks strictly above the incumbent there, else None. ``extra`` collects the results of these runs."""
        s = self.seg(i)
        over = {n: _plain(v) for n, v in theta.items()}
        states, results = list(states), list(results)
        seen = {layout_key(lay) for lay, _, _ in states}
        others = [(lay, s["inc"][layout_key(lay)]) for lay in self.layouts
                  if layout_key(lay) not in seen and layout_key(lay) in s["inc"]]
        if self.mode == "segment":
            others = [(lay, r) for lay, r in others if self._have(r["from"])]
        inc = [r for _, _, r in states] + [r for _, r in others]
        allowed = sum(not r["ok"] for r in inc)
        for lay, r_inc in others:
            if sum(not r["ok"] for r in results) > allowed:
                return None
            sid = r_inc["from"] if self.mode == "segment" else lay
            r = self.trial(i, sid, over)
            extra.append(r)
            states.append((lay, sid, r_inc))
            results.append(r)
        key = lambda rs: (sum(r["ok"] for r in rs), sum(r["progress"] for r in rs))
        return (states, results) if key(results) > key(inc) else None

    def commit(self, i, theta, states, results):
        """A sample replaces the incumbent of segment ``i``: its values go to params.json, its results on the
        compared layouts become the incumbent's, and what was measured from the old values is forgotten (this
        segment's results; in segment mode also the later segments', whose start states change)."""
        self._write(self.segs[i][2], theta)
        for j in range(i, len(self.segs)):
            s = self.seg(j)
            for r in s["inc"].values():
                self._drop(r["end"])
            s["inc"] = {}
        self.seg(i)["inc"] = {layout_key(lay): r for (lay, _, _), r in zip(states, results)}
        self.seg(i)["commits"] += 1
        self.now[i]["commits"] += 1
        self.blocked.clear()

    def _write(self, name, theta):
        """The values of a committed sample into params.json; the commit is noted with the charged steps so far."""
        table = json.loads((self.root / "params.json").read_text())
        for n, v in theta.items():
            row = table[n]
            row.setdefault("tuned", {"from": row["value"]})
            row["value"] = _plain(v)
        tmp = self.root / "params.json.tune_tmp"
        tmp.write_text(json.dumps(table, indent=1) + "\n")
        os.replace(tmp, self.root / "params.json")
        self.view = View(self.root, self.rel)
        self.commit_log.append({"at": self.charged(), "unit": name, "values": {n: _plain(v) for n, v in theta.items()}})

    # ------------------------------------------------------------------ the loop
    def pick(self, eligible) -> int:
        if self.o["allocation"] == "uniform":  # round-robin
            i = min(eligible, key=lambda j: (self.turns[j], j))
        else:  # Thompson: one draw of each segment's pass rate from its posterior
            score = {}
            for j in eligible:
                s, f = self.counts(j)
                k = float(self.rng_pick.beta(s + 1, f + 1))
                score[j] = -math.log(max(k, 1e-12)) / self.cost(j)
            i = max(eligible, key=lambda j: (score[j], -j))
        self.turns[i] += 1
        return i

    def loop(self):
        done = lambda i: self.k_mean(i) >= self.o["threshold"]
        while True:
            eligible = [i for i in self.selected if i not in self.closed and i not in self.blocked and not done(i)]
            if not eligible:
                break
            i = self.pick(eligible)
            if not self.generation(i) and i not in self.closed:
                self.blocked.add(i)  # nothing left to run for it until an earlier segment changes
        if all(done(i) for i in self.selected):
            stopped = "threshold"
        elif self.closed:
            stopped = "allowance"
        else:
            stopped = "nothing left to try"
        if self.short is not None and stopped == "allowance":
            self.notes.append(self.short_note())
        if not self.declared and self.o["search"]:
            self.notes.append("no phase declares \"search\": a segment searches the tunable parameters its phases "
                              "have read so far; a parameter read by several segments belongs to the first")
        return self.report(stopped)

    def report(self, stopped):
        o, segs, params = self.o, [], {}
        for i, (a, b, name) in enumerate(self.segs):
            s, now = self.seg(i), self.now[i]
            s["steps"] += now["steps"]
            s["trials"] += now["trials"]
            ok, fail = self.counts(i)
            names = self.names(i) if o["search"] else []
            best = {n: _plain(Params(self.view.params)[n]) for n in names}
            if i in self.selected:
                params.update(best)
            segs.append({"segment": name, "phases": [ph["name"] for ph in self.view.phases[a:b]],
                         "selected": i in self.selected, "params": names, "best": best,
                         "ok": ok, "fail": fail, "pass_rate": round(self.k_mean(i), 4),
                         "passed_not_at_rest": sum(r["ok"] and r["end"] is None for r in self.known(i))
                         if self.mode == "segment" and b < len(self.view.phases) else 0,
                         "trial_cost": round(s["cost_sum"] / s["cost_n"], 1) if s["cost_n"] else None,
                         **now, "total_steps": s["steps"], "total_trials": s["trials"],
                         "total_generations": s["generations"], "total_commits": s["commits"]})
        changed = {n: {"from": self.before[n], "to": v} for n, v in params.items() if self.before.get(n) != v}
        reply = {"program": self.rel, "mode": self.mode, "allocation": o["allocation"], "search": o["search"],
                 "seed": o["seed"], "threshold": o["threshold"], "pop": o["pop"], "elite": o["elite"],
                 **({"only": o["only"]} if o["only"] else {}),
                 "per_gen": o["per_gen"], "layouts": len(self.layouts), "allowance_steps": self.limit,
                 "spent_steps": self.charged(), "stopped": stopped, "segments": segs, "params": params,
                 "changed": changed, "applied": o["apply"], "notes": self.notes, "rollouts": self.ran}
        self.st["last"] = {k: reply[k] for k in ("allocation", "search", "seed", "spent_steps", "stopped", "segments")}
        return reply, {"history": self.history, "commits": self.commit_log}

    def short_note(self) -> str:
        return f"stopped with {self.left()} steps of the allowance left: the next trial can take up to {self.short}"

    def close(self):
        """``apply`` false: params.json is put back as it was (the result is in the reply and in ``out``). Then the
        state kept for the next call is tied to the program as it now is."""
        if not self.o["apply"] and (self.root / "params.json").read_text() != self.original:
            (self.root / "params.json").write_text(self.original)
            self.st["sig"] = None  # what was measured is not about the program on disk: the next call starts afresh
            return
        try:
            self.st["sig"] = _sig(View(self.root, self.rel), self.mode)
        except Exception:
            self.st["sig"] = None
