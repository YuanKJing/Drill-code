"""Labels and in-segment phase search for ``tune`` (Drill v1c: analysis/ideas4/IMPL_v1c.md; usage: PRACTICE.md).

autotune.py (v1b) scores a trial by the program's own checks and nothing else. The v1b pilot showed what that costs:
the checks disagree with the task, a parameter can make a check pass trivially, and the search optimises the checks.
On a real robot the independent evidence is a person's judgement at the end of a whole run-through. This module
models it and adds a second kind of unit, both through ``LabelCall`` (one ``tune`` request):

- **Label**: the task's own judgement of one whole run-through from a scene reset, executed as ``run`` does (the
  program's own ``on_fail``, the end rule). It is charged the run's control steps, the restore cost of the reset and
  a fixed ``label_cost`` (default 150 steps). It is the only place where tuning reads the task's judgement: a
  segment trial is scored by the checks alone, and when the simulator ends the episode inside a phase before the step
  cap (it does so when the task is done), that phase's check is evaluated on the end state instead of taking the end
  as a pass. (With ``labels: false`` the v1b rule holds: a run the task ends as a success passes.)
- **Confirmation by labels**: a sample that wins its generation on the checks is committed only if, on
  ``label_runs`` (default 3) whole run-throughs on the generation's layouts, it has at least as many successful
  labels as the current values on the same layouts (theirs are kept until the next commit; they are not run when the
  sample succeeds on all).
- **Audit labels**: the first ``advisory_n`` layouts on which a run of the current values stops at a failed check
  are labelled too (one whole run-through of the current values each), so that a check that fails wrongly is found
  even when no sample ever wins.
- **Agreement record**: for every phase with a check, over all labelled run-throughs in which it was evaluated: passed
  / failed on a successful run (failed = false alarm), passed / failed on a failed run; and per run a *miss*: a failed
  run in which every evaluated check passed. Reported by ``tune`` and by ``ledger`` (under ``tune``).
- **Advisory checks** (``advisory``, default on): a check evaluated on at least ``advisory_n`` (6) labelled runs with
  at least two false alarms and a false-alarm rate (false alarms / successful runs) above ``advisory_rate`` (0.25) is
  no longer used by ``tune``: it does not stop a trial and does not count in a score, until the program changes.
- **Units**. ``unit: segment`` (a program with rest boundaries): as v1b, one unit per segment. ``unit: phase`` (the
  default for a program that is one segment): one unit per phase. A trial for phase j runs its segment from the stored
  start state (the prefix is executed and charged) and stops at the first failed check; a sample of phase j's
  parameters is credited only on layouts where the run reaches phase j, ranked by (layouts on which phase j's check
  passes, phases passed from j on). The posterior of phase j counts the current values' runs that reached it; its
  cost per trial is the mean steps of those runs. The parameters of a unit are the tunable parameters its phases read
  that no earlier phase reads. A phase with parameters also answers for the phases after it that have none (up to
  the next phase with parameters): "passes" then means every check of that span, because a failure there can only
  be mended by this phase's parameters; those later phases are not scheduled on their own (``covered_by``).
"""
from __future__ import annotations

import numpy as np

from .autotune import STD_FLOOR, _Call, _Out, _plain, tunable
from .practice import _Sink, _Table, layout_key, outcomes, phase_rows
from .robot import SimRobot
from .runtime import Params, Program, check, run

CELLS = ("passed_on_success", "failed_on_success", "passed_on_failure", "failed_on_failure")


class LabelCall(_Call):
    """One ``tune`` request with labels and / or phases as units (module docstring)."""

    def __init__(self, tuner, sim, root, rel, req, limit, layouts, use):
        super().__init__(tuner, sim, root, rel, req, limit, layouts, use)
        o, ph = self.o, self.view.phases
        self.use.setdefault("label_steps", 0)
        for key, empty in (("unit", {}), ("agree", {}), ("lab", {"runs": 0, "success": 0, "misses": 0}),
                           ("advisory", []), ("inc_label", {}), ("lab_ptr", 0), ("audits", 0)):
            self.st.setdefault(key, empty)
        self.units = []
        for si, (a, b, first) in enumerate(self.segs):
            if o["unit"] == "phase":
                self.units += [{"seg": si, "lo": j, "hi": j + 1, "name": ph[j]["name"]} for j in range(a, b)]
            else:
                self.units.append({"seg": si, "lo": a, "hi": b, "name": first})
        self.selected = [u for u, x in enumerate(self.units)
                         if o["segments"] is None or self.segs[x["seg"]][2] in o["segments"]]
        self.turns = {u: 0 for u in self.selected}
        self.now = {u: {"steps": 0, "staging_steps": 0, "label_steps": 0, "trials": 0, "generations": 0, "commits": 0}
                    for u in range(len(self.units))}
        self.at = {x["lo"]: u for u, x in enumerate(self.units)} if o["unit"] == "phase" else {}  # phase -> its unit
        self.cur, self.lab_now, self._new_labels = None, {"runs": 0, "success": 0, "steps": 0}, {}

    # ------------------------------------------------------------------ accounting
    def charged(self) -> int:
        return (self.use["steps"] + self.K * (self.use["restores"] + self.use["resets"])
                + self.use.get("label_steps", 0))

    def _acct(self, one: dict, kind="trial") -> int:
        cost = one["steps"] + self.K * (one["restores"] + one["resets"]) + one["label_steps"]
        for k in one:
            self.use[k] += one[k]
        self.ran += 1
        if self.cur is not None:  # everything that runs during a unit's generation is that unit's
            now = self.now[self.cur]
            now["steps"] += cost
            now["trials"] += 1
            if kind in ("staging", "label"):
                now[f"{kind}_steps"] += cost
        return cost

    def _add(self, one, i=None, staging=False):  # the initial state of a layout (_Call.initial)
        return self._acct({**one, "label_steps": 0}, "staging")

    # ------------------------------------------------------------------ state
    def sg(self, si) -> dict:
        return self.st["seg"].setdefault(self.segs[si][2], {"inc": {}, "cost_sum": 0, "cost_n": 0})

    def us(self, u) -> dict:
        return self.st["unit"].setdefault(self.units[u]["name"], {
            "mean": {}, "std": {}, "std0": {}, "lo": {}, "hi": {}, "ptr": 0, "steps": 0, "trials": 0,
            "generations": 0, "commits": 0})

    def known(self, si) -> list:
        return [r for lk, r in self.sg(si)["inc"].items() if lk in self.pool]

    def gating(self, j) -> bool:
        ph = self.view.phases[j]
        return bool(ph.get("check")) and ph["name"] not in self.st["advisory"]

    def verdict(self, R, si, j):
        """What run ``R`` of segment ``si`` says about phase ``j``: None (not reached), True, False (a gating check
        failed, the step cap, or an error there). An advisory check always counts as passed."""
        k = j - self.segs[si][0]
        if k >= len(R["rows"]):
            return None
        return bool(R["rows"][k][1]) if self.gating(j) or k == R.get("broke") else True

    def span(self, u) -> tuple:
        """The phases unit ``u`` answers for. A segment: all of its phases. A phase: itself and the phases after it
        up to the next phase of the segment that has parameters of its own to search (a failure there can only be
        mended by this phase's parameters); it shrinks as the runs show which phase reads what."""
        x = self.units[u]
        a, b, _ = self.segs[x["seg"]]
        if (x["lo"], x["hi"]) == (a, b) or not self.names(u):  # a segment; a phase without parameters of its own
            return x["lo"], x["hi"]
        hi = x["hi"]
        while hi < b and not self.names(self.at[hi]):
            hi += 1
        return x["lo"], hi

    def covered(self, u) -> bool:
        """A phase without parameters of its own, after a phase of its segment that has some: that unit answers for
        it."""
        x = self.units[u]
        a, b, _ = self.segs[x["seg"]]
        if (x["lo"], x["hi"]) == (a, b) or self.names(u):
            return False
        return any(self.names(self.at[j]) for j in range(a, x["lo"]))

    def k_mean(self, u) -> float:
        return 1.0 if self.covered(u) else super().k_mean(u)

    def upass(self, R, u):
        """Did run ``R`` pass unit ``u`` (every phase of its span)? None: it did not reach the unit."""
        x = self.units[u]
        lo, hi = self.span(u)
        vs = [self.verdict(R, x["seg"], j) for j in range(lo, hi)]
        if vs[0] is None:
            return None
        if False in vs:
            return False
        return True if None not in vs else bool(R["early_end"])  # the task ended the episode before the later phases

    def progress(self, R, u) -> int:
        x = self.units[u]
        return sum(self.verdict(R, x["seg"], j) is True for j in range(x["lo"], self.segs[x["seg"]][1]))

    def counts(self, u) -> tuple:
        got = [p for p in (self.upass(R, u) for R in self.known(self.units[u]["seg"])) if p is not None]
        return sum(got), len(got) - sum(got)

    def _cost(self, u):
        x = self.units[u]
        a, b, _ = self.segs[x["seg"]]
        if (x["lo"], x["hi"]) == (a, b):  # a segment: the mean charged steps of its trials so far
            s = self.sg(x["seg"])
            return s["cost_sum"] / s["cost_n"] if s["cost_n"] else None
        got = [R["steps"] + self.K for R in self.known(x["seg"]) if self.verdict(R, x["seg"], x["lo"]) is not None]
        return sum(got) / len(got) if got else None  # a phase: the runs of the current values that reached it

    def cost(self, u) -> float:
        c = self._cost(u)
        if c is None:
            known = [v for v in (self._cost(w) for w in range(len(self.units))) if v is not None]
            c = sum(known) / len(known) if known else 1.0
        return max(c, 1.0)

    def names(self, u) -> list:
        ph, x = self.view.phases, self.units[u]
        if self.declared:
            rd = lambda j: set(ph[j].get("search") or [])
        else:
            rd = lambda j: set(self.st["reads"].get(ph[j]["name"], ()))
        earlier = set().union(*[rd(j) for j in range(x["lo"])]) if x["lo"] else set()
        mine = set().union(*[rd(j) for j in range(x["lo"], x["hi"])]) - earlier
        return [n for n in tunable(self.view.params) if n in mine and (self.o["only"] is None or n in self.o["only"])]

    # ------------------------------------------------------------------ one run of a segment
    def run_segment(self, si, sid, over=None, kind="trial") -> dict:
        """Segment ``si`` from the stored state ``sid`` (``over``: a sample's values): restore, run, stop at the first
        failed gating check, feed the practice ledger, store the end state at a rest boundary. Charged as a ``trial``
        request: its control steps and the restore cost."""
        a, b, _ = self.segs[si]
        view, phases = self.view, self.view.phases
        state = self.p.store.get(sid)
        self._admit(self.p.step_cap - state["steps"] + self.K)
        prog = Program(self.root)  # afresh, before the state's RNG is put back (as Practice._trial)
        robot = self.p.store.restore(self.sim, state)
        one = {"steps": 0, "restores": 1, "resets": 0, "label_steps": 0}
        sink = _Sink(_Table(prog.params))
        P, step0, cur, err, rows, reads, broke = Params(sink.table, over), self.sim.steps, a, None, [], [], None
        try:
            try:
                while cur < b and not robot.ended:
                    out = run(prog, robot, P, start=cur, stop=b, sink=sink, early_stop=True)
                    first = out["first_failure"]
                    if first is None or self.gating(view.index[first]):
                        break
                    cur = view.index[first] + 1  # an advisory check failed: the trial goes on
            except Exception as e:  # a block raised: the steps it ran were still simulated
                err = e
            for name, ok, steps, _ in phase_rows(sink):
                rows.append((name, bool(ok), int(steps)))
                reads.append(set(sink.reads.get(name, ())))
            used = int(self.sim.steps - step0)
            early_end = bool(robot.ended) and robot.remaining > 0  # the simulator ended the episode before the cap
            if len(rows) < b - a and (err is not None or robot.ended):
                # the phase the run ended in has no event: an error or the step cap fails it; when the task ended the
                # episode, its check is evaluated on the end state (labels off: the v1b rule, the task's judgement)
                ph, ok = phases[a + len(rows)], False
                if err is None and early_end:
                    if not self.o["labels"]:
                        ok = bool(robot.complete)
                    else:
                        try:
                            ok = bool(check(prog, ph.get("check"), robot.world(), robot, ph.get("args"), P)[0])
                        except Exception as e:
                            err = e
                if not ok and (err is not None or not early_end):
                    broke = len(rows)  # fails whatever the status of its check
                rows.append((ph["name"], ok, used - sum(r[2] for r in rows)))
                reads.append(set(sink.table.read))
            one["steps"] = used
        finally:
            cost = self._acct(one, kind)
            s = self.sg(si)
            s["cost_sum"] += cost
            s["cost_n"] += 1
        chain = []
        for (name, ok, steps), rd in zip(rows, reads):
            self.p.ledger.record(view, name, ok, steps, rd, over)
            self.st["reads"].setdefault(name, set()).update(rd)
            chain.append((name, view.code[view.index[name]], {p: view.value(p, over) for p in sorted(rd)}))
        R = {"from": sid, "rows": rows, "steps": used, "early_end": early_end, "end": None, "broke": broke}
        stop = next((a + k for k in range(len(rows)) if self.verdict(R, si, a + k) is False), None)
        R["stop"] = stop
        R["ok"] = err is None and stop is None and (len(rows) == b - a or early_end)
        if err is not None:
            R["error"] = f"{type(err).__name__}: {err}"
        if R["ok"] and b < len(phases) and not robot.ended:  # the hand-off state of the next segment
            row = {}
            self.p._store(view, self.sim, robot, row, b, list(state["chain"]) + chain,
                          {"cmd": "tune", "from": sid, "params": over or None})
            R["end"] = row.get("state")
        return R

    def inc_seg(self, si, lay, sid, kind="trial") -> dict:
        """The current values' run of segment ``si`` from ``sid`` on ``lay`` (kept while the start state is the same
        and the stored end state still exists)."""
        inc, lk = self.sg(si)["inc"], layout_key(lay)
        R = inc.get(lk)
        if R is not None and R["from"] == sid and (R["end"] is None or self._have(R["end"])):
            return R
        R = inc[lk] = self.run_segment(si, sid, None, kind)
        if self.o["labels"] and R["stop"] is not None and R["broke"] is None \
                and self.st["audits"] < self.o["advisory_n"] and lk not in self.st["inc_label"]:
            # audit: the current values failed a check here; is the check right? One labelled run-through of the
            # current values on this layout (at most advisory_n audits per program state)
            self.inc_label(lay)
            self.st["audits"] += 1
        return R

    def start(self, si, lay):
        sid = self.initial(lay)
        for j in range(si):
            R = self.inc_seg(j, lay, sid, "staging")
            if not R["ok"] or R["end"] is None:
                return None
            sid = R["end"]
        return sid

    # ------------------------------------------------------------------ labels
    def label(self, lay, over=None) -> bool:
        """One labelled whole run-through on ``lay``: the task's judgement, the agreement record, the charge."""
        label, verdicts, cost = self._label_run(lay, over)
        phases = self.view.phases
        checked = [ph for ph in phases if ph.get("check") and ph["name"] in verdicts]
        for ph in checked:
            cell = self.st["agree"].setdefault(ph["name"], dict.fromkeys(CELLS, 0))
            cell[("passed" if verdicts[ph["name"]] else "failed") + ("_on_success" if label else "_on_failure")] += 1
        lab = self.st["lab"]
        lab["runs"] += 1
        lab["success"] += label
        lab["misses"] += bool(checked) and not label and all(verdicts[ph["name"]] for ph in checked)
        self.lab_now["runs"] += 1
        self.lab_now["success"] += label
        self.lab_now["steps"] += cost
        if self.o["advisory"]:
            for name, cell in self.st["agree"].items():
                fa, ok = cell["failed_on_success"], cell["passed_on_success"]
                if name not in self.st["advisory"] and sum(cell.values()) >= self.o["advisory_n"] and fa >= 2 \
                        and fa / (fa + ok) > self.o["advisory_rate"]:
                    self.st["advisory"].append(name)
                    self.notes.append(f"the check of phase {name!r} is now advisory: it failed on {fa} of {fa + ok} "
                                      f"successful labelled run-throughs; tune no longer stops or scores on it")
        return label

    def _label_run(self, lay, over):
        """The run of one labelled whole run-through: (label, {phase: its check's verdict}, charged steps)."""
        self._admit(self.p.step_cap + self.K + self.o["label_cost"])
        view, phases = self.view, self.view.phases
        one = {"steps": 0, "restores": 0, "resets": 1, "label_steps": self.o["label_cost"]}
        self.sim.reset(lay)
        err, robot, sink = None, None, None
        try:
            prog = Program(self.root)
            robot = SimRobot(self.sim)
            sink = _Sink(_Table(prog.params))
            P = Params(sink.table, over)
            try:
                run(prog, robot, P, sink=sink)
            except Exception as e:
                err = e
            one["steps"] = int(self.sim.steps)
        finally:
            cost = self._acct(one, "label")
        label = bool(robot.complete)  # the task's own judgement: read here and nowhere else when labels are on
        rows = phase_rows(sink)
        verdicts = {name: bool(ok) for name, ok, _, _ in rows}
        recs = [tuple(r[:3]) for r in rows] if err is not None else outcomes(phases, rows, one["steps"], label)
        for k, (name, ok, steps) in enumerate(recs):
            rd = sink.reads.get(name, set()) if k < len(rows) else set(sink.table.read)
            self.p.ledger.record(view, name, ok, steps, rd, over)
            self.st["reads"].setdefault(name, set()).update(rd)
        aborted = bool(rows) and not rows[-1][1] and phases[len(rows) - 1].get("on_fail", "abort") == "abort"
        if err is None and robot.ended and robot.remaining > 0 and len(rows) < len(phases) and not aborted:
            ph = phases[len(rows)]  # the phase the task ended the episode in: its check on the end state
            try:
                verdicts[ph["name"]] = bool(check(prog, ph.get("check"), robot.world(), robot, ph.get("args"), P)[0])
            except Exception:
                pass
        return label, verdicts, cost

    def inc_label(self, lay) -> bool:
        known, lk = self.st["inc_label"], layout_key(lay)
        if lk not in known:
            known[lk] = self.label(lay)
        return known[lk]

    def _purge(self):
        """Runs of the current values that stopped at a check that is advisory now are run again when needed."""
        gone = False
        for si in range(len(self.segs)):
            inc = self.sg(si)["inc"]
            for lk in [lk for lk, R in inc.items() if R["stop"] is not None and not self.gating(R["stop"])
                       and R.get("broke") != R["stop"] - self.segs[si][0]]:
                del inc[lk]
                gone = True
        if gone:
            self.blocked.clear()

    # ------------------------------------------------------------------ one generation
    def generation(self, u):
        x, us = self.units[u], self.us(u)
        si, o = x["seg"], self.o
        self.cur = u
        charged0, L = self.charged(), len(self.layouts)
        rec = {"unit": x["name"], "layouts": 0, "scores": [], "commit": False}
        states, tried, cands, results, done = [], 0, [], [], 0
        try:
            while len(states) < o["per_gen"] and tried < L:  # the next layouts on which the current values reach it
                lay = self.layouts[us["ptr"] % L]
                sid = self.start(si, lay)
                R = self.inc_seg(si, lay, sid) if sid is not None else None
                us["ptr"] += 1
                tried += 1
                if R is not None and self.upass(R, u) is not None:
                    states.append((lay, sid, R))
            names = self.names(u) if o["search"] else []
            if states and names:
                self._extend(us, names)
                cands = [{n: np.clip(self.rng.normal(us["mean"][n], us["std"][n]), us["lo"][n], us["hi"][n])
                          for n in names} for _ in range(o["pop"] - 1)]
                results = [[] for _ in cands]
                for lay, sid, _ in states:
                    for c, th in enumerate(cands):
                        results[c].append(self.run_segment(si, sid, {n: _plain(v) for n, v in th.items()}))
                    done += 1
        except _Out as e:
            self.closed.add(u)
            self.short = e.need
        rec["layouts"] = done if cands else len(states)
        if cands and done:
            key = lambda rs: (sum(self.upass(R, u) is True for R in rs[:done]),
                              sum(self.progress(R, u) for R in rs[:done]))
            keys = [key([R for _, _, R in states])] + [key(rs) for rs in results]
            rec["scores"] = [list(k) for k in keys]
            current = {n: np.asarray(Params(self.view.params)[n], float) for n in names}
            thetas = [current] + cands
            order = sorted(range(len(keys)), key=lambda c: (-keys[c][0], -keys[c][1], c))
            for n in names:  # the refit of search.cem_phase
                arr = np.stack([np.asarray(thetas[c][n], float) for c in order[:o["elite"]]])
                us["mean"][n] = arr.mean(0)
                us["std"][n] = np.maximum(arr.std(0), STD_FLOOR * us["std0"][n])
            best = order[0] if order[0] else order[1]
            keep, extra = set(), []
            if keys[best] > keys[0]:
                try:
                    won = self.confirm(u, cands[best - 1], states[:done], results[best - 1][:done], extra, rec)
                except _Out as e:  # not confirmed within the allowance: no commit
                    won = None
                    self.closed.add(u)
                    self.short = e.need
                if won is not None:
                    self.commit(u, cands[best - 1], *won)
                    keep = {R["end"] for R in won[1]}
                    rec["commit"] = True
            for rs in [*results, extra]:
                for R in rs:
                    if R["end"] not in keep:
                        self._drop(R["end"])
            us["generations"] += 1
            self.now[u]["generations"] += 1
        elif cands:
            for rs in results:
                for R in rs:
                    self._drop(R["end"])
        self._purge()
        rec["steps"] = self.charged() - charged0
        rec["posterior"] = list(self.counts(u))
        rec["at"] = self.charged()
        if rec["steps"] or rec["layouts"]:
            self.history.append(rec)
        self.cur = None
        return rec["steps"]

    def confirm(self, u, theta, states, results, extra: list, rec: dict):
        """Before a sample that won its generation on the checks replaces the current values (module docstring).
        Returns (states, results) to commit, or None."""
        over = {n: _plain(v) for n, v in theta.items()}
        if self.o["labels"]:
            lays = [lay for lay, _, _ in states][:self.o["label_runs"]]
            seen, L = {layout_key(lay) for lay in lays}, len(self.layouts)
            for _ in range(L):  # more label runs than layouts in the generation: further layouts of the pool
                if len(lays) >= self.o["label_runs"]:
                    break
                lay = self.layouts[self.st["lab_ptr"] % L]
                self.st["lab_ptr"] += 1
                if layout_key(lay) not in seen:
                    lays.append(lay)
                    seen.add(layout_key(lay))
            cand = [self.label(lay, over) for lay in lays]
            inc = [self.inc_label(lay) for lay in lays] if sum(cand) < len(lays) else None
            rec["labels"] = {"sample": [sum(cand), len(cand)], "current": None if inc is None else [sum(inc), len(inc)]}
            if inc is not None and sum(cand) < sum(inc):
                return None
            self._new_labels = {layout_key(lay): c for lay, c in zip(lays, cand)}
            return states, results
        # labels off: the v1b confirmation, on the other layouts where the current values reached the unit
        x = self.units[u]
        si, inc = x["seg"], self.sg(x["seg"])["inc"]
        states, results = list(states), list(results)
        seen = {layout_key(lay) for lay, _, _ in states}
        others = [(lay, inc[layout_key(lay)]) for lay in self.layouts
                  if layout_key(lay) not in seen and layout_key(lay) in inc]
        others = [(lay, R) for lay, R in others if self._have(R["from"]) and self.upass(R, u) is not None]
        current = [R for _, _, R in states] + [R for _, R in others]
        allowed = sum(self.upass(R, u) is not True for R in current)
        for lay, R_inc in others:
            if sum(self.upass(R, u) is not True for R in results) > allowed:
                return None
            R = self.run_segment(si, R_inc["from"], over)
            extra.append(R)
            states.append((lay, R_inc["from"], R_inc))
            results.append(R)
        rec["confirm"] = [len(extra), sum(self.upass(R, u) is True for R in extra)]
        key = lambda rs: (sum(self.upass(R, u) is True for R in rs), sum(self.progress(R, u) for R in rs))
        return (states, results) if key(results) > key(current) else None

    def commit(self, u, theta, states, results):
        """A sample replaces the current values of unit ``u``: params.json, the runs of its segment that reached the
        unit (the sample's on the compared layouts take their place), every run of the later segments, the labels."""
        x = self.units[u]
        si, inc = x["seg"], self.sg(x["seg"])["inc"]
        self._write(x["name"], theta)
        compared = {layout_key(lay) for lay, _, _ in states}
        for lk in [lk for lk, R in inc.items() if lk in compared or self.verdict(R, si, x["lo"]) is not None]:
            self._drop(inc.pop(lk)["end"])
        for (lay, _, _), R in zip(states, results):
            inc[layout_key(lay)] = R
        for j in range(si + 1, len(self.segs)):
            later = self.sg(j)["inc"]
            for R in later.values():
                self._drop(R["end"])
            later.clear()
        self.st["inc_label"] = dict(self._new_labels) if self.o["labels"] else {}
        self._new_labels = {}
        self.us(u)["commits"] += 1
        self.now[u]["commits"] += 1
        self.blocked.clear()

    # ------------------------------------------------------------------ the reply
    def checks(self) -> list:
        out = []
        for ph in self.view.phases:
            cell = self.st["agree"].get(ph["name"])
            if not ph.get("check") or cell is None:
                continue
            good = cell["passed_on_success"] + cell["failed_on_success"]
            out.append({"phase": ph["name"], "check": ph["check"], "labelled": sum(cell.values()), **cell,
                        "false_alarm_rate": round(cell["failed_on_success"] / good, 3) if good else None,
                        "advisory": ph["name"] in self.st["advisory"]})
        return out

    def report(self, stopped):
        o, rows, params = self.o, [], {}
        for u, x in enumerate(self.units):
            us, now = self.us(u), self.now[u]
            us["steps"] += now["steps"]
            us["trials"] += now["trials"]
            ok, fail = self.counts(u)
            names = self.names(u) if o["search"] else []
            best = {n: _plain(Params(self.view.params)[n]) for n in names}
            if u in self.selected:
                params.update(best)
            c = self._cost(u)
            lo, hi = self.span(u)
            owner = next((self.units[self.at[j]]["name"] for j in range(x["lo"] - 1, self.segs[x["seg"]][0] - 1, -1)
                          if self.names(self.at[j])), None) if self.covered(u) else None
            rows.append({"segment": x["name"], "unit": o["unit"], "of_segment": self.segs[x["seg"]][2],
                         "phases": [ph["name"] for ph in self.view.phases[lo:hi]],
                         **({"covered_by": owner} if owner else {}),
                         "selected": u in self.selected, "params": names, "best": best, "ok": ok, "fail": fail,
                         "pass_rate": round((ok + 1) / (ok + fail + 2), 4), "trial_cost": None if c is None else round(c, 1),
                         **now, "total_steps": us["steps"], "total_trials": us["trials"],
                         "total_generations": us["generations"], "total_commits": us["commits"]})
        not_at_rest = {self.segs[si][2]: sum(R["ok"] and R["end"] is None for R in self.known(si))
                       for si, (a, b, _) in enumerate(self.segs) if b < len(self.view.phases)}
        changed = {n: {"from": self.before[n], "to": v} for n, v in params.items() if self.before.get(n) != v}
        lab = self.st["lab"]
        reply = {"program": self.rel, "mode": self.mode, "unit": o["unit"], "allocation": o["allocation"],
                 "search": o["search"], "seed": o["seed"], "threshold": o["threshold"], "pop": o["pop"],
                 "elite": o["elite"], **({"only": o["only"]} if o["only"] else {}), "per_gen": o["per_gen"],
                 "layouts": len(self.layouts), "allowance_steps": self.limit, "spent_steps": self.charged(),
                 "stopped": stopped, "segments": rows, "passed_not_at_rest": not_at_rest,
                 "labels": {"on": o["labels"], "label_cost": o["label_cost"], "label_runs": o["label_runs"],
                            **self.lab_now, "total_runs": lab["runs"], "total_success": lab["success"],
                            "misses": lab["misses"], "audits": self.st["audits"]},
                 "checks": self.checks(), "advisory": list(self.st["advisory"]), "params": params,
                 "changed": changed, "applied": o["apply"], "notes": self.notes, "rollouts": self.ran}
        self.st["last"] = {k: reply[k] for k in ("unit", "allocation", "search", "seed", "spent_steps", "stopped",
                                                 "segments", "labels", "checks", "advisory")}
        return reply, {"history": self.history, "commits": self.commit_log}
