---
name: learn-from-experts
description: Use the recorded demonstrations of this task in runtime/experts/ - each an RGB-D recording from one fixed camera (RGB video, keyframes, depth and camera calibration) plus the measured proprioception (gripper-centre poses, finger openings, joint positions), on other layouts, with no action rows - to learn approach and grasp geometry, gripper timing and the order of phases. Not a replay script.
---

# Learn from RGB-D demonstrations with proprioception

`runtime/experts/` holds {{ expert_demonstrations }} demonstrations of this task on other layouts, made by people
teleoperating this robot. Each was watched through one fixed RGB-D camera, the `agentview` camera you also observe
through. Each episode directory has `episode.json` (what it contains), `videos/agentview.mp4` (10 frames per second),
keyframes under `frames/` (`frames/index.json` gives each keyframe's frame number) and `depth.npz`: `depth_mm`
(depth in millimetres, one image per video frame, 0 = no reading), `intrinsics` (3x3, OpenCV convention) and
`cam2world_gl` (4x4 camera-to-world pose, OpenGL camera: looks along -Z, +Y up) and `state.npz`: per video frame the
measured `ee_pose` (gripper-centre xyz + quaternion wxyz, world frame, the frame of your proprioception), `gripper`
(finger opening, 0 closed .. 1 open; an object in the hand keeps the fingers apart), `joint_positions` (7) and
`timestamp` (s). No commanded action rows are given.

A summary made from these records is in `runtime/experts/brief.json`: the grasps and releases, the rest
boundaries (the gripper open after a sub-goal) and priors (gripper positions, lift heights) with their spread.
Never replay demonstration poses as motion: your layouts differ.

Use them to learn what works: where the gripper goes relative to the objects before contact, its orientation, when
it closes and opens, how high objects are lifted, where they are put and how doors, drawers and knobs are moved.
Find the objects and the gripper in the frames with your own perception code; RGB plus depth and the calibration
give their 3-D positions in the world frame. The layouts differ from yours: copying positions will not reproduce the
outcome. Read the files with your own code; they are read-only.
