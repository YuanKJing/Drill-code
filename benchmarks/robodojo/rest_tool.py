"""The `robodojo_rest` tool (jmy 2026-12-08): rest states for practice on RoboDojo, as RoboTwin's `robotwin_rest`
(jmy/20261115_robotwin/rax_robotwin/backend.py). RoboDojoMCP._call hands it the active SimulatorProcess; the
simulator side is services/robodojo/rest.py. Replies carry names, step counts and the judgement (ok / progress /
of / rest), never geometry; the operator's details stay in the simulator's rest_log.jsonl. Every operation is
logged to <session root>/mechanism.jsonl (the parent of ROBODOJO_RUNTIME_ROOT, as drill.py's records).

Step accounting: a restore keeps the stored step count (the native step limit applies to the branch);
the steps run in branches left behind are added to performance_cost.total_interaction_steps and reported as
performance_cost.rest.discarded_steps, so the harness can charge them.

Arm V2 (jmy 12-08; flags in services/robodojo/drill.json, state kept by drill.py): each exploration episode's start
is kept as ep<layout>s0 (keep_start); practice_start / practiced open and close the system's inner loop; the status
reply carries it (rest_status); the agent's motion waits for a due loop (motion_gate); whole-run evaluations carry
the operator's count (with_progress). Without drill.py or its flags these do nothing.
"""
import json
import os
import re
import time
from pathlib import Path

OPS = ("store", "restore", "judge", "list", "practice_start", "practiced")
NAME = r"^[A-Za-z0-9_.-]{1,40}$"
DEFINITION = {
    "name": "robodojo_rest",
    "description": (
        "Rest states for practice, exploration episodes only. op=store name: keep the current scene (both grippers "
        "open, every object still) under name; it is also kept for later episodes. op=restore name: put the "
        "scene, the robot and the episode's step count back to that state and observe (a state of an earlier "
        "episode restores in any episode of this task, another layout's scene included). Steps run in a branch "
        "you leave still count as robot time (performance_cost.rest.discarded_steps). op=judge target: the "
        "operator lets a moving scene settle (up to 1 s, counted as steps), counts the task's sub-goals done "
        "(progress of `of`) and checks the scene is at rest; ok when progress >= target and at rest; settle=false "
        "judges the scene as it is (no steps). op=list: the stored names."),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["op"],
        "properties": {
            "op": {"type": "string", "enum": list(OPS)},
            "name": {"type": "string", "pattern": NAME},
            "target": {"type": "integer", "minimum": 0, "maximum": 10},
            "settle": {"type": "boolean"},
        },
    },
}


def _state(mcp):
    if not hasattr(mcp, "_rest_counts"):
        mcp._rest_counts = {"stores": 0, "restores": 0, "judges": 0, "practice_runs": 0}
        mcp._rest_offsets = {}  # episode id -> discarded steps (robot steps - step id) in that episode
    return mcp._rest_counts


def rest_steps(mcp):
    """Steps of branches left behind, all episodes (added to total_interaction_steps)."""
    return sum(getattr(mcp, "_rest_offsets", {}).values())


def rest_cost(mcp):
    counts = getattr(mcp, "_rest_counts", None)
    return {"rest": dict(counts, discarded_steps=rest_steps(mcp))} if counts else {}


def _root(mcp=None):
    """The session root (drill.py's records): the parent of ROBODOJO_RUNTIME_ROOT."""
    return Path(os.environ.get("ROBODOJO_RUNTIME_ROOT") or mcp.project_root / "runtime").resolve().parent


def _v2(flag):
    """drill.py when the cell's protocol sets `flag` (arm V2), else None."""
    try:
        from services.robodojo import drill
    except (ImportError, OSError):
        return None
    return drill if drill.SETTINGS.get(flag) else None


def keep_start(mcp, seed):
    """After an exploration reset: keep the episode's start as ep<layout>s0 (not at rest: none kept)."""
    if not _v2("keep_episode_starts"):
        return
    name = f"ep{int(seed)}s0"
    try:
        mcp.sim.request("rest_store", name=name)
        _state(mcp)["stores"] += 1
        _mech(mcp, mcp.sim, event="episode_start_kept", name=name)
    except Exception as error:  # noqa: BLE001 - not at rest yet: this layout has no kept start
        _mech(mcp, mcp.sim, event="episode_start_not_kept", name=name, error=str(error)[:200])


def rest_status(mcp):
    """robodojo_status's inner loop (V2): due / active / after / of, the system's allowance, the wall limit."""
    drill = _v2("inner_loop_trigger")
    if not drill:
        return {}
    return {"inner_loop": {**drill.loop(_root(mcp)), "allowance_units": drill.SETTINGS.get("allowance_units", 2),
                           "episode_seconds": mcp.episode_timeout_seconds}}


def motion_gate(name):
    """The agent's motion waits for a due inner loop (NativeBackend.call, V2)."""
    drill = _v2("inner_loop_trigger")
    if drill:
        drill.loop_gate(_root(), name)


def with_progress(mcp, evaluation):
    """An exploration evaluation (the agent's evaluate, a rehearsal's end) with the operator's count of sub-goals."""
    if not (_v2("inner_loop_trigger") or _v2("progress_reply")) \
            or (mcp._environment_spec or {}).get("episode_mode") != "exploration":  # V7: progress_reply
        return evaluation
    try:
        return {**evaluation, **mcp.sim.request("rest_progress")}
    except Exception:  # noqa: BLE001 - no count: the reply stays as it was
        return evaluation


def _mech(mcp, sim, **event):
    root = _root(mcp)
    with open(root / "mechanism.jsonl", "a") as stream:
        stream.write(json.dumps({"time": time.time(), "tool": "robodojo_rest", "episode_id": sim.episode_id,
                                 **event}, default=str) + "\n")


def call(mcp, sim, arguments):
    op, name = arguments.get("op"), arguments.get("name")
    if op not in OPS:
        raise ValueError(f"op must be one of {', '.join(OPS)}")
    if op in ("store", "restore") and not (isinstance(name, str) and re.fullmatch(NAME, name)):
        raise ValueError("name: 1-40 letters, digits, '_', '.', '-'")
    counts = _state(mcp)
    drill = _v2("inner_loop_trigger")
    if op == "practice_start":  # V2: the inner loop starts; motion is open to it
        state = drill.loop(_root(mcp), {"active": True}) if drill else {}
        _mech(mcp, sim, event="practice_start", step_id=sim.step_id, due=state.get("due"))
        return {"inner_loop": state}, []
    if op == "practiced":
        counts["practice_runs"] += 1
        if drill:
            drill.loop(_root(mcp), {"due": False, "active": False})
        _mech(mcp, sim, event="practiced", name=name, step_id=sim.step_id)
        return {"practice_runs": counts["practice_runs"]}, []
    if op == "list":
        return sim.request("rest_list"), []
    if op == "judge":
        value = sim.request("rest_judge", target=int(arguments.get("target", 0)),
                            settle=bool(arguments.get("settle", True)))
        if value.get("settle_steps"):  # the operator held the scene a few steps until it came to rest
            sim.step_id = int(value["step_id"])
        counts["judges"] += 1
        _mech(mcp, sim, event="judge", **value)  # value carries the step id
        return value, []
    if op == "store":
        value = sim.request("rest_store", name=name)
        counts["stores"] += 1
        _mech(mcp, sim, event="store", name=name, step_id=sim.step_id)
        return value, []
    value = sim.request("rest_restore", name=name)
    sim.step_id = int(value["step_id"])
    mcp._rest_offsets[sim.episode_id] = int(value["discarded_steps"])
    mcp._human_evaluation_steps.clear()  # a revisited step id now shows another scene
    counts["restores"] += 1
    _mech(mcp, sim, event="restore", **value)
    packet, images = mcp._observation_packet(sim.request("teacher_observation"))
    packet["rest"] = value
    packet["performance_cost"] = mcp._performance_cost()
    return packet, images
