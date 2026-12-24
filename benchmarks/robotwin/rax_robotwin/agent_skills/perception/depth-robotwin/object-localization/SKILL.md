---
name: object-localization
description: Convert pixels in the current camera images into metric 3-D points in the world frame using depth. Use to localize objects and contact points for wrist targets.
---

# Object localization: depth

Depth attachments give linear depth along each camera's optical axis, and observations carry
`camera_intrinsics` and `camera_poses` (camera pose in the world frame, quaternion `[w, x, y, z]`, OpenGL
convention: the camera looks along its -Z axis with +Y up; image row 0 is at the top).

`robotwin_pixel_to_position` back-projects up to 32 pixel selections from the **current** observation into
the world frame. Pass the observation's `step_id` as `observation_step_id`; any robot motion makes the
selection stale.

- Choose pixels on the object's visible surface near its centre, not on its edge: edge pixels often take the
  table's depth. `depth_spread_m` reports how much depth varies in the sampled window.
- `valid: false` means no usable depth at that pixel; pick another pixel or use the other camera.
- The returned point is on the surface facing the camera; offset toward the object's centre for a grasp.
- Cross-check the same feature from the head camera and a wrist camera: the world points should agree within a
  few millimetres. A close wrist-camera view gives the most accurate points.
- Points stay valid until something moves the object.
