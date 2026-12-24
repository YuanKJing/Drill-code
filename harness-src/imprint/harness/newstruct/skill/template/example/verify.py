"""V (format example): the right flange is within ``tol`` of the target point (each block file is loaded on its own,
so a helper it needs is repeated here, or imported from newstruct)."""
import numpy as np

from newstruct.motion import Pose, parse_state, yaw_rot


def target_point(world, args, P):
    poses = [v for k, v in world.items() if k == args["object"]] or [v for v in world.values() if np.shape(v) == (7,)]
    obj = Pose.from_array(poses[0])
    return obj.pos + yaw_rot(obj.yaw()).apply(np.asarray(P["offset"], float))


def near(world, state, args, P):
    d = float(np.linalg.norm(parse_state(state)["R"].pos - target_point(world, args, P)))
    return d < P["tol"], {"dist_m": round(d, 4)}


CHECKS = {"near": near}
