---
name: robot-interface
description: The robot - one 7-joint arm with a parallel-jaw gripper - its action rows (the gripper centre's target pose as position + quaternion plus an open/close command; one servoed motion per row), its state vector, frames, the camera and motion response. Read before composing robot actions.
---

# Robot interface: one arm with a parallel gripper

One 7-joint arm stands at the table's edge and ends in a parallel-jaw gripper. An operational-space controller moves
the gripper to the pose of each row. `{{ robot.status }}` reports the exact action and state layouts and the
instruction.

## One action row = one servoed motion = one step

Each `{{ robot.step }}` row holds absolute targets (8 numbers):

| Slice | Meaning |
|---|---|
| `[0:3]` | gripper-centre position (m, world frame): the point between the fingertips |
| `[3:7]` | gripper orientation, quaternion `[w, x, y, z]` (world frame) |
| `[7]` | gripper: below 0.5 closes, 0.5 or more opens (the gripper is either open or closed) |

The controller drives the gripper centre straight toward the target (at most 5 cm and about 30 degrees per 0.05 s)
until it has converged (within 5 mm and 0.05 rad, the arm still, the fingers done) or 3 s have passed; one row
costs **one step** of the episode's step limit. There is no collision-aware planning: a long row moves in a
straight line and can sweep objects aside, so route around them with intermediate rows. A target the arm cannot
reach, or an object in the way, leaves the gripper short of it: compare the measured pose after the row with your
target. Closing takes about 0.4 s and stops on the object; the fingers open to about 9 cm.

`libero_hold(steps=n)` holds the last row for 0.5 s per step (each counts a step). `libero_rotation_math` converts
quaternions, rotation vectors and matrices and composes poses without an episode; scipy's `Rotation` does the same
in your own code (scipy uses `[x, y, z, w]` order).

## The measured state

| Slice | Meaning |
|---|---|
| `[0:7]` | gripper-centre pose: xyz (m) + quaternion wxyz |
| `[7]` | finger opening, measured, 0 closed .. 1 open (an object in the hand keeps it above 0) |
| `[8]` | the gripper's current command: 1 open, 0 closed |
| `[9:16]` | the 7 arm joint positions (rad) |

Build rows from the latest measured state and change only what you intend to move. There are no object positions
in the state; find objects in the images.

## Frames and start pose

- **World frame:** +z up; +x points away from the robot across the table, +y to the robot's left. The robot's base
  is at the table's near edge on the x axis (x = -0.66 m in kitchen scenes, -0.51 m in the living-room scene).
- The table top is near z = 0.90 m in kitchen scenes and z = 0.42 m in the living-room scene.
- At the start the gripper centre is about 0.3 m above the table near x = -0.21 m, y = 0 (living room: x = -0.06 m),
  pointing straight down with the gripper open, quaternion about `[0, 0.707, 0.707, 0]`: the fingers then close
  along the world y axis. Turning the gripper about the vertical axis turns the closing direction with it.

## Camera

- `agentview`: fixed, in front of the robot across the table, looking down at the table and toward the robot.
  Images are 256x256 RGB with depth. There is no wrist camera.

A motion reply returns a frame after every row.
{% if camera_geometry %}
Depth images and `camera_intrinsics` / `camera_poses` come with every observation; see
[object-localization](../object-localization/SKILL.md).
{% endif %}

## Related skills

- [object-localization](../object-localization/SKILL.md) for where objects are.
{% if expert_demonstrations %}
- [learn-from-experts](../learn-from-experts/SKILL.md) for the recorded demonstrations in `runtime/experts/`.
{% endif %}
