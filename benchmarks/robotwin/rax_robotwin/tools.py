"""RoboTwin MCP tool schemas and host-side request validation (pure Python + numpy).

Rows (16): for the left then the right arm, wrist position (m, world), wrist orientation as a quaternion wxyz (world),
gripper 0 = closed .. 1 = open; absolute targets, one planned motion per row. Pixel geometry and rotation arithmetic reuse DexJoCo's pure
helpers (same camera convention: OpenGL, -Z forward, +Y up; same scipy rotation-vector conversion).
"""
from __future__ import annotations

import math

from services.dexjoco import rotation_math as RM
from services.dexjoco.tools import pixel_to_world, world_to_pixel  # noqa: F401  (re-exported)
from services.robotwin import tasks as TK
from services.simulator.io import RejectedBeforeAction, reject_unless

STATUS, OBSERVE = "robotwin_status", "robotwin_observe"
STEP, HOLD = "robotwin_step", "robotwin_hold"
PIXEL_TO_POSITION = "robotwin_pixel_to_position"
ROTATION_MATH = "robotwin_rotation_math"
REST = "robotwin_rest"  # practice mode only (jmy 2026-11-24)
ROBOT_TOOLS = frozenset({STATUS, OBSERVE, STEP, HOLD, PIXEL_TO_POSITION, ROTATION_MATH, REST})
MUTATING = frozenset({STEP, HOLD})
MAX_ACTION_ROWS = TK.MAX_ACTION_ROWS
FRAME_STRIDE = TK.FRAME_STRIDE
CAMERAS = TK.CAMERAS
OPERATIONS = tuple(op for op in RM.OPERATIONS if op != "row_from_state")  # DexJoCo state layout only


def action_layout():
    fields = []
    for k, arm in enumerate(('left', 'right')):
        o = 8 * k
        fields += [{"slice": [o, o + 3], "name": f"{arm}_wrist_position_m", "frame": "world"},
                   {"slice": [o + 3, o + 7], "name": f"{arm}_wrist_quaternion_wxyz", "frame": "world"},
                   {"slice": [o + 7, o + 8], "name": f"{arm}_gripper", "note": "0 = closed, 1 = open"}]
    return {"dim": TK.ACTION_DIM, "fields": fields,
            "semantics": "absolute targets; each row is one planned motion of both arms to these wrist poses (the "
                         "simulator's motion planner), then the grippers move; one row = one step of the step limit"}


def state_layout():
    return {"dim": TK.STATE_DIM, "fields": [
        {"slice": [0, 7], "name": "left_wrist_pose", "frame": "world", "note": "xyz (m) + quaternion wxyz"},
        {"slice": [7, 14], "name": "right_wrist_pose", "frame": "world", "note": "xyz (m) + quaternion wxyz"},
        {"slice": [14, 15], "name": "left_gripper", "note": "0 closed .. 1 open (measured)"},
        {"slice": [15, 16], "name": "right_gripper", "note": "0 closed .. 1 open (measured)"},
        {"slice": [16, 30], "name": "joint_positions", "note": "left 6 arm joints + gripper, right 6 + gripper"}]}


_NUMBER = {"type": "number"}


def tool_definitions():
    return [
        {"name": STATUS, "description": "Episode status, step budget, action and state layouts, cameras and "
                                        "instruction. No physics.",
         "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
        {"name": OBSERVE, "description": (
            "Current observation: the head, front and both wrist cameras' RGB and depth attachments, calibration, the state "
            "vector (wrist poses, grippers, joints) and the episode's instruction. No physics."),
         "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
        {"name": STEP, "description": (
            f"Execute 1..{MAX_ACTION_ROWS} rows, each one planned motion and one step of the step limit: 16 numbers, "
            "for the left then the right arm [wrist xyz (m, world), wrist quaternion wxyz, gripper 0 closed .. 1 "
            "open]. Targets are absolute. Stops early when the episode ends. Returns a frame after every row."),
         "inputSchema": {"type": "object", "required": ["actions"], "additionalProperties": False, "properties": {
             "actions": {"type": "array", "minItems": 1, "maxItems": MAX_ACTION_ROWS,
                         "items": {"type": "array", "items": _NUMBER, "minItems": TK.ACTION_DIM,
                                   "maxItems": TK.ACTION_DIM}}}}},
        {"name": HOLD, "description": (
            f"Repeat the last row 1..{MAX_ACTION_ROWS} times (before any row: the measured wrist poses and grippers); "
            "each repeat counts one step of the step limit."),
         "inputSchema": {"type": "object", "required": ["steps"], "additionalProperties": False, "properties": {
             "steps": {"type": "integer", "minimum": 1, "maximum": MAX_ACTION_ROWS}}}},
        {"name": PIXEL_TO_POSITION, "description": (
            "Back-project 1..32 pixels of the current observation's depth images into world-frame points (m), "
            "using each camera's calibration. Pass the observation's step_id."),
         "inputSchema": {"type": "object", "required": ["observation_step_id", "selections"],
                         "additionalProperties": False, "properties": {
                             "observation_step_id": {"type": "integer"},
                             "selections": {"type": "array", "minItems": 1, "maxItems": 32, "items": {
                                 "type": "object", "required": ["camera", "u", "v"], "additionalProperties": False,
                                 "properties": {"camera": {"type": "string", "enum": list(CAMERAS)},
                                                "u": _NUMBER, "v": _NUMBER}}},
                             "depth_window_radius": {"type": "integer", "minimum": 0, "maximum": 5}}}},
        {"name": REST, "description": (
            "Rest states for practice inside one exploration episode. op=store saves the current scene under a name "
            "(objects still, both grippers open). op=restore brings that state back as an operator would: objects "
            "that moved are put back by hand (a few millimetres and degrees of placement error) and the arms return "
            "to the stored pose; it costs robot time (operator 10 s + 6 s per object put back; 2 s when only the arms "
            "return; recorded, not budgeted) and resets the step count to the stored one. op=judge asks the operator "
            "to look at the scene now (3 s, recorded, not budgeted): it returns ok when at least `target` of the task's "
            "sub-goals are done and the scene is at rest, with the count (`progress`, `of`). op=list names the stored "
            "states. op=practice_start and op=practiced are sent by practice_cli.py practice when the inner loop starts and ends. "
            "The stored content is never shown."),
         "inputSchema": {"type": "object", "required": ["op"], "additionalProperties": False, "properties": {
             "op": {"type": "string", "enum": ["store", "restore", "judge", "list", "practiced", "practice_start"]},
             "name": {"type": "string", "pattern": "^[A-Za-z0-9_.-]{1,40}$"},
             "target": {"type": "integer", "minimum": 0, "maximum": 10}}}},
        {"name": ROTATION_MATH, "description": (
            "Rotation and pose arithmetic for robotwin_step rows (scipy Rotation: rotation vector <-> quaternion "
            "wxyz). Operations: convert_rotation, compose_pose, relative_pose, flange_target (here: the wrist pose "
            "that puts a point fixed to the gripper at point_target_m). near_rotation_vector keeps consecutive rows "
            "on the same side of the angle-pi boundary. Pure geometry: needs no episode."),
         "inputSchema": {"type": "object", "required": ["operation"], "additionalProperties": True, "properties": {
             "operation": {"type": "string", "enum": list(OPERATIONS)}}}},
    ]


def _only(arguments, allowed):
    unknown = set(arguments) - set(allowed)
    reject_unless(not unknown, f"Unknown arguments: {sorted(unknown)}")


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_actions(actions):
    reject_unless(isinstance(actions, list) and 1 <= len(actions) <= MAX_ACTION_ROWS,
                  f"actions must be a list of 1..{MAX_ACTION_ROWS} rows")
    for row in actions:
        reject_unless(isinstance(row, list) and len(row) == TK.ACTION_DIM,
                      f"each action row must have {TK.ACTION_DIM} numbers: left xyz, quaternion wxyz, gripper, then right")
        reject_unless(all(_finite(v) for v in row), "action rows must contain finite numbers")


def validate_request(name, arguments, **_):
    reject_unless(isinstance(arguments, dict), "arguments must be an object")
    if name in (STATUS, OBSERVE):
        _only(arguments, ())
    elif name == STEP:
        _only(arguments, ("actions",))
        validate_actions(arguments.get("actions"))
    elif name == HOLD:
        _only(arguments, ("steps",))
        steps = arguments.get("steps")
        reject_unless(type(steps) is int and 1 <= steps <= MAX_ACTION_ROWS,
                      f"steps must be an integer 1..{MAX_ACTION_ROWS}")
    elif name == REST:
        _only(arguments, ("op", "name", "target"))
        op = arguments.get("op")
        reject_unless(op in ("store", "restore", "judge", "list", "practiced", "practice_start"), "op must be store, restore, judge, list, practiced or practice_start")
        reject_unless(op in ("list", "judge", "practice_start") or isinstance(arguments.get("name"), str), "name is required")
        reject_unless(op != "judge" or type(arguments.get("target")) is int, "judge needs an integer target")
    elif name == ROTATION_MATH:
        reject_unless(arguments.get("operation") in OPERATIONS, f"operation must be one of {', '.join(OPERATIONS)}")
        RM.validate(arguments)
    elif name == PIXEL_TO_POSITION:
        _only(arguments, ("observation_step_id", "selections", "depth_window_radius"))
        reject_unless(type(arguments.get("observation_step_id")) is int, "observation_step_id must be an integer")
        selections = arguments.get("selections")
        reject_unless(isinstance(selections, list) and 1 <= len(selections) <= 32, "selections must have 1..32 items")
        for item in selections:
            reject_unless(isinstance(item, dict) and set(item) == {"camera", "u", "v"}, "selection needs camera, u, v")
            reject_unless(item["camera"] in CAMERAS, f"unknown camera {item['camera']!r}")
            reject_unless(_finite(item["u"]) and _finite(item["v"]), "pixel coordinates must be finite numbers")
        radius = arguments.get("depth_window_radius", 1)
        reject_unless(type(radius) is int and 0 <= radius <= 5, "depth_window_radius must be 0..5")
    else:
        raise RejectedBeforeAction(f"Unknown RoboTwin tool: {name}")


def rotation_math(arguments):
    return RM.rotation_math(arguments)
