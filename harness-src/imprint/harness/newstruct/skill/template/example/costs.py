"""Cost (format example): distance of the right flange to the target point at the end of the rollout (true object
poses from the trace), plus a small time term; a passing outcome (distance < tol) always scores below a failing one."""
import numpy as np

from newstruct.motion import Pose, parse_state, yaw_rot


def target_point(world, args, P):
    poses = [v for k, v in world.items() if k == args["object"]] or [v for v in world.values() if np.shape(v) == (7,)]
    obj = Pose.from_array(poses[0])
    return obj.pos + yaw_rot(obj.yaw()).apply(np.asarray(P["offset"], float))


def reach_cost(trace, world0, args, P):
    if not trace:
        return 10.0
    step, state, objects = trace[-1]
    d = float(np.linalg.norm(parse_state(state)["R"].pos - target_point(objects, args, P)))
    return (0.0 if d < P["tol"] else 1.0) + d + 1e-4 * len(trace)


COSTS = {"reach_above": reach_cost}
