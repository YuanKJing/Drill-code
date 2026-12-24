---
name: learn-from-experts
description: Use the recorded demonstrations of this task in runtime/experts/ - each an RGB-D recording from one fixed camera (RGB video, keyframes, depth and camera calibration) plus the measured proprioception (wrist poses, gripper openings, joint positions), on other layouts, with no action rows - to learn which arm does what, approach and grasp geometry, gripper timing and the order of phases. Not a replay script.
---

# Learn from RGB-D demonstrations with proprioception

`runtime/experts/` holds {{ expert_demonstrations }} demonstrations of this task on other layouts. Each was
watched through one fixed RGB-D camera, the head camera you also observe through. Each episode directory has
`episode.json` (what it contains), `videos/head_camera.mp4`, keyframes under `frames/` (`frames/index.json`
gives each keyframe's frame number) and `depth.npz`: `depth_mm` (head-camera depth in millimetres, one image
per video frame, 0 = no reading), `intrinsics` (3x3, OpenCV convention) and `cam2world_gl` (4x4 camera-to-world
pose, OpenGL camera: looks along -Z, +Y up) and `state.npz`: per video frame the measured `left_wrist_pose`,
`right_wrist_pose` (xyz + quaternion wxyz, world frame, the frame of your proprioception), `left_gripper`,
`right_gripper` (0 closed .. 1 open), `joint_positions` (14: 6 joints + gripper per arm, left then right) and
`timestamp`, as a teleoperated demonstration records them. No commanded action rows are given.

A summary made from these records is in `runtime/experts/brief.json` when generated: the grasps, releases and
handovers, the rest boundaries (both grippers open after a placement) and priors (wrist positions, lift heights)
with their spread. Never replay demonstration poses as motion: your layouts differ.

Use them to learn what works: which arm takes which object, where the gripper goes relative to the objects
before contact, when it closes and opens, how high objects are lifted and where they are put. Find the objects
and the grippers in the frames with your own perception code; RGB plus depth and the calibration give their
3-D positions in the world frame. The layouts, and possibly the scene's appearance, differ from yours:
copying positions will not reproduce the outcome. Read the files with your own code; they are read-only.
