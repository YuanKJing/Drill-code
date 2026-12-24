"""P (format example): an object-relative target. The target point is given in the object's heading frame (object
position, its yaw about z), so the same parameter works for any object position and rotation."""
import numpy as np

from newstruct.motion import Pose, yaw_rot


def object_pose(world, name):
    if name in world:
        return Pose.from_array(world[name])
    for value in world.values():  # example only: the first object pose in the world
        if np.shape(value) == (7,):
            return Pose.from_array(value)
    raise KeyError("no object pose in the world")


def target_point(world, args, P):
    obj = object_pose(world, args["object"])
    return obj.pos + yaw_rot(obj.yaw()).apply(np.asarray(P["offset"], float))


def reach_above(robot, world, args, P):
    robot.move(int(P["t_reach"]), R=Pose(target_point(world, args, P), robot.cmd.R.rot), hold=10)


PRIMITIVES = {"reach_above": reach_above}
