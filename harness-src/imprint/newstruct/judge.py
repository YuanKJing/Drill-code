"""The operator's judgement of a rollout, for Drill v3 (d3; analysis/ideas4/IMPL_d3.md, PRACTICE.md "Drill v3 (d3)").

A rollout of a segment that stops at the program's own first failed check gives mostly false failures in perception
mode (v3b: the checks of a held object are computed from a partly hidden object). In d3 the outcome of a segment trial is
the judgement of its END STATE, made on the harness side from simulator truth, the way an operator looking at the table
would make it: how many of the task's canonical moves are done (``progress``) and whether the scene is at rest. Nothing
here is ever given to the program or shown to the agent as a pose; the agent sees ``progress``, ``target``, ``rest`` and
``ok``.

``progress`` is defined per task by the canonical solution (the shortest legal move list from the task's start
arrangement, breadth first): progress k = the towers are those of the canonical state after k moves, every disk within
the official post and height tolerances. The scene at no canonical state (a disk on the table, in the air, on the wrong
tower) has progress None. ``ok`` of a rollout with target t: progress >= t and the harness's rest test passes (every
task object slow, no hand touching one: ``practice.RestTest``).

Tasks with a definition: ``bimanual_hanoi_wide`` (2 moves), ``bimanual_hanoi3_wide`` (3), ``bimanual_hanoi4_wide`` (4),
``bimanual_hanoi7_wide`` (7: the full three-disk problem from A; its shortest solution is unique, so ``progress`` 0..7 names
one arrangement each).
The custom bimanual_block_stack6 task counts ordered bottom layers (stack_judge.py) and uses after_layers.
Any other task: d3 is refused (``refuse``).

Each rest boundary of a program declares ``"after_move": k`` in spec.json: the progress it expects to be reached when the
scene is at that boundary (phase 0: 0, the default). A segment's target is the ``after_move`` of the boundary that ends it
(the end of the program: the task's number of moves).
"""
from __future__ import annotations

from .runtime import segments

L, M, S = "large", "medium", "small"
START = {"bimanual_hanoi_wide": {"A": [S], "B": [M], "C": [L]},
         "bimanual_hanoi3_wide": {"A": [], "B": [M, S], "C": [L]},
         "bimanual_hanoi4_wide": {"A": [L], "B": [M, S], "C": []},
         "bimanual_hanoi7_wide": {"A": [L, M, S], "B": [], "C": []}}
SIZE = {L: 0, M: 1, S: 2}


def supports(task: str) -> bool:
    return task in START or task == "bimanual_block_stack6"


def refuse(task: str):
    """Raise the clear message for a task without a progress definition."""
    if not supports(task):
        raise ValueError(f"d3 (judged segment practice) needs a task-level definition of progress, which exists for "
                         f"{', '.join(sorted((*START, 'bimanual_block_stack6')))} only; {task} has none. Use d1r3 / w3 for this task.")


def solve(towers: dict) -> list:
    """Shortest legal move list [(disk, from, to)] to all disks on C (breadth first; the order of the loops fixes ties)."""
    key = lambda t: tuple(tuple(t[p]) for p in "ABC")
    disks = sorted((d for v in towers.values() for d in v), key=lambda d: SIZE[d])
    start, goal = key(towers), ((), (), tuple(disks))
    prev, todo = {start: None}, [start]
    while todo:
        s = todo.pop(0)
        if s == goal:
            break
        for i in range(3):
            for j in range(3):
                if i == j or not s[i] or (s[j] and SIZE[s[j][-1]] > SIZE[s[i][-1]]):
                    continue
                n = [list(x) for x in s]
                d = n[i].pop()
                n[j].append(d)
                n = tuple(tuple(x) for x in n)
                if n not in prev:
                    prev[n] = (s, (d, "ABC"[i], "ABC"[j]))
                    todo.append(n)
    moves, s = [], goal
    while prev[s] is not None:
        s, mv = prev[s]
        moves.append(mv)
    return moves[::-1]


def plan(task: str) -> tuple:
    """(moves [(disk, from, to)], rest states [{post: [disks bottom to top]}] with the start first) of a task."""
    refuse(task)
    towers = {p: list(v) for p, v in START[task].items()}
    moves, states = solve(towers), [{p: list(v) for p, v in towers.items()}]
    for d, a, b in moves:
        towers[a].pop()
        towers[b].append(d)
        states.append({p: list(v) for p, v in towers.items()})
    return moves, states


def n_moves(task: str) -> int:
    return 6 if task == "bimanual_block_stack6" else len(plan(task)[0])


# ---------------------------------------------------------------------------- what the harness reads from the simulator
def truth(sim, rest) -> dict:
    """The scene as the operator sees it: towers (short disk names, bottom to top), the largest xy / height error of the
    stacked disks against their posts, the official tolerances, the rest test. Harness side only."""
    raw = sim.raw
    if getattr(sim, "env_name", None) == "bimanual_block_stack6":
        from .stack_judge import truth as stack_truth
        return stack_truth(sim, rest)
    st = raw._reconstruct_tower_state()
    xy = z = 0.0
    for post, disks in st["towers"].items():
        a, b = raw._tower_geometry_errors(disks, post, st["disk_positions"], st["post_positions"], st["base_top_z"])
        xy, z = max(xy, a), max(z, b)
    r = rest(sim)
    return {"towers": {p: [d.rsplit("_", 1)[-1] for d in v] for p, v in st["towers"].items()},
            "xy_err": float(xy), "z_err": float(z), "tol_xy": float(raw._post_assignment_tol),
            "tol_z": float(raw._placement_height_tol), "rest": bool(r["ok"]), "rest_reason": r["reason"]}


def progress(task: str, tr: dict):
    """The number of canonical moves done in the scene ``tr`` (``truth``), or None when it is at no canonical state."""
    if task == "bimanual_block_stack6":
        return tr["layers"]
    _, states = plan(task)
    if tr["xy_err"] > tr["tol_xy"] or tr["z_err"] > tr["tol_z"]:
        return None
    for k in range(len(states) - 1, -1, -1):
        if {p: list(v) for p, v in tr["towers"].items()} == states[k]:
            return k
    return None


def judge(task: str, tr: dict, target: int) -> dict:
    """{progress, rest, ok} of the end state ``tr`` against ``target``."""
    p = progress(task, tr)
    return {"progress": p, "rest": bool(tr["rest"]), "ok": bool(p is not None and p >= target and tr["rest"])}


# ---------------------------------------------------------------------------- the program's declared boundaries
def segment_table(view, task: str) -> list:
    """The program's segments with their progress targets: [{index, a, b, name, start_after, end_after}].

    Every rest boundary after phase 0 must declare ``after_move`` (an integer 0..moves, not decreasing); phase 0
    defaults to 0; the end of the program is the task's number of moves."""
    moves = n_moves(task)
    key = "after_layers" if task == "bimanual_block_stack6" else "after_move"
    segs = segments(view)
    after, bad = [], []
    for a, _, name in segs:
        v = view.phases[a].get(key, 0 if a == 0 else None)
        if type(v) is not int or isinstance(v, bool) or not 0 <= v <= moves:
            bad.append(name)
        after.append(v)
    if bad:
        raise ValueError(f"d3: every rest boundary needs \"{key}\": k in spec.json, the number of the task's moves "
                         f"(0..{moves}) that are done when the scene is at that boundary; missing or invalid at: "
                         f"{', '.join(bad)}")
    if any(y < x for x, y in zip(after, after[1:])):
        raise ValueError(f"d3: {key} must not decrease from one boundary to the next (got {after})")
    ends = after[1:] + [moves]
    return [{"index": i, "a": a, "b": b, "name": name, "start_after": after[i], "end_after": ends[i]}
            for i, (a, b, name) in enumerate(segs)]
