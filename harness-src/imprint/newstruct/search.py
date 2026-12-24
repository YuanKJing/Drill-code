"""Hard-phase search of the inner loop (DESIGN.md steps ④ and ⑤).

``cem_phase``: from a snapshot taken at the start of one hard phase, sample that phase's ``search`` parameters from
the prior (mean = current value, std = params.json ``std``, clipped to ``range``), score each sample with the
program's own cost and check, keep elites, repeat. Early stop as RAPID: once the best sample passes the check and the
best cost has not improved for ``patience`` iterations. Easy phases are never sampled.

``solve_layout``: run a program on one layout phase by phase; a hard phase that fails its check is searched from its
start snapshot; the found offset Δθ (best - prior mean) is kept for the residual library and the episode continues
from the solved phase. ``sensitivity``: success of each phase when its parameters are perturbed around the prior
(which phases are hard).

``solve_many``: ``solve_layout`` over many layouts in parallel worker processes (one Sim per worker), spawned per
request or kept across requests in a ``Pool`` (the service's default).
"""
from __future__ import annotations

import multiprocessing as mp
import sys
import threading
import time

import numpy as np

from .robot import EpisodeEnded, SimRobot
from .runtime import Program, cost_of, log, run_phase
from .sim import Sim

BIG = 1e6


def _prior(prog: Program, names, base_over: dict):
    mean, std, lo, hi = {}, {}, {}, {}
    P = prog.P(base_over)
    for n in names:
        row = prog.params[n]
        mean[n] = np.asarray(P[n], float)
        std[n] = np.broadcast_to(np.asarray(row.get("std", 0.0), float), mean[n].shape).copy()
        r = row.get("range") or (-np.inf, np.inf)
        lo[n], hi[n] = np.broadcast_to(r[0], mean[n].shape), np.broadcast_to(r[1], mean[n].shape)
    return mean, std, lo, hi


def _episode_at(sim: Sim, robot: SimRobot, snap, cmd):
    sim.restore(snap)
    robot.cmd = cmd.copy()
    robot.ended, robot.complete = False, False


def score_phase(prog, sim, robot, phase, world0, P):
    """One rollout of ``phase`` from the current state: (cost, ok, evidence, world_after)."""
    robot.trace = []
    try:
        ok, ev, world = run_phase(prog, robot, phase, world0, P)
    except EpisodeEnded as e:
        ok, ev, world = bool(robot.complete), {"episode_ended": str(e)}, robot.world()
    cost = cost_of(prog, phase, robot.trace, world0, P)
    cost = (0.0 if ok else BIG) if cost is None else cost
    robot.trace = None
    return cost, ok, ev, world


def cem_phase(prog: Program, sim: Sim, robot: SimRobot, phase: dict, world0, base_over: dict,
              pop: int = 24, elite: int = 6, iters: int = 8, patience: int = 2, min_iters: int = 2,
              rng=None, std_floor: float = 0.05):
    """CEM over ``phase['search']`` from the current sim state. Leaves the sim at the start state.
    Returns {best: {param: value}, cost, ok, rollouts, iters, history}."""
    rng = rng or np.random.default_rng(0)
    names = phase.get("search", [])
    snap, cmd = sim.snapshot(), robot.cmd.copy()
    mean, std, lo, hi = _prior(prog, names, base_over)
    std0 = {n: std[n].copy() for n in names}
    best = {"theta": {n: mean[n].copy() for n in names}, "cost": np.inf, "ok": False}
    hist, n_roll, since = [], 0, 0
    for it in range(iters):
        samples = [{n: mean[n].copy() for n in names}] if it == 0 else []  # the prior mean is scored first
        while len(samples) < pop:
            samples.append({n: np.clip(rng.normal(mean[n], std[n]), lo[n], hi[n]) for n in names})
        scored = []
        for th in samples:
            _episode_at(sim, robot, snap, cmd)
            cost, ok, ev, _ = score_phase(prog, sim, robot, phase, world0, prog.P({**base_over, **th}))
            n_roll += 1
            scored.append((cost - (0.5 * abs(cost) + 1.0 if ok else 0.0), cost, ok, th))  # passing samples rank first
        scored.sort(key=lambda s: s[0])
        top = scored[0]
        improved = top[0] < (best.get("rank", np.inf) - 1e-9)
        if improved:
            best = {"theta": top[3], "cost": top[1], "ok": top[2], "rank": top[0]}
        since = 0 if improved else since + 1
        passing = [s for s in scored if s[2]]
        # once at least two samples pass, only passing samples are elites (a few passes among many low-cost
        # failures would otherwise pull the mean back into the failing region)
        el = [s[3] for s in (passing[:elite] if len(passing) >= 2 else scored[:elite])]
        for n in names:
            arr = np.stack([np.asarray(e[n], float) for e in el])
            mean[n] = arr.mean(0)
            std[n] = np.maximum(arr.std(0), std_floor * std0[n])
        hist.append({"iter": it, "best_cost": float(best["cost"]), "best_ok": bool(best["ok"]),
                     "ok_frac": float(np.mean([s[2] for s in scored]))})
        if best["ok"] and it + 1 >= min_iters and since >= patience:
            break
    _episode_at(sim, robot, snap, cmd)
    return {"best": {n: np.asarray(v, float).tolist() for n, v in best["theta"].items()}, "cost": float(best["cost"]),
            "ok": bool(best["ok"]), "rollouts": n_roll, "iters": len(hist), "history": hist}


def solve_layout(prog: Program, sim: Sim, layout: dict, base_over: dict | None = None, search: bool = True,
                 cem_kw: dict | None = None, rng=None, sink=None) -> dict:
    """Run ``prog`` on ``layout``; search every failing hard phase. Returns per-phase results, the residuals
    (best - prior mean of each searched parameter) and the official outcome."""
    base_over = dict(base_over or {})
    sim.reset(layout)
    robot = SimRobot(sim)
    robot.begin()
    world = robot.world()
    out = {"layout": layout, "phases": [], "delta": {}, "rollouts": 0, "first_failure": None,
           "world0": {k: v.tolist() for k, v in world.items() if isinstance(v, np.ndarray)}}
    t0 = time.time()
    try:
        for ph in prog.phases:
            snap, cmd = sim.snapshot(), robot.cmd.copy()
            cost, ok, ev, world_after = score_phase(prog, sim, robot, ph, world, prog.P(base_over))
            rec = {"name": ph["name"], "nominal_ok": ok, "nominal_cost": cost, "searched": False}
            out["rollouts"] += 1
            if not ok and search and ph.get("hard") and ph.get("search"):
                _episode_at(sim, robot, snap, cmd)
                res = cem_phase(prog, sim, robot, ph, world, base_over, rng=rng, **(cem_kw or {}))
                out["rollouts"] += res["rollouts"]
                mean, _, _, _ = _prior(prog, res["best"].keys(), base_over)
                d = {n: (np.asarray(v) - mean[n]).tolist() for n, v in res["best"].items()}
                out["delta"][ph["name"]] = d
                base_over = {**base_over, **res["best"]}
                _episode_at(sim, robot, snap, cmd)
                cost, ok, ev, world_after = score_phase(prog, sim, robot, ph, world, prog.P(base_over))
                rec.update(searched=True, ok=ok, cost=cost, cem={k: res[k] for k in ("rollouts", "iters", "history")})
            rec["ok"] = rec.get("ok", ok)
            rec["evidence"] = ev
            out["phases"].append(rec)
            world = world_after
            if not rec["ok"]:
                out["first_failure"] = ph["name"]
                break
        if not robot.ended and out["first_failure"] is None:
            robot.hold(min(80, robot.remaining))
    except EpisodeEnded:
        pass
    out["official_success"] = bool(robot.complete)
    out["steps"] = sim.steps
    out["seconds"] = round(time.time() - t0, 1)
    log({"event": "solve_layout", **{k: out[k] for k in ("layout", "first_failure", "official_success", "rollouts",
                                                         "steps", "seconds")}}, sink)
    return out


def sensitivity(prog: Program, sim: Sim, layouts, scale: float = 1.0, samples: int = 8, rng=None) -> dict:
    """Per phase with search parameters: pass rate when its parameters are drawn from N(prior, scale*std), the
    earlier phases run at the prior. Low pass rate = a hard phase."""
    rng = rng or np.random.default_rng(0)
    rates = {}
    for ph in prog.phases:
        names = ph.get("search") or []
        if not names:
            continue
        passed = total = 0
        for lay in layouts:
            sim.reset(lay)
            robot = SimRobot(sim)
            robot.begin()
            world = robot.world()
            try:
                for prev in prog.phases[:prog.phase_index[ph["name"]]]:
                    ok, _, world = run_phase(prog, robot, prev, world, prog.P())
                    if not ok:
                        raise EpisodeEnded("prefix failed")
            except EpisodeEnded:
                continue
            snap, cmd = sim.snapshot(), robot.cmd.copy()
            mean, std, lo, hi = _prior(prog, names, {})
            for _ in range(samples):
                th = {n: np.clip(rng.normal(mean[n], scale * std[n]), lo[n], hi[n]) for n in names}
                _episode_at(sim, robot, snap, cmd)
                _, ok, _, _ = score_phase(prog, sim, robot, ph, world, prog.P(th))
                passed += ok
                total += 1
        rates[ph["name"]] = {"pass_rate": passed / total if total else None, "n": total}
    return rates


# ---------------------------------------------------------------------------- parallel
def _solve_worker_main(task, prog_path, guard_workspace, jobs, results):
    """One solve worker: its simulator and program live in this frame only (nothing reachable from module globals),
    behind the guard when ``guard_workspace`` is given (the service's workers)."""
    if guard_workspace:
        from .guard import install
        install(guard_workspace)
    try:
        sim, prog = Sim(task), Program(prog_path)
    except Exception as e:
        results.put((None, f"{type(e).__name__}: {e}"))
        return
    while True:
        job = jobs.get()
        if job is None:
            return
        i, (layout, base_over, search, cem_kw, seed) = job
        try:
            res = solve_layout(prog, sim, layout, base_over, search, cem_kw, np.random.default_rng(seed), sink=[])
        except Exception as e:
            res = f"{type(e).__name__}: {e}"
        results.put((i, res))


def run_job(sim: Sim, job: dict) -> dict:
    """One plain episode (no search) of ``job``: {program, layout, params, library, log}. A fresh Program per job,
    so module state of the blocks never carries over between episodes."""
    from .library import Library
    from .runtime import run
    prog = Program(job["program"])
    over = job.get("params") or {}
    unknown = sorted(set(over) - set(prog.params))
    if unknown:
        raise KeyError(f"params not in params.json: {unknown}")
    sim.reset(job.get("layout"))
    robot = SimRobot(sim)
    sink = []
    lib = Library.load(job["library"]) if job.get("library") else None
    t0 = time.time()
    out = run(prog, robot, prog.P(over), sink=sink, library=lib)
    res = {"layout": sim.layout, "first_failure": out["first_failure"], "success": out["success"],
           "official_success": out["official_success"], "steps": out["steps"],
           "phases": [[p["name"], p["ok"]] for p in out["phases"]], "seconds": round(time.time() - t0, 1)}
    if job.get("log"):
        res["log"] = sink
    if job.get("practice"):  # the service in practice mode: per-phase steps for its ledger and step budget
        from .practice import phase_rows
        res["_practice"] = {"steps": sim.steps, "began": True, "phases": phase_rows(sink),
                            "official": out["official_success"]}
    return res


def _job_error(sim, spec, e, episodes0) -> dict:
    """The result of a job that raised (the service strips ``_practice``: the steps the job simulated before)."""
    res = {"error": f"{type(e).__name__}: {e}", "layout": spec.get("layout")}
    if spec.get("practice"):
        began = sim.episodes != episodes0
        res["_practice"] = {"steps": sim.steps if began else 0, "began": began}
    return res


def _run_worker_main(task, guard_workspace, jobs, results):
    """One batch worker: plain episodes of the jobs it takes; an error fails that job only."""
    if guard_workspace:
        from .guard import install
        install(guard_workspace)
    try:
        sim = Sim(task)
    except Exception as e:
        results.put((None, f"{type(e).__name__}: {e}"))
        return
    while True:
        job = jobs.get()
        if job is None:
            return
        i, spec = job
        episodes0 = sim.episodes
        try:
            res = run_job(sim, spec)
        except Exception as e:
            res = _job_error(sim, spec, e, episodes0)
        results.put((i, res))


def _parallel(target, args, payloads, workers, guard, what):
    """``target(*args, guard, jobs, results)`` in ``workers`` spawned processes over ``payloads``; returns the results
    in order (a worker's own error string where it could not start). ``guard``: the workspace whose programs the
    workers' guard confines (the service passes its own)."""
    import os
    import queue
    if guard:  # a spawned worker takes the parent's sys.path: never one into the program's workspace
        ws = os.path.realpath(guard) + os.sep
        sys.path[:] = [e for e in sys.path if not os.path.realpath(e or ".").startswith(ws)]
    ctx = mp.get_context("spawn")
    jobs, results = ctx.Queue(), ctx.Queue()
    n = len(payloads)
    workers = max(1, min(int(workers), n))
    for i, p in enumerate(payloads):
        jobs.put((i, p))
    for _ in range(workers):
        jobs.put(None)
    procs = [ctx.Process(target=target, args=(*args, guard, jobs, results), daemon=True) for _ in range(workers)]
    for proc in procs:
        proc.start()
    out = [None] * n
    try:
        done = 0
        while done < n:
            try:
                i, res = results.get(timeout=5)
            except queue.Empty:
                if not any(proc.is_alive() for proc in procs):
                    raise RuntimeError(f"{what} workers exited with {n - done} jobs not done")
                continue
            if i is None:
                raise RuntimeError(res)
            out[i] = res
            done += 1
        return out
    finally:
        for proc in procs:
            proc.join(timeout=2)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=5)


# ---------------------------------------------------------------------------- persistent pool
def _fingerprint(sim) -> dict:
    """Identity of every attribute of the classes a pooled worker keeps across jobs: newstruct's own modules and the
    official env's class chain. A persistent worker must not carry a rebinding from one program into the next."""
    import inspect
    classes = []
    for name, mod in list(sys.modules.items()):
        if mod is not None and (name == "newstruct" or name.startswith("newstruct.")):
            classes += [c for c in vars(mod).values() if inspect.isclass(c) and c.__module__ == name]
    classes += list(type(sim.raw).__mro__) + list(type(sim.env).__mro__)
    return {(c.__module__, c.__qualname__, id(c)): {k: id(v) for k, v in vars(c).items()} for c in classes}


def _tampered(clean: dict, sim) -> bool:
    """A class of ``clean`` gained, lost or rebound an attribute (classes first imported later are not compared)."""
    now = _fingerprint(sim)
    return any(now.get(key) != attrs for key, attrs in clean.items())


def _pool_worker_main(task, guard_workspace, jobs, results, parent_pid):
    """A pool worker: one Sim for its whole life, held in this frame only (as in the per-request workers), behind the
    guard; it serves the jobs of one request at a time. At a request's first job it re-seeds the global RNGs to where
    ``Sim(task)`` leaves them and (solve) loads the request's program, so a request sees exactly what freshly spawned
    workers would. Exits when the service process is gone."""
    import os
    import queue
    if guard_workspace:
        from .guard import install
        install(guard_workspace)
    try:
        sim = Sim(task)
    except Exception as e:
        results.put((None, None, f"{type(e).__name__}: {e}"))
        return
    rid, prog, prog_err = None, None, None
    from . import library, runtime  # noqa: F401  (imported by the jobs anyway; part of the clean fingerprint)
    clean = _fingerprint(sim)
    while True:
        try:
            msg = jobs.get(timeout=5)
        except queue.Empty:
            if os.getppid() != parent_pid:
                return
            continue
        if msg is None:
            return
        req, kind, args, i, payload = msg
        if req != rid:  # first job of a new request in this worker
            rid, prog, prog_err = req, None, None
            sim.reseed()
            if kind == "solve":
                try:
                    prog = Program(args[0])
                except Exception as e:
                    prog_err = f"{type(e).__name__}: {e}"
        if prog_err is not None:
            results.put((req, None, prog_err))
            continue
        if kind == "solve":
            layout, base_over, search, cem_kw, seed = payload
            try:
                res = solve_layout(prog, sim, layout, base_over, search, cem_kw, np.random.default_rng(seed), sink=[])
            except Exception as e:
                res = f"{type(e).__name__}: {e}"
        else:
            episodes0 = sim.episodes
            try:
                res = run_job(sim, payload)
            except Exception as e:
                res = _job_error(sim, payload, e, episodes0)
        if _tampered(clean, sim):  # program code rebound a method of a class we run (guard.py cannot see it)
            msg = "integrity: a program changed a class of the simulator or runtime; this worker exits"
            results.put((req, i, msg if kind == "solve" else {"error": msg, "layout": payload.get("layout")}))
            return
        results.put((req, i, res))


class Pool:
    """Worker processes kept across requests (the service holds two, one per concurrent pooled request), so a
    request does not pay for spawning interpreters, importing the simulator and building a Sim in every worker.
    Results equal those of ``_parallel``'s fresh workers for the same job-to-worker assignment: each worker re-seeds
    the global RNGs at its first job of every request (``_pool_worker_main``). Any failure (a worker died, an
    exception while waiting) closes the pool; the next request starts a new one."""

    def __init__(self, task, workers=8, guard=None):
        self.task, self.workers, self.guard = task, max(1, int(workers)), guard
        self.procs, self.jobs, self.results, self.rid = [], None, None, 0
        self.lock = threading.Lock()

    def _start(self):
        import os
        if self.guard:  # as _parallel: a spawned worker takes the parent's sys.path, never one into the workspace
            ws = os.path.realpath(self.guard) + os.sep
            sys.path[:] = [e for e in sys.path if not os.path.realpath(e or ".").startswith(ws)]
        ctx = mp.get_context("spawn")
        self.jobs, self.results = ctx.Queue(), ctx.Queue()
        self.procs = [ctx.Process(target=_pool_worker_main, daemon=True,
                                  args=(self.task, self.guard, self.jobs, self.results, os.getpid()))
                      for _ in range(self.workers)]
        for proc in self.procs:
            proc.start()

    def map(self, kind, args, payloads, what):
        """Results of ``payloads`` in order (kind "run": ``run_job`` dicts; "solve": ``solve_layout`` results, args =
        (program path,)); a job's own error is its result, a worker that cannot start fails the request."""
        import queue
        with self.lock:
            if not self.procs or not all(p.is_alive() for p in self.procs):
                self.close()
                self._start()
            self.rid += 1
            rid, n = self.rid, len(payloads)
            for i, p in enumerate(payloads):
                self.jobs.put((rid, kind, args, i, p))
            out, done, ok = [None] * n, 0, False
            try:
                while done < n:
                    try:
                        r, i, res = self.results.get(timeout=5)
                    except queue.Empty:
                        if not all(p.is_alive() for p in self.procs):
                            raise RuntimeError(f"{what} workers exited with {n - done} jobs not done")
                        continue
                    if i is None:
                        raise RuntimeError(res)
                    if r != rid:
                        continue
                    out[i] = res
                    done += 1
                ok = True
                return out
            finally:
                if not ok:
                    self.close()

    def close(self):
        procs, self.procs = self.procs, []
        for _ in procs:
            try:
                self.jobs.put(None)
            except Exception:
                pass
        for proc in procs:
            proc.join(timeout=2)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=5)


def _pooled(pool, task, guard):
    if pool.task != task or pool.guard != guard:
        raise ValueError(f"pool is for {pool.task} / {pool.guard}, not {task} / {guard}")
    return pool


def solve_many(task, prog_path, layouts, base_over=None, search=True, cem_kw=None, workers=8, seed=0,
               guard=None, pool: Pool | None = None) -> list:
    """``solve_layout`` on every layout in ``workers`` spawned processes (or the persistent ``pool``); the first
    error is raised."""
    if not layouts:
        return []
    payloads = [(lay, base_over, search, cem_kw, seed + i) for i, lay in enumerate(layouts)]
    if pool is not None:
        out = _pooled(pool, task, guard).map("solve", (str(prog_path),), payloads, "solve")
    else:
        out = _parallel(_solve_worker_main, (task, str(prog_path)), payloads, workers, guard, "solve")
    for i, res in enumerate(out):
        if isinstance(res, str):
            raise RuntimeError(f"layout {i}: {res}")
    return out


def run_many(task, jobs, workers=8, guard=None, pool: Pool | None = None) -> list:
    """``run_job`` on every job in ``workers`` spawned processes or the persistent ``pool`` (programs and parameter
    variants may differ)."""
    if not jobs:
        return []
    if pool is not None:
        return _pooled(pool, task, guard).map("run", (), list(jobs), "batch")
    return _parallel(_run_worker_main, (task,), list(jobs), workers, guard, "batch")
