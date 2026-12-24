"""Drill v3 (d3): judged segment practice in the real-mode service (analysis/ideas4/IMPL_d3.md; PRACTICE.md "Drill v3 (d3)").

v3b found that a segment trial that stops at the program's own first failed check gives mostly false failures in perception
mode (the checks on a held object are computed from a partly hidden object): 11% against 81% in a whole run, 85-93% when the
same trial runs to the end and is judged from the end state. d3 changes the contract of the segment commands accordingly:

- a rollout of a segment (``stage``, ``trial``, ``practice``) runs from the stored state to the END of the segment and does not
  stop at a failed check, except at a phase marked ``"hard": true`` (whole runs are unchanged: ``on_fail`` as always);
- its outcome ``ok`` is the operator's judgement of the end state (judge.py: progress >= the segment's target and the rest
  test; priced as a label, 150 steps, recorded not budgeted), not the program's checks; every check of the program is returned
  as evidence (``checks``: phase, check, passed, value), so false alarms and misses can be counted against the judgement;
- ``stage`` keeps a state on that judgement; whole runs report ``progress`` and leave the rest states they pass (the
  judgement at a boundary) in the pool of ``practice``;
- ``practice`` is the harness's scheduler (weakest segment of the current program version, states pooled over layouts, up to
  K units) and returns a digest; ``digest`` is the same report for free. Neither changes the program or its parameters.

``tune`` and ``ledger`` are not offered (the ledger's counts come from the program's own checks).

Everything the harness reads from simulator truth stays here: replies carry ``progress`` (how many canonical moves are done),
``target``, ``rest``, ``ok``; never a pose or a tower. The judgement rows (towers included) go to ``<ledger>.d3.jsonl`` and
the truth ledger, outside the workspace.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import time
from fractions import Fraction
from pathlib import Path

from . import judge
from .practice import View, _Sink, Practice
from .units import num, parse_units, rollout_units

LABEL_JUDGE = "the operator's judgement of the end state (harness side, from the simulator; priced as a label)"
DEFAULT_UNITS = 3                  # allowance of a ``practice`` call without --units
THRESHOLD, MIN_TRIALS, PRIORITY = 0.9, 5, 3   # a segment is done above 0.9 with at least 5 trials; < 3 trials: priority
FRAMES_PER_CLUSTER = 2
STATE_KEEP = 40                    # states kept per rest boundary (the oldest are dropped)
MAKE_TRIES = 2                     # attempts to make a state for a segment before an used one is reused
LAYOUT_CAP = 2                     # trials of one segment from one layout in one practice call: at most LAYOUT_CAP x per-state
CALL_ROLLOUTS = 400                # rollouts of one practice call, at most (safety)
STAGE_DIR = "output/d3/frames/_stage"
FRAME_DIR = "output/d3/frames"


# ---------------------------------------------------------------------------- the program's version
def version_of(root) -> str:
    """A hash of the program's files (spec.json, params.json, every top-level .py): a new version when anything changes."""
    h = hashlib.sha256()
    for f in sorted(Path(root).iterdir()):
        if f.is_file() and (f.suffix == ".py" or f.name in ("spec.json", "params.json")):
            h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()[:10]


def wilson(k: int, n: int, z: float = 1.96):
    if n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)]


def is_done(n: int, k: int) -> bool:
    """A segment is done when its judged success is above THRESHOLD on at least MIN_TRIALS trials."""
    return n >= MIN_TRIALS and k / n > THRESHOLD


def choose(table, stats, blocked=()):
    """The segment ``practice --segment auto`` works on: of the segments that are not done (and not blocked), one with fewer
    than PRIORITY judged trials first (the fewest trials, then the earliest); else the lowest judged success rate, ties by
    the fewest trials, then the earliest. None when no segment is left. ``stats``: {segment name: [trials, ok]} of the
    current version of the program."""
    cands = [s for s in table if s["name"] not in blocked and not is_done(*stats[s["name"]])]
    if not cands:
        return None
    few = [s for s in cands if stats[s["name"]][0] < PRIORITY]
    if few:
        return min(few, key=lambda s: (stats[s["name"]][0], s["index"]))
    return min(cands, key=lambda s: (stats[s["name"]][1] / stats[s["name"]][0], stats[s["name"]][0], s["index"]))


# ---------------------------------------------------------------------------- the worker side
def segment_policy(prog):
    """In a judged segment rollout a phase stops the run at its failed check only when it is marked ``hard`` (the
    runtime stops at ``on_fail: abort``): every other phase continues whatever its own ``on_fail`` says."""
    for ph in prog.phases:
        ph["on_fail"] = "abort" if ph.get("hard") is True or ph.get("gate") is True else "continue"


class JudgeSink(_Sink):
    """The runtime's event sink of a d3 episode, with the harness's eyes: after every phase event the judgement of the
    scene (towers against the plan, rest test); at a rest boundary that the program has reached with the progress it
    declares, the poses to store as a state; at the first failed check the camera frames the program saw."""

    def __init__(self, table, prog, sim, rest, rax, spec):
        super().__init__(table)
        self.prog, self.sim, self.rest, self.rax, self.spec = prog, sim, rest, rax, spec
        self.task = spec["task"]
        self.samples, self.boundaries, self.fail_phase = [], {}, None
        self.after = {int(i): int(k) for i, k in spec.get("boundaries") or ()}
        self.frames = Path(spec["frames"]) if spec.get("frames") else None

    def append(self, event):
        super().append(event)
        if not (isinstance(event, dict) and event.get("event") == "phase"):
            return
        i = self.prog.phase_index[event["phase"]]
        tr = judge.truth(self.sim, self.rest)
        p = judge.progress(self.task, tr)
        self.samples.append({"phase": event["phase"], "try": int(event.get("try", 0)), "ok": bool(event["ok"]),
                             "progress": p, "rest": tr["rest"]})
        nxt = i + 1
        if nxt in self.after and tr["rest"] and p is not None and p >= self.after[nxt]:
            from . import realmode
            scene = realmode._scene(self.sim)
            base = scene.pop("hanoi_base", None)
            self.boundaries[nxt] = {"steps": int(self.sim.steps),
                                    "objects": {k: (realmode._relative(base, v) if base is not None else v)
                                                for k, v in scene.items()}}
            if __import__("os").environ.get("NEWSTRUCT_AUTODRILL")=="1":
                from .joint_return import configuration
                self.boundaries[nxt].update(robot_joints=configuration(self.sim),progress=p)
        final = event.get("retry_final", bool(event["ok"]) or
                          int(event.get("try", 0)) >= int(self.prog.phases[i].get("retries", 0)))
        if not event["ok"] and final and self.fail_phase is None and self.frames is not None:
            self.fail_phase = event["phase"]
            self._save()

    def _save(self):
        try:
            from . import realmode
            realmode._save_images(self.rax, self.frames)
        except Exception:  # a frame that cannot be saved never costs the episode
            pass

    def finish(self) -> dict:
        tr = judge.truth(self.sim, self.rest)
        if self.frames is not None and self.fail_phase is None:
            self._save()  # no check failed: the frame at the end of the rollout
        ok = [s["progress"] for s in self.samples if s["rest"] and s["progress"] is not None]
        p_end = judge.progress(self.task, tr)
        top = max(ok + ([p_end] if tr["rest"] and p_end is not None else []), default=None)
        return {"end": tr, "end_progress": p_end, "progress_max": top, "samples": self.samples,
                "boundaries": self.boundaries, "fail_phase": self.fail_phase,
                "frames": str(self.frames) if self.frames is not None and self.frames.exists() else None}


def bare_judge(spec, sim, rest) -> dict:
    """The judgement of the end scene when the program could not even be loaded (no sink was built)."""
    tr = judge.truth(sim, rest)
    p = judge.progress(spec["task"], tr)
    return {"end": tr, "end_progress": p, "progress_max": p if tr["rest"] else None, "samples": [], "boundaries": {},
            "fail_phase": None, "frames": None}


# ---------------------------------------------------------------------------- the service side
class Stop(Exception):
    """A practice call ends (the reason is the message)."""


class D3:
    """The d3 commands of one real-mode service (module docstring)."""

    def __init__(self, real):
        self.real, self.task = real, real.svc.task
        judge.refuse(self.task)
        if real.svc.units is None:
            raise ValueError("d3 counts its budget in rollout units: start the service with --unit-budget")
        self.moves = judge.n_moves(self.task)
        self.log_path = real.svc.ledger.with_name(real.svc.ledger.name + ".d3.jsonl")
        self.rows, self.uses, self.n_frame = [], {}, 0
        if self.log_path.exists():
            for line in self.log_path.read_text().splitlines():
                try:
                    self.rows.append(json.loads(line))
                except ValueError:
                    continue
            for r in self.rows:
                if r.get("state"):
                    self.uses[r["state"]] = self.uses.get(r["state"], 0) + 1
            self.n_frame = max([int(r.get("id", 0)) for r in self.rows] or [0])

    # ------------------------------------------------------------------ requests
    def program(self, req):
        svc = self.real.svc
        svc._check_program(req["program"])
        root, rel = svc.path(req["program"]), svc._rel(req["program"])
        return root, rel, View(root, rel)

    def bound(self, req) -> int:
        """Upper bound in control steps of a d3 request (stage, trial, practice, digest); validates it (nothing runs)."""
        real, cmd = self.real, req.get("cmd")
        root, rel, view = self.program(req)
        table = judge.segment_table(view, self.task) if cmd != "digest" else None
        if cmd == "digest":
            return 0
        if cmd == "stage":
            view.boundary(req.get("upto"))
            real.layout_ids(req)
            return real.bound_episode(0, True)
        if cmd == "trial":
            state = real.state(req.get("state"))
            if state["phase_index"] >= len(view.phases):
                raise ValueError(f"state {req.get('state')!r} starts after the last phase of {view.rel}")
            self.through(view, table, state["phase_index"], req.get("through"))
            runs = len(Practice._variants(None, view, req)) * max(1, int(req.get("repeat", 1)))
            if runs > 200:
                raise ValueError(f"trial: at most 200 runs per request (got {runs})")
            return runs * real.bound_episode(state["steps"], True)
        # practice
        seg = req.get("segment") or "auto"
        if seg != "auto" and seg not in {s["name"] for s in table}:
            raise KeyError(f"segment: auto or a segment named by its first phase ({', '.join(s['name'] for s in table)})")
        per = int(req.get("per_state") or 2)
        if per < 1:
            raise ValueError("per_state: at least 1")
        k = parse_units(req.get("units", DEFAULT_UNITS))
        left = real.svc.units.left()
        req["_limit_units"] = str(min(k, max(left, Fraction(0))))
        from .realmode import UNLIMITED_STEPS
        need = UNLIMITED_STEPS
        if real.svc.steps is not None:
            rest = real.svc.steps.state()["remaining_steps"]
            if rest is not None:
                need = max(0, min(need, rest))
        req["_limit"] = need
        return need

    @staticmethod
    def through(view, table, start, through):
        """(stop, label, target) of a judged trial from phase ``start``: the end of the segment, the end of the
        program, or a rest boundary; the target is the progress the scene must have at that point."""
        stop, label = Practice._through(None, view, start, through)
        moves = table[-1]["end_after"]
        if stop is None:
            return None, label, moves
        if stop >= len(view.phases):
            return stop, label, moves
        hit = [s for s in table if s["a"] == stop]
        if not hit:
            raise ValueError("d3: a trial judges the scene at a rest boundary: through is segment, end or a rest "
                             "boundary (a phase declared \"rest\": true)")
        return stop, label, hit[0]["start_after"]

    def _trim(self, idx):
        """At most STATE_KEEP stored states at a rest boundary: the oldest are dropped."""
        mine = [sid for sid, v in self.real.states.items() if v["phase_index"] == idx]
        for old in mine[:-STATE_KEEP]:
            del self.real.states[old]

    # ------------------------------------------------------------------ the log
    def _log(self, row):
        self.rows.append(row)
        with self.log_path.open("a") as f:
            f.write(json.dumps(row, default=str) + "\n")

    def _frames(self, ws: Path, record, stage: Path | None, cluster: str, seg: str):
        """Keep the staged frames of a rollout when its cluster has fewer than FRAMES_PER_CLUSTER; else drop them."""
        if stage is None or not stage.exists():
            return None
        have = sum(1 for r in self.rows if r.get("frames") and r.get("cluster") == cluster and r.get("segment") == seg
                   and r.get("program") == record["program"])
        if have >= FRAMES_PER_CLUSTER:
            shutil.rmtree(stage, ignore_errors=True)
            return None
        safe = lambda s: "".join(c if c.isalnum() or c in "-_" else "_" for c in str(s))
        dest = ws / FRAME_DIR / safe(seg) / safe(cluster) / f"t{record['id']:04d}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        shutil.move(str(stage), str(dest))
        return dest.relative_to(ws).as_posix()

    # ------------------------------------------------------------------ one judged rollout
    def rollout(self, root, rel, view, table, sid, start, stop, over, use, *, kind, store, log=False, through=None,
                target=None) -> dict:
        """Phases [start, stop) from state ``sid`` to the end, judged against ``target``; the reply row."""
        real, ws = self.real, self.real.svc.ws
        state = real.state(sid)
        n = len(view.phases)
        seg = next((s for s in table if s["a"] == start and (stop == s["b"] or (stop is None and s["b"] == n))), None)
        if target is None:
            target = seg["end_after"] if seg else table[-1]["end_after"]
        at = stop if store and stop is not None and stop < n and view.phases[stop].get("rest") is True else None
        self.n_frame += 1
        rid = self.n_frame
        stage = ws / STAGE_DIR / f"r{rid}"
        d3 = {"task": self.task, "segment": True, "judged": True, "frames": str(stage), "boundaries": []}
        res = real.episode(root, state, start, stop, early=False, over=over, store_at=at, d3=d3, log=log, why=kind)
        real._charge(use, res)
        use["restores"] += 1
        use["resets"] -= 1
        jd = res["judge"]
        j = judge.judge(self.task, jd["end"], target)
        rows = res["rows"]
        if self.task == "bimanual_block_stack6":
            # A correct pre-existing tower is not credit for a crashed/incomplete segment.
            complete = not res.get("error") and len(rows) == len(view.phases[start:stop])
            j["ok"] = bool(j["ok"] and complete)
        checks = [{"phase": nm, "check": view.phases[view.index[nm]].get("check"), "passed": bool(ok), "value": ev,
                   "steps": st, **({"tries": tr} if tr > 1 else {})} for nm, ok, st, tr, ev in rows]
        first = next((c["phase"] for c in checks if not c["passed"]), None)
        out = {"ok": j["ok"], "progress": j["progress"], "target": target, "rest": j["rest"], "checks": checks,
               "first_failed_check": first, "steps": res["steps"], "observations": res["observes"],
               "charge": res["charge"], "charged_steps": res["charged"], "units": num(res["units"])}
        if self.task == "bimanual_block_stack6":
            out.update(static=jd["end"]["static"], hands_clear=jd["end"]["hands_clear"],
                       completed_segment=complete)
        if res["ended"]:
            out["time_limit"] = True
        if res.get("error"):
            out["error"] = res["error"]
        if log:
            out["log"] = res.get("log")
        covers = seg["name"] if seg else None
        if j["ok"]:
            cluster = ("false_alarm:" + first) if first else None
        else:
            cluster = "failure:" + (first or "no check failed")
        rec = {"t": time.time(), "id": rid, "kind": kind, "program": rel, "version": version_of(root), "segment": covers,
               "start": start, "stop": stop, "state": sid, "layout": state["layout_id"], "override": bool(over),
               "ok": j["ok"], "progress": j["progress"], "target": target, "rest": j["rest"], "checks": checks,
               "first_failed_check": first, "error": res.get("error"), "units": num(res["units"]),
               "charge": res["charge"], "cluster": cluster}
        frames = self._frames(ws, rec, Path(jd["frames"]) if jd.get("frames") else None, cluster, covers) \
            if cluster and covers else None
        if not cluster or not covers:
            shutil.rmtree(stage, ignore_errors=True)
        if frames:
            out["frames"] = frames
            rec["frames"] = frames
        self.uses[sid] = self.uses.get(sid, 0) + 1
        if at is not None and j["ok"]:
            rest = res.get("rest") or {"ok": False, "reason": "the episode had ended"}
            if rest["ok"]:
                chain = list(state["chain"]) + [(nm, view.code[view.index[nm]],
                                                 {p: view.value(p, over) for p in res["reads"].get(nm, ())})
                                                for nm, *_ in rows]
                new = real._put_state(state["layout_id"], at, state["steps"] + res["steps"], res["_objects"], chain,
                                      {"cmd": kind, "from": sid, "params": over or None})
                out.update(state=new, stored=True)
                rec["stored"] = new
                self._trim(at)
            else:
                out.update(stored=False, reason="not at rest: " + str(rest["reason"]))
        elif at is not None:
            out.update(stored=False, reason=f"judged not done (progress {j['progress']}, target {target}, "
                                            f"{'at rest' if j['rest'] else 'not at rest'})")
        self._log(rec)
        out["_rec"] = rec
        return out

    # ------------------------------------------------------------------ the commands
    def stage(self, req, use) -> dict:
        real = self.real
        root, rel, view = self.program(req)
        table = judge.segment_table(view, self.task)
        index = view.boundary(req.get("upto"))
        lid = real.layout_ids(req)[0]
        sid = real.initial(lid)
        reply = {"program": rel, "phase": view.phases[index]["name"], "layout": lid, "rollouts": 0}
        if index == 0:
            return {**reply, "steps": 0, "checks": [], "stored": True, "state": sid, "charged": 0, "progress": 0,
                    "target": 0, "ok": True}
        target = next(s for s in table if s["a"] == index)["start_after"]
        row = self.rollout(root, rel, view, table, sid, 0, index, None, use, kind="stage", store=True,
                           log=bool(req.get("log")), target=target)
        row.pop("_rec", None)
        reply.update(rollouts=1, **row)
        return reply

    def trial(self, req, use) -> dict:
        real = self.real
        root, rel, view = self.program(req)
        table = judge.segment_table(view, self.task)
        sid = req.get("state")
        state = real.state(sid)
        start = state["phase_index"]
        stop, label, target = self.through(view, table, start, req.get("through"))
        overs = Practice._variants(None, view, req)
        repeat = max(1, int(req.get("repeat", 1)))
        rows = []
        for vi, over in enumerate(overs):
            for r in range(repeat):
                row = self.rollout(root, rel, view, table, sid, start, stop, over or None, use, kind="trial",
                                   store=req.get("store", True) and r == 0, log=bool(req.get("log")), target=target)
                row.pop("_rec", None)
                rows.append({**({"variant": vi, "params": over} if req.get("variants") else {}),
                             **({"repeat": r} if repeat > 1 else {}), **row})
        return {"program": rel, "state": sid, "phase": view.phases[start]["name"], "through": label,
                "target": target, "stale": Practice.stale(None, view, state), "layout": state["layout_id"],
                "trials": rows, "passed": sum(bool(r["ok"]) for r in rows), "steps": sum(r["steps"] for r in rows),
                "rollouts": len(rows)}

    # ------------------------------------------------------------------ whole runs
    def whole_spec(self, root, rel):
        """The d3 job of a whole run: the task and, when the program declares its boundaries, the harvest points."""
        spec = {"task": self.task, "segment": False, "judged": False, "frames": None, "boundaries": []}
        try:
            view = View(root, rel)
            table = judge.segment_table(view, self.task)
            spec["boundaries"] = [(s["a"], s["start_after"]) for s in table if s["a"] > 0]
        except Exception:
            pass
        return spec

    def whole(self, root, rel, view, lid, over, res, label, use) -> dict:
        """Row additions of a whole run (progress, the funnel's data) and the states it passed."""
        jd = res["judge"]
        extra = {"progress": jd["progress_max"], "progress_end": jd["end_progress"]}
        harvested = []
        names = [p["name"] for p in view.phases]
        for idx, b in sorted((int(i), b) for i, b in (jd.get("boundaries") or {}).items()):
            rows = res["rows"]
            if [r[0] for r in rows[:idx]] != names[:idx]:
                continue
            chain = [(nm, view.code[view.index[nm]], {p: view.value(p, over) for p in res["reads"].get(nm, ())})
                     for nm, *_ in rows[:idx]]
            metadata={"cmd": "run", "params": over or None}
            if b.get("robot_joints"):
                from .autodrill import fingerprint
                metadata.update(autodrill_compatible=True,program_hash=fingerprint(root),rest=True,progress=b["progress"])
            sid = self.real._put_state(lid, idx, b["steps"], b["objects"], chain,
                                       metadata,robot_joints=b.get("robot_joints"))
            harvested.append(sid)
            self._trim(idx)
        rec = {"t": time.time(), "kind": "whole", "program": rel, "version": version_of(root), "layout": lid,
               "override": bool(over), "progress": jd["progress_max"], "progress_end": jd["end_progress"],
               "first_failure": res["first_failure"], "label": res.get("label") if label else None,
               "units": num(res["units"]), "charge": res["charge"], "harvested": len(harvested)}
        self._log(rec)
        return extra

    # ------------------------------------------------------------------ statistics
    def current(self, rel, version):
        return [r for r in self.rows if r.get("program") == rel and r.get("version") == version]

    def stats(self, rel, version, table) -> dict:
        out = {s["name"]: [0, 0] for s in table}
        for r in self.current(rel, version):
            if r.get("kind") != "whole" and r.get("segment") in out and not r.get("override"):
                out[r["segment"]][0] += 1
                out[r["segment"]][1] += bool(r["ok"])
        return out

    done = staticmethod(is_done)

    # ------------------------------------------------------------------ practice
    def practice(self, req, use) -> dict:
        from fractions import Fraction as F
        real = self.real
        root, rel, view = self.program(req)
        table = judge.segment_table(view, self.task)
        version = version_of(root)
        limit_u = F(req.pop("_limit_units"))
        limit_s = int(req.pop("_limit"))
        seg_arg = req.get("segment") or "auto"
        per_state = int(req.get("per_state") or 2)
        seed = int(req.get("seed", 0))
        names = {s["name"]: s for s in table}
        n_rollouts, trials, blocked, calls, lay_calls = 0, [], set(), {}, {}
        layout_cap = LAYOUT_CAP * per_state  # judged trials of one segment from one layout in this call, at most
        k_layout = [1 + max([int(str(r["layout"]).split("-")[1]) for r in self.rows
                             if str(r.get("layout", "")).startswith(f"L{seed}-") and r.get("made")] or [-1])]
        stopped = None

        def spent_steps():
            return use["steps"] + use["label_steps"] + use["operator_steps"] + use["observe_steps"]

        def admit(units, start):
            if use["units"] + units > limit_u:
                raise Stop("allowance")
            if real.bound_episode(start, True) > limit_s - spent_steps():
                raise Stop("step allowance")

        def run(sid, s, store=True):
            """One judged trial of segment ``s`` from ``sid``; recorded in ``trials``."""
            nonlocal n_rollouts
            if n_rollouts >= CALL_ROLLOUTS:
                raise Stop("rollout cap of one call")
            st = real.state(sid)
            admit(rollout_units(s["a"], s["b"], len(view.phases)), st["steps"])
            row = self.rollout(root, rel, view, table, sid, s["a"], s["b"], None, use, kind="practice", store=store,
                               target=s["end_after"])
            rec = row.pop("_rec")
            n_rollouts += 1
            calls[sid] = calls.get(sid, 0) + 1
            lay_calls[(s["index"], st["layout_id"])] = lay_calls.get((s["index"], st["layout_id"]), 0) + 1
            trials.append({"segment": s["name"], "state": sid, "layout": st["layout_id"], "ok": row["ok"],
                           "progress": row["progress"], "target": row["target"],
                           "first_failed_check": row["first_failed_check"], "units": row["units"],
                           "steps": row["steps"], **({"stored_state": row["state"]} if row.get("stored") else {}),
                           **({"error": row["error"]} if row.get("error") else {})})
            return row

        def pool(s):
            return [(sid, v) for sid, v in real.states.items() if v["phase_index"] == s["a"]
                    and not Practice.stale(None, view, v) and v["layout_id"] is not None]

        def initial():
            lid = f"L{seed}-{k_layout[0]}"
            k_layout[0] += 1
            real.layout_ids({"layout": lid})
            sid = real.initial(lid)
            self._log({"t": time.time(), "kind": "made", "program": rel, "version": version, "layout": lid, "made": True,
                       "state": sid})
            return sid

        def obtain(s, depth=0):
            """A state at the start of segment ``s``: an unexhausted one of the pool, else a new one (segment 0: a new
            layout, free; later: a judged trial of the previous segment that stores it), else the least used."""
            for _ in range(MAKE_TRIES + 1):
                have = pool(s)
                fresh = [(sid, v) for sid, v in have if calls.get(sid, 0) < per_state
                         and lay_calls.get((s["index"], v["layout_id"]), 0) < layout_cap]
                if fresh:
                    return min(fresh, key=lambda x: (self.uses.get(x[0], 0), x[0]))[0]
                if _ == MAKE_TRIES:
                    break
                if s["index"] == 0:
                    return initial()
                prev = table[s["index"] - 1]
                src = obtain(prev, depth + 1)
                if src is None:
                    return None
                row = run(src, prev, store=True)
                if row.get("stored"):
                    return row["state"]
            have = pool(s)
            return min(have, key=lambda x: (self.uses.get(x[0], 0), x[0]))[0] if have else None

        try:
            while True:
                stats = self.stats(rel, version, table)
                if seg_arg == "auto":
                    s = choose(table, stats, blocked)
                    if s is None:
                        stopped = ("every segment above the threshold" if not blocked
                                   else "no state could be made for: " + ", ".join(sorted(blocked)))
                        break
                else:
                    s = names[seg_arg]
                    if self.done(*stats[s["name"]]):
                        stopped = f"segment {s['name']} above the threshold"
                        break
                    if s["name"] in blocked:
                        stopped = f"no state could be made for: {s['name']}"
                        break
                sid = obtain(s)
                if sid is None:
                    blocked.add(s["name"])
                    continue
                for _ in range(per_state):
                    run(sid, s)
                    stats = self.stats(rel, version, table)
                    if self.done(*stats[s["name"]]):
                        break
        except Stop as e:
            stopped = str(e)
        reply = {"program": rel, "version": version, "segment": seg_arg, "per_state": per_state,
                 "allowance_units": num(limit_u), "spent_units": num(use["units"]),
                 "stopped": stopped, "trials": trials, "rollouts": len(trials)}
        reply["digest"] = self.digest(root, rel, view, table, extra_units=use["units"])
        return reply

    # ------------------------------------------------------------------ digest
    def digest(self, root, rel, view, table, extra_units=Fraction(0)) -> dict:
        real = self.real
        version = version_of(root)
        rows = self.current(rel, version)
        judged = [r for r in rows if r.get("kind") != "whole" and r.get("kind") != "made" and not r.get("override")]
        segs = []
        for s in table:
            mine = [r for r in judged if r.get("segment") == s["name"]]
            n, k = len(mine), sum(bool(r["ok"]) for r in mine)
            checks = {}
            for r in mine:
                for c in r["checks"]:
                    d = checks.setdefault(c["phase"], {"phase": c["phase"], "check": c["check"], "ran": 0, "failed": 0,
                                                       "false_alarms": 0, "misses": 0})
                    d["ran"] += 1
                    d["failed"] += not c["passed"]
                    d["false_alarms"] += (not c["passed"]) and bool(r["ok"])
                    d["misses"] += c["passed"] and not r["ok"]
            hist = {}
            for r in mine:
                if not r["ok"]:
                    key = r["first_failed_check"] or "no check failed"
                    hist[key] = hist.get(key, 0) + 1
            states = [{"state": sid, "layout": v["layout_id"], "uses": self.uses.get(sid, 0),
                       "from": v["created_by"].get("cmd")} for sid, v in real.states.items()
                      if v["phase_index"] == s["a"] and not Practice.stale(None, view, v)]
            segs.append({"segment": s["name"], "from_move": s["start_after"], "to_move": s["end_after"],
                         "judged_trials": n, "judged_ok": k, "rate": round(k / n, 3) if n else None,
                         "interval95": wilson(k, n), "above_threshold": self.done(n, k),
                         "first_failed_check_of_judged_failures": hist,
                         "checks": [{**c, "false_alarm_rate": round(c["false_alarms"] / max(1, k), 3) if k else None}
                                    for c in checks.values()],
                         "judged_ok_runs_with_a_failed_check": sum(1 for r in mine if r["ok"] and r["first_failed_check"]),
                         "states": {"usable": len(states), "list": states[-8:]}})
        whole = [r for r in rows if r.get("kind") == "whole" and not r.get("override")]
        moves = table[-1]["end_after"]
        funnel = {"whole_runs": len(whole), "moves": [], "labelled": sum(r.get("label") is not None for r in whole),
                  "labelled_true": sum(bool(r.get("label")) for r in whole)}
        for m in range(1, moves + 1):
            reached = sum(1 for r in whole if (r["progress"] if r["progress"] is not None else -1) >= m - 1)
            done = sum(1 for r in whole if (r["progress"] if r["progress"] is not None else -1) >= m)
            funnel["moves"].append({"move": m, "reached": reached, "completed": done,
                                    "rate": round(done / reached, 3) if reached else None})
        clusters = {}
        for r in rows:
            if r.get("frames"):
                clusters.setdefault(f"{r['segment']} / {r['cluster']}", []).append(
                    {"dir": r["frames"], "trial": r["id"], "ok": r["ok"], "progress": r["progress"],
                     "first_failed_check": r["first_failed_check"],
                     "value": next((c["value"] for c in r["checks"] if c["phase"] == r["first_failed_check"]), None)})
        charge = {"motion": 0, "operator": 0, "observe": 0, "label": 0}
        for r in self.rows:
            for k, v in (r.get("charge") or {}).items():
                charge[k] = charge.get(k, 0) + int(v)
        u = real.svc.units
        used = u.used + Fraction(extra_units)  # what earlier requests used plus what this request has used so far
        vers = {}
        for r in self.rows:
            if r.get("program") == rel and r.get("kind") not in ("whole", "made") and not r.get("override") and r.get("segment"):
                v = vers.setdefault(r["version"], [0, 0, r["t"]])
                v[0] += 1
                v[1] += bool(r["ok"])
        return {"program": rel, "version": version, "judgement": LABEL_JUDGE, "moves": moves,
                "segments": segs, "funnel_whole_runs": funnel,
                "frames": {k: v for k, v in sorted(clusters.items())},
                "versions": [{"version": v, "judged_trials": a, "judged_ok": b, "current": v == version}
                             for v, (a, b, _) in sorted(vers.items(), key=lambda kv: kv[1][2])],
                "budget": {"total_units": num(u.total), "used_units": num(used), "remaining_units": num(u.total - used)},
                "time_record_steps": {**charge, "total": sum(charge.values())}}

    def digest_command(self, req) -> dict:
        root, rel, view = self.program(req)
        table = judge.segment_table(view, self.task)
        return {**self.digest(root, rel, view, table), "rollouts": 0}
