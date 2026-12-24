"""Key moments and phases per hand from proprioception and commands only (DESIGN.md, step 1).

Contact is read from the hand's position tracking. A finger is *blocked* when its commanded flexion exceeds the
measured one (``gap`` > GAP_BLOCKED rad, summed over j1..j3) and the finger is not catching up: its speed is below
DQ_STILL rad/step or below DQ_RATIO x gap (a free finger closes its gap at ~0.2-0.3 x gap per step). This ignores the
pre-shaping at the start (the fingers are still moving toward their targets) and needs no absolute closure level.

A *hold* starts when the thumb and at least one finger are blocked for HOLD_MIN steps, continues while the thumb or
two fingers stay blocked (gaps of up to HOLD_GAP steps are bridged) and ends at a commanded opening (the mean
commanded flexion drops by OPEN_DROP within OPEN_WINDOW steps) or when contact is lost. Each hold gets

- ``lifted``: lasted >= LIFTED_MIN_STEPS and the flange rose >= LIFT_MIN m from lift-off (else a touch/adjustment);
- ``kind``: ``release`` (opening command near the end), ``slip`` (contact lost with no opening command, e.g. the
  object was set down and slid out, or dropped) or ``end`` (held to the end of the demo);
- ``moved``: horizontal flange displacement from lift-off to the end of the hold.

The task grasp of a hand is its last lifted hold that was carried (moved >= MOVE_MIN) or held to the end; earlier
lifted holds are failed attempts (dropped or put back). Phases of a grasping hand, in order: ``idle`` (before the
arm moves; the hand pre-shapes here), ``approach`` (until the flange arrives within ARRIVE_RADIUS of its pose at the
grasp, or the closure / contact onset if earlier), ``grasp`` (closing, adjusting and failed attempts, up to lift-off),
``transport``, ``place`` (from the last arrival within PLACE_RADIUS (xy) of the release point to the release onset),
``release`` (opening command -> fingers open), ``retreat`` (until the arm stops), ``rest``. A hand that never releases
gets ``transport`` then ``hold`` (from the first still stretch of >= 1 s); a hand with no lifted hold gets
``idle``/``move``/``rest``.

Delicate segments: windows of DELICATE_WIN steps where the flange moves slowly (mean speed < DELICATE_SPEED m/s) but
is not still (path > DELICATE_PATH m) and corrects (net displacement < DELICATE_STRAIGHT x path): the operator
slowing down to line something up. Segments inside idle/rest are dropped.

All step indices are rows of the demo (one control step = 0.02 s in the simulator).
"""
from __future__ import annotations

import numpy as np

from .demo import CONTROL_DT, FINGERS, SIDES, Demo

GAP_BLOCKED = 0.12     # rad, commanded - measured flexion (j1..j3 summed) of one finger
DQ_STILL = 0.025       # rad/step
DQ_RATIO = 0.06        # finger speed / gap below which the finger is not catching up
HOLD_MIN = 4           # steps of thumb + finger contact that start a hold
HOLD_GAP = 8           # steps of lost contact bridged inside a hold
OPEN_DROP = 0.12       # rad
OPEN_WINDOW = 15       # steps
RELEASE_AFTER = 30     # steps: an opening command this soon after contact loss still makes it a release
LIFT_MIN = 0.03        # m
LIFTED_MIN_STEPS = 15
MOVE_MIN = 0.05        # m
ARRIVE_RADIUS = 0.02   # m
PLACE_RADIUS = 0.04    # m
PRECLOSED = 0.05       # rad: closure rise below this at the grasp = the hand was pre-closed (no closure onset)
PAUSE_SPEED = 0.04     # m/s: a stretch of >= PAUSE_STEPS below this before the approach is a wait
PAUSE_STEPS = 25
WAIT_FAR = 0.10       # m: only pauses this far from the grasp pose count as waits
MOVING_SPEED = 0.05    # m/s
STILL_SPEED = 0.02     # m/s
DELICATE_WIN = 25      # steps (0.5 s)
DELICATE_SPEED = 0.06  # m/s
DELICATE_PATH = 0.006  # m
DELICATE_STRAIGHT = 0.6


def _runs(mask) -> list[tuple[int, int]]:
    """[start, end) runs of True."""
    d = np.diff(np.r_[0, np.asarray(mask, int), 0])
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def _bridge(mask, gap: int) -> np.ndarray:
    """Fill False runs of length <= gap that lie between True runs."""
    out = np.asarray(mask, bool).copy()
    for s, e in _runs(~out):
        if s > 0 and e < len(out) and e - s <= gap:
            out[s:e] = True
    return out


def _first(mask, start: int, default: int) -> int:
    idx = np.flatnonzero(np.asarray(mask)[start:])
    return start + int(idx[0]) if len(idx) else default


def signals(demo: Demo, side: str) -> dict:
    """Per-step signals of one hand: flange speed (m/s), closure (mean commanded flexion, rad), per-finger flexion
    gap and blocked flags (canonical finger order ff, mf, rf, th)."""
    a = demo.arms[side]
    smooth = lambda x: np.apply_along_axis(lambda c: np.convolve(c, np.ones(3) / 3, mode="same"), 0, x)
    gap = smooth((a.q_cmd - a.q)[:, :, 1:].clip(0).sum(-1))                        # (T,4)
    dq = smooth(np.abs(np.diff(a.q, axis=0, prepend=a.q[:1]))[:, :, 1:].sum(-1))    # (T,4)
    blocked = (gap > GAP_BLOCKED) & ((dq < DQ_STILL) | (dq < DQ_RATIO * gap))
    speed = np.r_[0.0, np.linalg.norm(np.diff(a.pos, axis=0), axis=1)] / CONTROL_DT
    speed = np.convolve(speed, np.ones(5) / 5, mode="same")
    closure = a.q_cmd[:, :, 1:].mean((1, 2))
    return dict(speed=speed, closure=closure, gap=gap, blocked=blocked, thumb=blocked[:, 3],
                n_fingers=blocked[:, :3].sum(1))


def _opening(closure: np.ndarray) -> np.ndarray:
    """True where the commanded closure is OPEN_DROP below its max over the previous OPEN_WINDOW steps."""
    prev_max = np.array([closure[max(0, t - OPEN_WINDOW):t + 1].max() for t in range(len(closure))])
    return closure < prev_max - OPEN_DROP


def _liftoff(z: np.ndarray, hs: int, he: int, lo: int | None = None) -> int:
    """Bottom of the rise that lifts the object in the hold [hs, he): from the first step where the hold reaches 80 %
    of its height gain, walk back (not before ``lo``, default hs) while z keeps falling (bumps under 1 cm are
    ignored); the last step within 3 mm of that bottom. The object leaves its support right after."""
    lo = hs if lo is None else lo
    top = z[hs:he].max()
    t = hs + int(np.flatnonzero(z[hs:he] >= z[hs] + 0.8 * (top - z[hs]))[0])
    peak, low = t, z[t]
    while t > lo and z[t - 1] <= low + 0.01:
        t -= 1
        low = min(low, z[t])
    seg = z[t:peak + 1]
    return t + int(np.flatnonzero(seg <= low + 0.003)[-1])


def holds(demo: Demo, side: str, sig: dict) -> list[dict]:
    """Hold intervals of one hand (see module doc)."""
    T, z = demo.T, demo.arms[side].pos[:, 2]
    pos = demo.arms[side].pos
    grip = sig["thumb"] & (sig["n_fingers"] >= 1)
    keep = _bridge(sig["thumb"] | (sig["n_fingers"] >= 2) | grip, HOLD_GAP)
    opening = _opening(sig["closure"])
    out, t = [], 0
    while t + HOLD_MIN <= T:
        if not grip[t:t + HOLD_MIN].all():
            t += 1
            continue
        s = e = t
        while e < T and keep[e] and not (opening[e] and e > s + HOLD_MIN):
            e += 1
        near = opening[max(s + 1, e - OPEN_WINDOW):min(T, e + RELEASE_AFTER)]
        kind = "end" if e >= T else ("release" if near.any() else "slip")
        lo = _liftoff(z, s, e)
        lift = float(z[s:e].max() - z[lo])
        out.append(dict(start=int(s), end=int(e), kind=kind, liftoff=int(lo), lift=round(lift, 4),
                        lifted=bool(lift >= LIFT_MIN and e - s >= LIFTED_MIN_STEPS),
                        moved=round(float(np.linalg.norm(pos[e - 1, :2] - pos[lo, :2])), 4),
                        contact_fraction={f: round(float(c), 2) for f, c in zip(FINGERS, sig["blocked"][s:e].mean(0))}))
        t = e + 1
    return out


def _closure_onset(closure: np.ndarray, start: int, lookback: int = 60):
    """Where the commanded closure began rising toward its grasp level before ``start``; None if the hand arrived
    pre-closed (rise < PRECLOSED)."""
    lo = max(0, start - lookback)
    seg = closure[lo:start + 1]
    base, top = seg.min(), closure[min(len(closure) - 1, start + 5)]
    if top - base < PRECLOSED:
        return None
    below = np.flatnonzero(seg <= base + 0.25 * (top - base))
    return lo + int(below[-1])


def delicate_segments(demo: Demo, side: str) -> list[dict]:
    """Slow, corrective flange motion (see module doc); before phases are known, all segments."""
    p = demo.arms[side].pos
    T, W = demo.T, DELICATE_WIN
    step = np.r_[0.0, np.linalg.norm(np.diff(p, axis=0), axis=1)]
    flag = np.zeros(T, bool)
    for t in range(0, T - W):
        path = step[t + 1:t + W + 1].sum()
        if path > DELICATE_PATH and path / (W * CONTROL_DT) < DELICATE_SPEED and \
                np.linalg.norm(p[t + W] - p[t]) < DELICATE_STRAIGHT * path:
            flag[t:t + W] = True
    out = []
    for s, e in _runs(_bridge(flag, 10)):
        if e - s >= W:
            seg = p[s:e]
            out.append(dict(start=s, end=e, steps=e - s, mean_speed=round(float(step[s + 1:e].sum() / ((e - s) * CONTROL_DT)), 4),
                            extent_m=round(float(np.linalg.norm(seg.max(0) - seg.min(0))), 4)))
    return out


def _phase_list(phases) -> list[dict]:
    return [dict(name=n, start=int(s), end=int(e), steps=int(e - s), seconds=round((e - s) * CONTROL_DT, 2))
            for n, s, e in phases if e > s]


def hand_events(demo: Demo, side: str) -> dict:
    """Key moments (step indices), holds, attempts, phases and delicate segments of one hand."""
    sig = signals(demo, side)
    T, a = demo.T, demo.arms[side]
    hs = holds(demo, side, sig)
    lifted = [h for h in hs if h["lifted"]]
    task = [h for h in lifted if h["kind"] == "end" or h["moved"] >= MOVE_MIN]
    moving = sig["speed"] > MOVING_SPEED
    move_start = _first(moving, 0, T)
    m = dict(preshape=_first(sig["closure"] > 0.1, 0, T), motion_start=move_start)
    ev = dict(side=side, holds=hs, grasped=bool(task))
    if not task:
        last = max([e for s, e in _runs(moving)] + [move_start])
        phases = [("idle", 0, move_start), ("move", move_start, last), ("rest", last, T)]
    else:
        g = task[-1]
        # the grasp sequence: holds/touches near this grasp (failed attempts, adjustments) before it
        seq = [h for h in hs if h["end"] <= g["end"] and
               np.linalg.norm(a.pos[h["start"], :2] - a.pos[g["liftoff"], :2]) < 0.10]
        first = seq[0]["start"] if seq else g["start"]
        onset = _closure_onset(sig["closure"], first)
        contact = min(_first(sig["blocked"].any(1), max(move_start, (onset or first) - 30), first), first)
        away = np.linalg.norm(a.pos[:first + 1] - a.pos[g["liftoff"]], axis=1) > ARRIVE_RADIUS
        arrive = int(np.flatnonzero(away)[-1]) + 1 if away.any() else 0
        grasp_start = min(x for x in (onset, contact, arrive) if x is not None)
        # the lift can begin while the fingers are still closing, before the hold is detected: search the
        # lift-off over the whole grasp phase
        g = dict(g, liftoff=_liftoff(a.pos[:, 2], g["start"], g["end"], grasp_start))
        # a pause (slow drift, e.g. waiting for the other hand) before the approach is a wait
        pauses = [e for s, e in _runs(sig["speed"][:grasp_start] < PAUSE_SPEED)
                  if e - s >= PAUSE_STEPS and s >= move_start and e < grasp_start
                  and np.linalg.norm(a.pos[e] - a.pos[g["liftoff"]]) > WAIT_FAR]
        approach = max(pauses + [move_start])
        m.update(approach_start=approach, grasp_start=grasp_start, closure_onset=onset, contact_onset=contact,
                 arrival=arrive, grasp=g["start"], liftoff=g["liftoff"])
        phases = [("idle", 0, move_start), ("wait", move_start, approach), ("approach", approach, grasp_start),
                  ("grasp", grasp_start, g["liftoff"])]
        lo = g["liftoff"]
        if g["kind"] == "end":
            # lift until 80 % of the lift height is reached and the arm slows down; then hold (possibly with
            # cooperative adjustments) to the end
            high = _first(a.pos[:, 2] >= a.pos[lo, 2] + 0.8 * g["lift"], lo, T)
            hold = _first(sig["speed"] < MOVING_SPEED, high, T)
            m.update(carry_peak=lo + int(np.argmax(a.pos[lo:, 2])), hold_start=hold)
            phases += [("transport", lo, hold), ("hold", hold, T)]
        else:
            lost = g["end"]
            rel, released = lost, lost
            if g["kind"] == "release":
                # release onset: where the closure command left its hold level, if before the contact loss
                level = np.median(sig["closure"][lo:lost])
                op = _first(_opening(sig["closure"]), max(lo, lost - OPEN_WINDOW), lost)
                at_level = np.flatnonzero(sig["closure"][lo:op + 1] >= level - 0.03)
                rel = min(lost, lo + int(at_level[-1]) + 1) if len(at_level) else lost
                open_level = sig["closure"][min(T - 1, op + 20)]
                released = max(lost, _first(sig["closure"] <= open_level + 0.05, op, T))
            far = np.linalg.norm(a.pos[lo:rel, :2] - a.pos[rel, :2], axis=1) > PLACE_RADIUS
            place = min(rel, lo + (int(np.flatnonzero(far)[-1]) + 1 if far.any() else 0))
            stop = _first(sig["speed"] < STILL_SPEED, min(T, released + 10), T)
            retreat_end = min([stop] + [h["start"] for h in hs if h["start"] > lost])
            m.update(carry_peak=lo + int(np.argmax(a.pos[lo:rel + 1, 2])), place_start=place, release_onset=rel,
                     contact_lost=lost, released=released, retreat_end=retreat_end)
            phases += [("transport", lo, place), ("place", place, rel), ("release", rel, released),
                       ("retreat", released, retreat_end), ("rest", retreat_end, T)]
        ev.update(grasp_hold=g, release_kind=g["kind"], attempts=len(lifted),
                  failed_attempts=len([h for h in lifted if h["end"] <= g["start"]]))
    ev["moments"] = {k: (None if v is None else int(v)) for k, v in m.items()}
    ev["phases"] = _phase_list(phases)
    ev["delicate"] = []
    for d in delicate_segments(demo, side):
        over = [p["name"] for p in ev["phases"] if p["start"] < d["end"] and d["start"] < p["end"]]
        if set(over) - {"idle", "rest"}:
            ev["delicate"].append(dict(d, phases=over))
    return ev


def phase_at(ev_hand: dict, t: int) -> str:
    return next((p["name"] for p in ev_hand["phases"] if p["start"] <= t < p["end"]), "end")


def detect(demo: Demo) -> dict:
    """Events of both hands plus their coordination: which hand's grasp comes first, and how the second hand's
    activity overlaps the first hand's (positive overlap = both hands active at once)."""
    hands = {side: hand_events(demo, side) for side in SIDES}
    order = sorted((h["moments"]["grasp"], s) for s, h in hands.items() if h["grasped"])
    coord = dict(grasp_order=[s for _, s in order])
    if len(order) == 2:
        f, s = hands[order[0][1]]["moments"], hands[order[1][1]]["moments"]
        coord["second_grasp_start_minus_first_liftoff"] = int(s["grasp_start"] - f["liftoff"])
        if "released" in f:
            coord["second_grasp_start_minus_first_release"] = int(s["grasp_start"] - f["released"])
        coord["both_holding_steps"] = int(max(0, min(f.get("contact_lost", demo.T), s.get("contact_lost", demo.T))
                                              - max(f["liftoff"], s["liftoff"])))
    return dict(demo=demo.name, steps=demo.T, hands=hands, coordination=coord)


def summary(ev: dict) -> str:
    lines = [f"{ev['demo']}  ({ev['steps']} steps = {ev['steps'] * CONTROL_DT:.1f} s sim)"]
    for side, h in ev["hands"].items():
        ph = " ".join(f"{p['name']}[{p['start']}-{p['end']})" for p in h["phases"])
        extra = ""
        if h["grasped"]:
            extra = f"  ({h['release_kind']}" + (f", {h['failed_attempts']} failed attempt(s)" if h["failed_attempts"] else "") + ")"
        lines.append(f"  {side:5s} {ph}{extra}")
        if h["delicate"]:
            lines.append("        delicate: " + ", ".join(f"[{d['start']}-{d['end']}) {d['mean_speed']:.3f} m/s in "
                                                       f"{'/'.join(d['phases'])}" for d in h["delicate"]))
    return "\n".join(lines)
