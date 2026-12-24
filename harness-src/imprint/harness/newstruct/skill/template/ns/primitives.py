"""P: primitives. ``PRIMITIVES[name](robot, world, args, P)`` moves the robot; targets are poses in object frames
(newstruct.motion.Pose), turned into flange targets with the object's pose in ``world``.
``robot.move(n, R=, L=, Rh=, Lh=, hold=)`` interpolates the commanded state over n steps of 0.02 s (an arm or hand not
given keeps its command, so the two arms can act in one move); ``robot.hold(n)``; ``robot.cmd`` (commanded poses);
``robot.state()``; ``robot.remaining`` (steps left of the 1500)."""

PRIMITIVES = {}
