---
name: robot-interface
description: The robot - two 6-joint arms with parallel-jaw grippers - its action rows (both wrists' target poses as position + quaternion plus gripper values; one planned motion per row), its state vector, frames, cameras and motion response. Read before composing robot actions.
---

# Robot interface: two arms with parallel grippers

Two 6-joint arms stand at the back edge of the table, side by side, each ending in a parallel-jaw gripper.
`{{ robot.status }}` reports the exact action and state layouts and the episode's own instruction.

## One action row = one planned motion = one step

Each `{{ robot.step }}` row holds absolute targets for both arms (16 numbers):

| Slice | Meaning |
|---|---|
| `[0:3]` | left wrist position (m, world frame) |
| `[3:7]` | left wrist orientation, quaternion `[w, x, y, z]` (world frame) |
| `[7]` | left gripper: 0 = closed, 1 = open |
| `[8:11]` | right wrist position (m, world frame) |
| `[11:15]` | right wrist orientation, quaternion `[w, x, y, z]` |
| `[15]` | right gripper: 0 = closed, 1 = open |

The simulator plans a collision-aware path to each wrist target and executes it, then moves the grippers;
one row costs **one step** of the episode's step limit (a few hundred steps per task). An arm whose target
equals its measured pose stays put. A target the planner cannot reach leaves that arm where it is: compare the
measured pose after the row with your target. The wrist pose is not the fingertip: the fingers extend about
0.12 m beyond the wrist along the wrist's local x axis (the approach direction).

`robotwin_hold(steps=n)` repeats the last row (each repeat costs a step). `robotwin_rotation_math` converts
quaternions, rotation vectors and matrices and composes poses without an episode; scipy's `Rotation` does the
same in your own code (scipy uses `[x, y, z, w]` order).

## The measured state

| Slice | Meaning |
|---|---|
| `[0:7]` | left wrist pose: xyz (m) + quaternion wxyz |
| `[7:14]` | right wrist pose |
| `[14]`, `[15]` | left / right gripper, measured, 0 closed .. 1 open |
| `[16:30]` | joint positions: left 6 arm joints + gripper, right 6 + gripper |

Build rows from the latest measured state and change only what you intend to move. There are no object
positions in the state; find objects in the images.

## Frames and start pose

- **World frame:** +z up; the table top is near z = 0.74 m (it can be up to 3 cm lower in randomized scenes);
  the arms stand near y = -0.3 m and reach forward (+y) over the table; +x is to the robot's right.
- At the start both wrists are near z = 0.94 m, the left at x = -0.30 m and the right at x = +0.31 m, pointing
  forward with the grippers open (quaternion about `[0.70, 0, 0, 0.71]`).

## Cameras

- `head_camera`: fixed above the arms, looking down at the table; `front_camera`: fixed, facing the robot.
- `left_camera`, `right_camera`: on each wrist, moving with it.

Images are 320x240 RGB. A motion reply returns a frame after every row.
{% if camera_geometry %}
Depth images and `camera_intrinsics` / `camera_poses` come with every observation; see
[object-localization](../object-localization/SKILL.md).
{% endif %}

## Related skills

- [object-localization](../object-localization/SKILL.md) for where objects are.
{% if expert_demonstrations %}
- [learn-from-experts](../learn-from-experts/SKILL.md) for the recorded demonstrations in `runtime/experts/`.
{% endif %}
