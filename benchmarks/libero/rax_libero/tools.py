"""LIBERO MCP tool schemas and host-side request validation (pure Python + numpy); RoboTwin's tools for one arm.

Rows (8): gripper-centre position (m, world), orientation as a quaternion wxyz (world), gripper (< 0.5 closes,
>= 0.5 opens); absolute targets, each row servoed to convergence by the arm's controller. Pixel geometry and rotation
arithmetic reuse DexJoCo's pure helpers (same camera convention: OpenGL, -Z forward, +Y up).
"""
from __future__ import annotations

import math

from services.dexjoco import rotation_math as RM
from services.dexjoco.tools import pixel_to_world, world_to_pixel  # noqa: F401  (re-exported)
from services.libero import tasks as TK
from services.simulator.io import RejectedBeforeAction, reject_unless

STATUS, OBSERVE = "libero_status", "libero_observe"
STEP, HOLD = "libero_step", "libero_hold"
PIXEL_TO_POSITION = "libero_pixel_to_position"
ROTATION_MATH = "libero_rotation_math"
REST = "libero_rest"  # practice mode only
REST_OPS = ("store", "restore", "judge", "list", "practiced", "practice_start")
ROBOT_TOOLS = frozenset({STATUS, OBSERVE, STEP, HOLD, PIXEL_TO_POSITION, ROTATION_MATH, REST})
MUTATING = frozenset({STEP, HOLD})
MAX_ACTION_ROWS = TK.MAX_ACTION_ROWS
FRAME_STRIDE = TK.FRAME_STRIDE
CAMERAS = TK.CAMERAS
OPERATIONS = tuple(op for op in RM.OPERATIONS if op != "row_from_state")  # DexJoCo state layout only
ROW = (f"one motion of the arm to the row's pose, servoed until it converges (5 mm, 0.05 rad, arm still, gripper "
       f"done; at most {TK.ROW_MAX_CONTROL_STEPS * TK.CONTROL_SECONDS:g} s); one row = one step of the step limit")


def action_layout():
    return {"dim": TK.ACTION_DIM, "fields": [
        {"slice": [0, 3], "name": "gripper_centre_position_m", "frame": "world",
         "note": "the point between the fingertips"},
        {"slice": [3, 7], "name": "gripper_quaternion_wxyz", "frame": "world"},
        {"slice": [7, 8], "name": "gripper", "note": "< 0.5 closes, >= 0.5 opens (the gripper is open or closed)"}],
        "semantics": f"absolute targets; each row is {ROW}"}


def state_layout():
    return {"dim": TK.STATE_DIM, "fields": [
        {"slice": [0, 7], "name": "gripper_centre_pose", "frame": "world", "note": "xyz (m) + quaternion wxyz"},
        {"slice": [7, 8], "name": "gripper", "note": "0 closed .. 1 open (measured finger opening; an object in "
                                                     "the hand keeps it apart)"},
        {"slice": [8, 9], "name": "gripper_command", "note": "the gripper's current command: 1 open, 0 closed"},
        {"slice": [9, 16], "name": "joint_positions", "note": "the 7 arm joints (rad)"}]}


_NUMBER = {"type": "number"}


def tool_definitions():
    return [
        {"name": STATUS, "description": "Episode status, step budget, action and state layouts, cameras and "
                                        "instruction. No physics.",
         "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
        {"name": OBSERVE, "description": (
            "Current observation: the fixed scene camera's RGB and depth attachments, calibration, the state vector "
            "(gripper pose, gripper opening, joints) and the episode's instruction. No physics."),
         "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
        {"name": STEP, "description": (
            f"Execute 1..{MAX_ACTION_ROWS} rows; each is {ROW}: 8 numbers [gripper-centre xyz (m, world), "
            "quaternion wxyz, gripper < 0.5 closes, >= 0.5 opens]. Targets are absolute. Stops early when the "
            "episode ends. Returns a frame after every row."),
         "inputSchema": {"type": "object", "required": ["actions"], "additionalProperties": False, "properties": {
             "actions": {"type": "array", "minItems": 1, "maxItems": MAX_ACTION_ROWS,
                         "items": {"type": "array", "items": _NUMBER, "minItems": TK.ACTION_DIM,
                                   "maxItems": TK.ACTION_DIM}}}}},
        {"name": HOLD, "description": (
            f"Hold the last row for 1..{MAX_ACTION_ROWS} rows of {TK.HOLD_CONTROL_STEPS * TK.CONTROL_SECONDS:g} s each "
            "(before any row: the measured pose and the current gripper); each counts one step of the step limit."),
         "inputSchema": {"type": "object", "required": ["steps"], "additionalProperties": False, "properties": {
             "steps": {"type": "integer", "minimum": 1, "maximum": MAX_ACTION_ROWS}}}},
        {"name": PIXEL_TO_POSITION, "description": (
            "Back-project 1..32 pixels of the current observation's depth image into world-frame points (m), "
            "using the camera's calibration. Pass the observation's step_id."),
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
            "(objects still, the gripper open). op=restore brings that state back as an operator would: objects "
            "that moved are put back by hand and the arm returns to the stored pose; it costs robot time (operator "
            "10 s + 6 s per object put back; 2 s when only the arm returns; recorded, not budgeted) and resets the "
            "step count to the stored one. op=judge asks the operator to look at the scene now (3 s, recorded, not "
            "budgeted): it returns ok when at least `target` of the task's sub-goals are done and the scene is at "
            "rest, with the count (`progress`, `of`). op=list names the stored states. op=practice_start and "
            "op=practiced are sent by practice_cli.py practice when the inner loop starts and ends. The stored "
            "content is never shown."),
         "inputSchema": {"type": "object", "required": ["op"], "additionalProperties": False, "properties": {
             "op": {"type": "string", "enum": list(REST_OPS)},
             "name": {"type": "string", "pattern": "^[A-Za-z0-9_.-]{1,40}$"},
             "target": {"type": "integer", "minimum": 0, "maximum": 10}}}},
        {"name": ROTATION_MATH, "description": (
            "Rotation and pose arithmetic for libero_step rows (scipy Rotation: rotation vector <-> quaternion "
            "wxyz). Operations: convert_rotation, compose_pose, relative_pose, flange_target (here: the gripper-centre "
            "pose that puts a point fixed to the gripper at point_target_m). near_rotation_vector keeps consecutive "
            "rows on the same side of the angle-pi boundary. Pure geometry: needs no episode."),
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
                      f"each action row must have {TK.ACTION_DIM} numbers: xyz, quaternion wxyz, gripper")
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
        reject_unless(op in REST_OPS, f"op must be one of {', '.join(REST_OPS)}")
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
        raise RejectedBeforeAction(f"Unknown tool: {name}")


def rotation_math(arguments):
    return RM.rotation_math(arguments)
