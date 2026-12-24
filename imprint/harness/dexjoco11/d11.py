"""Operator-only: what the private practice-harness copy does for the official DexJoCo tasks of ``d11_tasks.SPECS``.

Copied by retarget.py into the private copy as ``newstruct/d11.py``. The harness names its tasks literally at every
place where a task differs (reset draw, rest test, stored scene, restore, judge, step cap, failure end). retarget.py
rewrites each of those places so that a task of the table is handled HERE, from its table entry; every other task
keeps its code. Nothing of this module is ever shipped in a skill or a bundle, and nothing it reads from the
simulator is put into a reply except what the judge already returned for the custom tasks: ``progress`` (a count),
``rest`` / ``static`` / ``hands_clear`` (booleans) and ``not_at_rest`` (which object moves or is touched; no pose).

Progress (the operator's judgement, as for the cook-and-pack task): the number of the task's sub-goals done IN ORDER
since the start of the episode, latched, never taken back. The official envs keep no such record, so it is kept here:
``install`` wraps ``raw.reset`` / ``raw.step`` of a Sim's env (as sim.py wraps ``raw.reset`` for explicit layouts) and
``advance`` updates two plain attributes after every control step, the operator's settling steps included:

    raw._d11_progress     0 .. n sub-goals
    raw._d11_latched_at   the env step at which each was first seen

They are plain values, so ``Sim.snapshot`` / ``restore`` carry them, and a stored scene carries them as
``d11_state`` (with the env's own latched quantities, ``Spec.env_latched``). Sub-goals 1 .. n-1 are judged by the
task's ``flags(raw)`` (reads only); sub-goal n is the official success as the env's own ``step`` returned it
(``info["succeed"]``): no ``_compute_success*`` is ever called from here. An official success latches every sub-goal
(it is the task; the earlier ones are the operator's milestones on the way to it).
"""
from __future__ import annotations

import numpy as np

from .d11_tasks import NAMES, SPECS  # noqa: F401  (NAMES: the tuple the rewritten call sites test membership in)

REST_LIN, REST_ANG = 0.01, 0.2   # practice.REST_LIN / REST_ANG (checked equal in ``rest``)
STATE = "d11_state"              # the scene key of the latched quantities (never an object: not "moved", not placed as a pose)


def has(task) -> bool:
    return task in SPECS


def of(sim):
    """The table entry of a Sim's task, or None (fake sims of the old tests have no ``task``)."""
    return SPECS.get(getattr(sim, "task", None))


def sim_tasks() -> dict:
    """task -> (official env name, env module): the entries sim.TASKS gets."""
    return {t: (s.env_name, s.module) for t, s in SPECS.items()}


def n_objects(task) -> int:
    """Objects an operator may have to move at a reset or restore: the free bodies and the hinged parts."""
    s = SPECS[task]
    return len(s.free) + len(s.hinges)


# ---------------------------------------------------------------------------- the per-env record
class Tracker:
    """Model ids of one env (``raw._d11``; not a plain value, so snapshots skip it and it stays with the env)."""

    def __init__(self, spec, raw):
        m = raw._model
        self.spec = spec
        par = m.body_parentid

        def below(root):
            out = set()
            for b in range(m.nbody):
                a = b
                while a != root and a != 0:
                    a = int(par[a])
                if a == root:
                    out.add(b)
            return out
        self.body_hand = {b: side for side, palm in spec.palms.items() for b in below(int(m.body(palm).id))}
        # name -> the bodies a hand must not touch: the free body itself, with its child bodies for Spec.subtree
        self.bodies = {n: (sorted(below(int(m.body(b).id))) if n in spec.subtree else [int(m.body(b).id)])
                       for n, (b, _) in spec.free.items()}
        # name -> (body id, qpos address, qvel address) of the free bodies
        self.objects = {n: (int(m.body(b).id), int(m.joint(j).qposadr[0]), int(m.joint(j).dofadr[0]))
                        for n, (b, j) in spec.free.items()}
        # scene key -> (qpos address, qvel address, word)
        self.hinges = {k: (int(m.joint(j).qposadr[0]), int(m.joint(j).dofadr[0]), word)
                       for k, (j, word) in spec.hinges.items()}
        self.contact_bodies = {b: word for word, j in spec.touch_joints.items()
                               for b in below(int(m.jnt_bodyid[m.joint(j).id]))}
        self.contact_geoms = {int(m.geom(g).id): word for word, names in spec.touch_geoms.items()
                              for g in ((names,) if isinstance(names, str) else names)}
        self.info = {}
        self.cache = {}   # model ids a task's judge function looks up once

    def hands(self, raw, body: int) -> list:
        """The hands with a geom in contact with ``body`` (practice.hand_contacts, same loop)."""
        m, d, hands = raw._model, raw._data, set()
        for i in range(d.ncon):
            c = d.contact[i]
            b1, b2 = int(m.geom_bodyid[c.geom1]), int(m.geom_bodyid[c.geom2])
            if b1 == body and b2 in self.body_hand:
                hands.add(self.body_hand[b2])
            elif b2 == body and b1 in self.body_hand:
                hands.add(self.body_hand[b1])
        return sorted(hands)

    def hands_of(self, raw, name: str) -> list:
        """The hands touching the free body ``name`` (its child bodies included when the table says so)."""
        return sorted({h for b in self.bodies[name] for h in self.hands(raw, b)})

    def hands_on(self, raw, name: str) -> bool:
        return bool(self.hands_of(raw, name))


def _clear(raw):
    raw._d11_progress = 0
    raw._d11_latched_at = [None] * raw._d11.spec.n_goals


def advance(raw, info):
    """Latch every sub-goal that holds now, in order; nothing is ever taken back."""
    t = raw._d11
    spec, n, p = t.spec, t.spec.n_goals, int(raw._d11_progress)
    t.info = dict(info or {})
    if p >= n:
        return
    new = p
    if t.info.get("succeed"):
        new = n
    elif n > 1:
        flags = tuple(bool(f) for f in spec.flags(raw))
        assert len(flags) == n - 1, (spec.task, "flags must give one value per sub-goal except the last")
        while new < n - 1 and flags[new]:
            new += 1
    for k in range(p, new):
        raw._d11_latched_at[k] = int(raw.env_step)
    raw._d11_progress = new


def install(sim):
    """Give ``sim`` (a Sim of a task of the table) the record: called once from Sim.__init__ of the private copy."""
    spec, raw = SPECS[sim.task], sim.raw
    from .motion import ARMS   # ("R", "L") in a copy made for two arms, ("R",) in one made for a single arm
    if spec.dual_arm != (len(ARMS) == 2):
        raise RuntimeError(f"this private harness copy serves {'dual' if len(ARMS) == 2 else 'single'}-arm tasks only; "
                           f"{sim.task} needs a root of its own (prepare_root.py --task {sim.task})")
    raw._d11 = Tracker(spec, raw)
    _clear(raw)
    if not spec.dual_arm and not hasattr(raw, "_allegro_joint_names"):
        # joint_return.configuration reads the hand's joint names from the env; one single-arm env (water_plant) keeps
        # them as locals: the same list as the others, checked against the env's own qpos addresses
        raw._allegro_joint_names = [f"{f}j{i}" for f in ("ff", "mf", "rf", "th") for i in range(4)]
        qpos = [int(raw._model.joint(n).qposadr[0]) for n in raw._allegro_joint_names]
        assert qpos == [int(v) for v in raw._allegro_dof_ids], spec.task
    if spec.dual_arm and not hasattr(raw, "_allegro_joint_right_names"):
        # joint_return.configuration (the arm posture recorded with a stored state) reads these names from the env;
        # the microwave env keeps them as locals of __init__ (the hanoi and assembly envs as attributes): the same
        # lists, checked against the model
        raw._allegro_joint_right_names = [f"{f}j{i}_right" for f in ("ff", "mf", "rf", "th") for i in range(4)]
        raw._allegro_joint_left_names = [f"{f}j{i}_left" for f in ("rf", "mf", "ff", "th") for i in range(4)]
        qpos = [int(raw._model.joint(n).qposadr[0]) for n in raw._allegro_joint_right_names + raw._allegro_joint_left_names]
        assert qpos == [int(v) for v in list(raw._allegro_dof_right_ids) + list(raw._allegro_dof_left_ids)], spec.task
    reset0, step0 = raw.reset, raw.step

    def reset(*args, **kwargs):
        out = reset0(*args, **kwargs)
        _clear(raw)
        raw._d11.info = dict(out[1] or {})
        return out

    def step(action):
        out = step0(action)
        advance(raw, out[4])
        return out

    raw.reset, raw.step = reset, step


# ---------------------------------------------------------------------------- rest test (practice.RestTest)
def rest(sim) -> dict:
    """{"ok", "reason"} as practice.RestTest: every free body slow and untouched, every hinge slow, no hand on a
    hinged part or a button geom. The reason names what moves or is touched; never a pose."""
    from . import practice
    assert (practice.REST_LIN, practice.REST_ANG) == (REST_LIN, REST_ANG)
    raw = sim.raw
    t, m, d = raw._d11, raw._model, raw._data
    spec, why = t.spec, []
    for name, (body, _, adr) in t.objects.items():
        v = np.asarray(d.qvel[adr:adr + 6], float)  # free joint: linear 3, angular 3
        lin, ang = float(np.linalg.norm(v[:3])), float(np.linalg.norm(v[3:]))
        hands = t.hands_of(raw, name)
        if hands:
            why.append(f"{name} is touched by the {' and the '.join(hands)} hand")
        lin_max, ang_max = (spec.rest_limits(raw, name) if spec.rest_limits else None) or (REST_LIN, REST_ANG)
        if lin >= lin_max:
            why.append(f"{name} is moving ({lin:.3f} m/s)")
        elif ang >= ang_max:
            why.append(f"{name} is turning ({ang:.2f} rad/s)")
    for _, adr, word in t.hinges.values():
        speed = abs(float(d.qvel[adr]))
        if speed >= REST_ANG:
            why.append(f"{word} is turning ({speed:.2f} rad/s)")
    touched = {}
    for body, word in t.contact_bodies.items():
        for hand in t.hands(raw, body):
            touched.setdefault(word, set()).add(hand)
    for word, hands in touched.items():
        why.append(f"{word} is touched by the {' and the '.join(sorted(hands))} hand")
    pressed = set()
    for i in range(d.ncon):
        c = d.contact[i]
        for target, other in ((int(c.geom1), int(c.geom2)), (int(c.geom2), int(c.geom1))):
            if target in t.contact_geoms and int(m.geom_bodyid[other]) in t.body_hand:
                pressed.add(t.contact_geoms[target])
    why += [f"{word} is touched by a hand" for word in sorted(pressed)]
    return {"ok": not why, "reason": "; ".join(why) or None}


# ---------------------------------------------------------------------------- judge (judge.truth / judge.progress)
def truth(sim, rest_test) -> dict:
    """The scene as the operator judges it: ``stages`` (the latched count), ``static``, ``hands_clear``, ``rest``.
    At the last sub-goal the task is complete: a real episode has ended there, nothing is stored after it, and
    ``rest`` is reported true (``static`` and ``hands_clear`` stay what they are), as for the custom tasks."""
    raw = sim.raw
    spec = raw._d11.spec
    r = rest_test(sim)
    why = (r["reason"] or "").split("; ") if r["reason"] else []
    static = not any(" is moving" in w or " is turning" in w for w in why)
    hands_clear = not any(" is touched by " in w for w in why)
    done = int(raw._d11_progress) >= spec.n_goals
    return {"stages": int(raw._d11_progress), "static": bool(static), "hands_clear": bool(hands_clear),
            "rest": bool(done or r["ok"]), "rest_reason": None if done else r["reason"],
            "latched_at": list(raw._d11_latched_at), "env_step": int(raw.env_step)}


# ---------------------------------------------------------------------------- failure end (realmode.RealSession)
def failure(task, info, raw=None):
    """The reason of the task's official failure end in a step's ``info``, or None. The practice episode ends there,
    as the real one does. Not after the official success (``raw``: the env, to read the record): a real episode has
    ended at the success, so what the practice episode does afterwards cannot fail it."""
    spec = SPECS.get(task)
    if spec is None or spec.failure is None:
        return None
    if raw is not None and int(getattr(raw, "_d11_progress", 0)) >= spec.n_goals:
        return None
    return spec.failure(info or {}, raw)


# ---------------------------------------------------------------------------- stored scenes (realmode)
def addresses(sim) -> dict:
    """name -> (qpos address, qvel address) of the task's free bodies (realmode._objects)."""
    return {n: (q, v) for n, (_, q, v) in sim.raw._d11.objects.items()}


def _plain(v):
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return float(v)
    if isinstance(v, str) or v is None:
        return v
    return np.asarray(v).tolist()


def scene(sim) -> dict:
    """The task's scene (realmode._scene): free bodies [x y z qw qx qy qz], hinges [angle], and ``d11_state``:
    the latched record and the env's own latched quantities. Harness side only."""
    raw = sim.raw
    t, d = raw._d11, raw._data
    out = {n: np.asarray(d.qpos[q:q + 7], float).tolist() for n, (_, q, _) in t.objects.items()}
    for key, (q, _, _) in t.hinges.items():
        out[key] = [float(d.qpos[q])]
    out[STATE] = {"progress": int(raw._d11_progress), "latched_at": list(raw._d11_latched_at),
                  "env": {a: _plain(getattr(raw, a)) for a in t.spec.env_latched if hasattr(raw, a)}}
    if t.spec.store is not None:
        out[STATE]["more"] = t.spec.store(raw)
    return out


def place(sim, session, objects: dict):
    """The operator's hand (realmode._place): free bodies and hinges at the given values, the latched record and the
    env's latched quantities put back, then the usual settling steps (not episode steps; the record goes on being
    kept during them)."""
    import mujoco
    from .realmode import SETTLE_STEPS
    from .sim import hold_row
    raw = sim.raw
    t, d = raw._d11, raw._data
    for name, (_, q, v) in t.objects.items():
        if name in objects:
            d.qpos[q:q + 7] = np.asarray(objects[name], float)
            d.qvel[v:v + 6] = 0.0
    for key, (q, v, _) in t.hinges.items():
        if key in objects:
            d.qpos[q] = float(objects[key][0])
            d.qvel[v] = 0.0
    state = objects.get(STATE)
    if state:
        n = t.spec.n_goals
        raw._d11_progress = int(state["progress"])
        at = list(state.get("latched_at") or [])
        raw._d11_latched_at = (at + [None] * n)[:n]
        for a, value in (state.get("env") or {}).items():
            assert a in t.spec.env_latched, a
            setattr(raw, a, value)
        if t.spec.load is not None and state.get("more") is not None:
            t.spec.load(raw, state["more"])
    mujoco.mj_forward(raw._model, d)
    row = hold_row(sim.state())
    for _ in range(SETTLE_STEPS):
        session.env.step(row)


# ---------------------------------------------------------------------------- the service's ``info`` reply
def info(real, out: dict) -> dict:
    """The task's words in the ``info`` reply of a d3 service (realmode.RealMode._info), as for the custom tasks."""
    spec = SPECS[real.svc.task]
    rest_words = f" ({spec.rest_words})" if spec.rest_words else ""
    out["judgement"] = ("Segment rollouts run to their end with own checks as evidence. Declare after_stages: k at each "
                        "rest boundary. The operator counts the task's sub-goals done in order since the start of the "
                        f"episode; ok requires reaching the target, every object{rest_words} static, hands clear, and a "
                        "completed error-free segment (the last sub-goal is the task's success, which ends a real "
                        "episode: reaching it is enough). Whole/native/formal runs retain normal gates.")
    out["stages"] = out.pop("moves")
    out["sub_goals"] = list(spec.goals)
    out["budget_rule"] = out["budget_rule"].replace("tune sample", "practice trial")
    out["layouts"] = ("Named by id L<seed>-<k>; seeded layouts of the task's official reset, no extra placement noise "
                      "on reset or restore.")
    out["charges"]["label"] = f"{real.label_cost} per labelled whole run or judged segment"
    if spec.failure is not None:
        out["episode_end"] = (f"after {real.step_cap} steps, when your program returns, or on {spec.failure_words}, "
                              "which ends a practice episode as it ends a real one (the reply then has episode_ended "
                              "instead of time_limit)")
    return out
