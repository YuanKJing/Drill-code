"""Demo brief: structure, key moments and a priors table from 1..N demos (DESIGN.md, step 1).

Per demo, ``demo_values`` turns the events (events.py) and the object-relative estimates (relative.py) into named
scalars, each with its unit and its source step. ``combine`` pools them over the demos into
{name: {mean, std, n, unit, values, source: [[demo, step], ...]}} where

    std = sqrt( (sum_i (x_i - mean)^2 + K0 * s0^2) / (n - 1 + K0) )

i.e. the sample spread shrunk toward a default width ``s0`` of the unit (one pseudo-observation, K0 = 1): one demo
gives s0, three consistent demos give about s0 / sqrt(3), and inconsistent demos give their own spread. Each value
also carries the kind of estimate it was read from (``grasp_point``, ``release_point``, ``track``, ``relation``,
``yaw:<object>``, or none for timing / posture); ``combine`` and ``build`` take an optional ``extra_err(kind, unit,
name)`` that adds a further width in quadrature (none by default).

``build`` assembles the brief (JSON-ready) and ``summary`` prints it for a human.
"""
from __future__ import annotations

from collections import Counter

import numpy as np

from . import events, relative
from .demo import CONTROL_DT, FINGERS, STATE_QUAT, Demo, load

K0 = 1.0
S0 = {"m": 0.02, "deg": 10.0, "rad": 0.1, "m/s": 0.05, "steps": None, "s": None, "count": 0.5}
PHASE_ORDER = ("idle", "wait", "approach", "grasp", "transport", "place", "release", "retreat", "hold", "move", "rest")
KEY_MOMENTS = ("approach_start", "grasp_start", "grasp", "liftoff", "carry_peak", "place_start", "release_onset",
               "released", "retreat_end", "hold_start")


def _r(x, nd=4):
    if isinstance(x, (np.floating, float)):
        return round(float(x), nd)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, np.ndarray):
        return _r(x.tolist(), nd)
    if isinstance(x, dict):
        return {k: _r(v, nd) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_r(v, nd) for v in x]
    return x


def joints_named(q: np.ndarray) -> dict:
    """(4,4) canonical joints -> {ff: [j0..j3], ...}."""
    return {f: np.round(q[i], 3).tolist() for i, f in enumerate(FINGERS)}


# ---------------------------------------------------------------------------------------------- per demo
def demo_values(demo: Demo, ev: dict, est: dict) -> dict:
    """name -> (value, unit, step, kind or None) for one demo."""
    v = {}
    put = lambda name, val, unit, step, err=None: v.__setitem__(name, (float(val), unit, int(step), err))
    for side, h in ev["hands"].items():
        for p in h["phases"]:
            put(f"{side}.dur.{p['name']}", p["steps"], "steps", p["start"])
        put(f"{side}.failed_attempts", h.get("failed_attempts", 0), "count", 0)
        dl = [d for d in h["delicate"]]
        put(f"{side}.delicate.steps", sum(d["steps"] for d in dl), "steps", dl[0]["start"] if dl else 0)
        place_dl = [d for d in dl if "place" in d["phases"]]
        if any(p["name"] == "place" for p in h["phases"]):
            put(f"{side}.delicate.in_place_steps", sum(d["steps"] for d in place_dl),
                "steps", place_dl[0]["start"] if place_dl else 0)
    ends = [h["moments"].get("released", h["moments"].get("hold_start", demo.T)) for h in ev["hands"].values()
            if h["grasped"]]
    starts = [h["moments"]["motion_start"] for h in ev["hands"].values()]
    put("task.steps_to_last_release", max(ends) if ends else demo.T, "steps", 0)
    put("task.active_steps", (max(ends) if ends else demo.T) - min(starts), "steps", min(starts))
    for k, val in ev["coordination"].items():
        if isinstance(val, (int, float)):
            put(f"coord.{k}", val, "steps", 0)

    for name, o in est["objects"].items():
        side, spec = o["hand"], est["specs"][name]
        a, h = demo.arms[side], ev["hands"][side]
        m, g = h["moments"], o["grasp"]
        tg = g["step"]
        fl = g["flange"]
        for i, c in enumerate("xyz"):
            put(f"{name}.grasp.flange_in_obj.{c}", fl["pos"][i], "m", tg, "grasp_point")
        put(f"{name}.grasp.flange_yaw_rel", fl["yaw_deg"], "deg", tg, f"yaw:{name}")
        put(f"{name}.grasp.palm_tilt", fl["tilt_deg"], "deg", tg)
        put(f"{name}.grasp.aperture", g["aperture"], "m", tg)
        put(f"{name}.grasp.squeeze_tilt", g["squeeze_tilt_deg"], "deg", tg)
        put(f"{name}.grasp.closure_cmd", a.q_cmd[tg, :, 1:].mean(), "rad", tg)
        for i, f in enumerate(FINGERS):
            put(f"{name}.grasp.flex_cmd.{f}", a.q_cmd[tg, i, 1:].sum(), "rad", tg)
            put(f"{name}.grasp.press.{f}", np.clip(a.q_cmd[tg, i, 1:] - a.q[tg, i, 1:], 0, None).sum(), "rad", tg)
        put(f"{name}.grasp.thumb_rotation_cmd", a.q_cmd[tg, 3, 0], "rad", tg)
        if m.get("grasp_start") is not None:
            put(f"{name}.pregrasp.closure_cmd", a.q_cmd[m["grasp_start"], :, 1:].mean(), "rad", m["grasp_start"])
            pre = relative.flange_in_frame(a, m["grasp_start"], g["pos"], g["yaw"], np.radians(spec["symmetry_deg"]))
            for i, c in enumerate("xyz"):
                put(f"{name}.pregrasp.flange_in_obj.{c}", pre["pos"][i], "m", m["grasp_start"], "grasp_point")
        if m.get("approach_start") is not None:
            put(f"{name}.approach.start_height", a.pos[m["approach_start"], 2] - g["pos"][2], "m",
                m["approach_start"], "grasp_point")
            seg = slice(m["approach_start"], m.get("grasp_start", tg) + 1)
            sp = np.linalg.norm(np.diff(a.pos[seg], axis=0), axis=1) / CONTROL_DT
            if len(sp):
                put(f"{name}.approach.peak_speed", sp.max(), "m/s", m["approach_start"])
        tr = o["track"]
        top = int(np.argmax(tr["pos"][:, 2]))
        put(f"{name}.lift.height", tr["pos"][top, 2] - g["pos"][2], "m", int(tr["steps"][top]), "track")
        lo, end = m["liftoff"], int(tr["steps"][-1])
        sp = np.linalg.norm(np.diff(a.pos[lo:end + 1], axis=0), axis=1) / CONTROL_DT
        if len(sp):
            put(f"{name}.carry.peak_speed", sp.max(), "m/s", lo)
        if "release" in o:
            r = o["release"]
            put(f"{name}.release.height_above_grasp", r["height_above_grasp"], "m", r["step"], "release_point")
            put(f"{name}.release.closure_cmd_after", a.q_cmd[min(demo.T - 1, m["released"]), :, 1:].mean(), "rad",
                m["released"])
            if "axis_tilt_deg" in r:
                put(f"{name}.release.axis_tilt", r["axis_tilt_deg"], "deg", r["step"])
            if m.get("retreat_end") is not None and m["retreat_end"] > m["released"]:
                put(f"{name}.retreat.rise", a.pos[m["retreat_end"] - 1, 2] - a.pos[m["released"], 2], "m",
                    m["released"])
        # the place relative to the target: where the carry arrives, where the object is let go, and the flange there
        for key, t in (("place_start", m.get("place_start")), ("release", m.get("release_onset"))):
            if t is None or relative.target_frame(name, est, t) is None:
                continue
            i = min(int(np.searchsorted(tr["steps"], t)), len(tr["steps"]) - 1)
            origin, yaw = relative.target_frame(name, est, t)
            p = relative.to_frame(origin, yaw, tr["pos"][i])
            fl = relative.flange_in_frame(a, t, origin, yaw, np.radians(spec["symmetry_deg"]))
            for j, c in enumerate("xyz"):
                if spec["target"] != "release" or key != "release":   # own release point: 0 by definition
                    put(f"{name}.{key}.in_{spec['target']}.{c}", p[j], "m", t, "relation")
                put(f"{name}.{key}.flange_in_{spec['target']}.{c}", fl["pos"][j], "m", t, "relation")
        if "hold_start" in m:   # held to the end
            hs = m["hold_start"]
            i = min(int(np.searchsorted(tr["steps"], hs)), len(tr["steps"]) - 1)
            put(f"{name}.hold.height_above_grasp", tr["pos"][i:, 2].mean() - g["pos"][2], "m", hs, "track")

    return v


# ---------------------------------------------------------------------------------------------- pooling
def combine(per_demo: dict, extra_err=None) -> dict:
    """{demo: demo_values(...)} -> priors table; ``extra_err(kind, unit, name)`` adds a width in quadrature."""
    names = list(dict.fromkeys(k for vals in per_demo.values() for k in vals))
    out = {}
    for name in names:
        rows = [(d, vals[name]) for d, vals in per_demo.items() if name in vals]
        x = np.array([r[1][0] for r in rows])
        unit, err = rows[0][1][1], rows[0][1][3]
        n, mean = len(x), float(x.mean())
        s0 = S0.get(unit)
        if s0 is None:   # durations: 30 % of the mean, at least 10 steps
            s0 = max(10.0, 0.3 * abs(mean))
        std = float(np.sqrt((np.sum((x - mean) ** 2) + K0 * s0 ** 2) / (n - 1 + K0)))
        e = float(extra_err(err, unit, name)) if extra_err is not None else 0.0
        std = float(np.hypot(std, e))
        out[name] = dict(mean=_r(mean), std=_r(std), n=n, unit=unit, values=_r(x.tolist()),
                         spread=_r(float(x.std(ddof=1)) if n > 1 else None),
                         source=[[d, r[2]] for d, r in rows], **({"kind": err} if err else {}),
                         **({"extra_err": _r(e)} if e else {}))
    return out


# ---------------------------------------------------------------------------------------------- brief
def key_moments(demo: Demo, ev: dict, est: dict) -> list[dict]:
    """Per hand, the key moments with flange pose (world and in the relevant object frame), hand posture
    (commanded and measured joints, canonical finger order) and fingertip geometry."""
    out = []
    obj_of = {o["hand"]: name for name, o in est["objects"].items()}
    for side, h in ev["hands"].items():
        a = demo.arms[side]
        name = obj_of.get(side)
        o = est["objects"].get(name) if name else None
        mom = dict(h["moments"])
        if o is not None:
            mom["grasp"] = o["grasp"]["step"]   # the object-estimate moment
        for k in KEY_MOMENTS:
            t = mom.get(k)
            if t is None or t >= demo.T:
                continue
            rec = dict(hand=side, moment=k, step=int(t), seconds=round(t * CONTROL_DT, 2),
                       phase=events.phase_at(h, t),
                       flange_world=dict(pos=_r(a.pos[t]), quat_wxyz=_r(demo.state[t, STATE_QUAT[side]])),
                       q_cmd=joints_named(a.q_cmd[t]), q_meas=joints_named(a.q[t]),
                       aperture=_r(float(np.linalg.norm(a.tips[t, 3] - a.tips[t, :3].mean(0)))))
            if o is not None:
                g, spec = o["grasp"], est["specs"][name]
                period = np.radians(spec["symmetry_deg"])
                before = t <= h["moments"]["liftoff"]
                tf = None if before else relative.target_frame(name, est, t)
                if tf is None:
                    origin, yaw, frame = g["pos"], g["yaw"], f"{name}@rest"
                else:
                    origin, yaw, frame = tf[0], tf[1], f"{name}->{spec['target']}"
                rec["frame"] = frame
                rec["flange_in_frame"] = relative.flange_in_frame(a, t, origin, yaw, period)
                rec["fingertips_in_frame"] = {f: _r(p) for f, p in zip(FINGERS, relative.to_frame(origin, yaw, a.tips[t]))}
            out.append(rec)
    return sorted(out, key=lambda r: r["step"])


def structure(evs: list[dict]) -> dict:
    """Across demos: per-hand phase sequences (and the most common one), grasp order, retries, release kinds,
    contact fingers, where the delicate segments fall."""
    hands = {}
    for side in ("right", "left"):
        seqs = [" > ".join(p["name"] for p in ev["hands"][side]["phases"]) for ev in evs]
        fingers = Counter(f for ev in evs if ev["hands"][side]["grasped"]
                          for f, c in ev["hands"][side]["grasp_hold"]["contact_fraction"].items() if c > 0.5)
        counts = Counter(p["name"] for ev in evs for p in {q["name"]: q for q in ev["hands"][side]["phases"]}.values())
        canon = [p for p in PHASE_ORDER if counts[p] * 2 >= len(evs)]
        hands[side] = dict(
            sequence=" > ".join(canon), sequences=seqs,
            grasped=[ev["hands"][side]["grasped"] for ev in evs],
            release_kind=[ev["hands"][side].get("release_kind") for ev in evs],
            failed_attempts=[ev["hands"][side].get("failed_attempts", 0) for ev in evs],
            contact_fingers={f: f"{c}/{len(evs)}" for f, c in fingers.most_common()},
            delicate_phases=dict(Counter(ph for ev in evs for d in ev["hands"][side]["delicate"] for ph in d["phases"])),
            phases_per_demo=[[[p["name"], p["start"], p["end"]] for p in ev["hands"][side]["phases"]] for ev in evs])
    order = Counter(" then ".join(ev["coordination"]["grasp_order"]) for ev in evs)
    return dict(hands=hands, grasp_order=order.most_common(1)[0][0], grasp_orders=dict(order))


def build(paths: list, specs: dict | None = None, label: str = "task", extra_err=None) -> dict:
    """The brief from demo directories (allowed inputs only). ``specs``: relative.object_specs(...) from what the
    caller knows about the task (default: one generic object per hand); ``label`` only names the brief."""
    specs = specs or relative.object_specs()
    demos, evs, ests, per = [], [], [], {}
    for p in paths:
        d = load(p)
        ev = events.detect(d)
        est = relative.estimate(d, ev, specs)
        demos.append(d), evs.append(ev), ests.append(est)
        per[d.name] = demo_values(d, ev, est)
    per_demo = []
    for d, ev, est in zip(demos, evs, ests):
        objs = {}
        for name, o in est["objects"].items():
            objs[name] = dict(hand=o["hand"], grasp={k: v for k, v in o["grasp"].items()},
                              **({"release": {k: v for k, v in o["release"].items()}} if "release" in o else {}))
        per_demo.append(dict(demo=d.name, steps=d.T, seconds=round(d.T * CONTROL_DT, 2), events=_strip_events(ev),
                             objects=objs, key_moments=key_moments(d, ev, est), trajectories=est["trajectories"]))
    return _r(dict(
        task=label, demos=[d.name for d in demos], n=len(demos), control_dt=CONTROL_DT,
        inputs="state[0:46] (proprio), action, action_rotvec, timestamp, robot MuJoCo model (Allegro FK); "
               "no object state (state[46:]) and no simulator replay",
        objects=specs,
        conventions=dict(
            world="MuJoCo world, z up, metres; right arm base at y=-0.4, left at y=+0.4",
            steps="demo rows = control steps of 0.02 s (simulator); 'seconds' = steps x 0.02",
            fingers="canonical order ff, mf, rf, th for both hands; joints j0 (abduction / thumb rotation), j1..j3",
            object_frame="origin at the grasp point (midpoint of thumb tip and contacting fingertips), z up, x along "
                         "the squeeze-axis heading + yaw_offset_deg, wrapped to symmetry_deg",
            target="'release': the object's own release frame (release grasp point, rest yaw); '<object>': that "
                   "object's frame at each step (rest, tracked while held, release after)",
            prior_std="sqrt((sum (x - mean)^2 + s0^2) / n), s0 = 0.02 m, 10 deg, 0.1 rad, 0.05 m/s, "
                      "30 % of a duration (>= 10 steps), 0.5 for counts"),
        structure=structure(evs), priors=combine(per, extra_err), per_demo=per_demo))


def _strip_events(ev: dict) -> dict:
    hands = {}
    for side, h in ev["hands"].items():
        hands[side] = {k: h[k] for k in ("grasped", "moments", "phases", "delicate", "holds")}
        for k in ("release_kind", "attempts", "failed_attempts"):
            if k in h:
                hands[side][k] = h[k]
    return dict(hands=hands, coordination=ev["coordination"])


def summary(brief: dict, max_priors: int = 200) -> str:
    """Human-readable brief."""
    L = [f"demo brief: {brief['task']}, {brief['n']} demo(s); inputs: {brief['inputs']}",
         "objects: " + ", ".join(f"{n} ({o['hand']} hand, symmetry {o['symmetry_deg']:g} deg, yaw offset "
                                 f"{o['yaw_offset_deg']:g} deg, target {o['target']})" for n, o in brief["objects"].items()),
         ""]
    st = brief["structure"]
    L.append(f"grasp order: {st['grasp_order']}  ({st['grasp_orders']})")
    for side, h in st["hands"].items():
        L.append(f"{side:5s}: {h['sequence']}")
        L.append(f"       release {h['release_kind']}, failed attempts {h['failed_attempts']}, "
                 f"contact fingers {h['contact_fingers']}, delicate in {h['delicate_phases']}")
    L.append("")
    for d in brief["per_demo"]:
        L.append(f"{d['demo']} ({d['steps']} steps = {d['seconds']} s)")
        for side, h in d["events"]["hands"].items():
            L.append(f"  {side:5s} " + " ".join(f"{p['name']}[{p['start']}-{p['end']})" for p in h["phases"]))
        for name, o in d["objects"].items():
            g = o["grasp"]
            line = (f"  {name}: grasp @{g['step']} pos {g['pos']} yaw {g['yaw_deg']} deg, fingers {g['fingers']}, "
                    f"aperture {g['aperture']} m")
            if "release" in o:
                line += f"; release @{o['release']['step']} ({o['release']['kind']}) pos {o['release']['pos']}"
            L.append(line)
    L.append("")
    L.append(f"priors ({len(brief['priors'])}; mean +- std [unit] n, spread across demos):")
    for i, (name, p) in enumerate(brief["priors"].items()):
        if i >= max_priors:
            L.append("  ...")
            break
        spread = "" if p["spread"] is None else f"  spread {p['spread']:.4g}"
        L.append(f"  {name:45s} {p['mean']:>9.4g} +- {p['std']:<8.3g} [{p['unit']}] n={p['n']}{spread}")
    return "\n".join(L)
