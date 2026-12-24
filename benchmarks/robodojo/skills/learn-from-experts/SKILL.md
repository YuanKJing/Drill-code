---
name: learn-from-experts
description: Use the recorded demonstrations of this task in runtime/experts/ - head-camera keyframes plus both wrists' measured poses, the grippers and joints, on other layouts - to learn which arm does what, approach and grasp geometry, gripper timing, lift and release heights and the order of phases. Not a replay script.
---

# Learn from demonstrations with proprioception

`runtime/experts/` holds three teleoperated demonstrations of this task on other layouts (the RoboDojo dataset,
25 Hz). Each `demo-<k>/` has `episode.json` (instruction, frame count, camera intrinsics), head-camera RGB keyframes
under `frames/` (`frames/index.json` gives each keyframe's frame number) and `state.npz`: per frame the measured
`left_wrist_pose`, `right_wrist_pose` (xyz + quaternion wxyz, environment-origin metres: the frame of your
`eef_positions`), `left_gripper`, `right_gripper` (0 closed .. 1 open), `joint_positions` (14: 6 joints + gripper per
arm, left then right) and `timestamp`. No commanded actions are given.

`runtime/experts/brief.json` summarises them: the grasps and releases, the stages (rest boundaries: objects still,
both grippers open after a placement) and priors (wrist positions, lift and release heights) with their spread.

Use them to learn what works: which arm takes which object, where the gripper is relative to the object before
contact, when it closes and opens, how high objects are lifted and where they are released. Heights transfer
directly; positions in x / y depend on the layout: express them relative to the objects you locate. Never replay the
demonstrated poses as motion. The files are read-only.
