"""P: primitives (one arm). PRIMITIVES[name](robot, world, args, theta) -> dict. One object-level effect each (the
gripper is at the object, the object is held and raised, the object is at the target, the object is let go); act only
through `robot` (step / hold / observe). Rows are official rows: gripper-centre xyz, quaternion wxyz, gripper (< 0.5
closes, >= 0.5 opens); each row is one motion, servoed until it converges, and costs one step.

`_move` and `_grip` are motion helpers, not primitives: do not register them. Grow a primitive by improving how it
produces its effect and give it the arguments the strategy needs to choose between variants (side, offset, pose
names from params.json); keep the choice itself in strategy.json."""


def _pose(world):
    s = world.obs['state']
    return list(s[0:7]), float(s[8])  # pose, the gripper's command (1 open, 0 closed)


def _move(robot, world, target, quat=None, grip=None, waypoints=1):
    """Move the gripper centre to `target` (xyz) / `quat` (wxyz; default current) in `waypoints` rows."""
    p0, g0 = _pose(world); q = list(quat or p0[3:7]); g = g0 if grip is None else float(grip)
    n = max(1, int(waypoints))
    robot.step([[a + i / n * (b - a) for a, b in zip(p0[:3], target)] + q + [g] for i in range(1, n + 1)])
    return [round(c, 4) for c in target]


def _grip(robot, world, grip):
    """Set the gripper (< 0.5 closes, >= 0.5 opens) keeping the pose (one step)."""
    p, _ = _pose(world)
    robot.step([p + [float(grip)]])


def _at(obj, offset):
    if obj is None:
        raise ValueError('object not located')
    return [c + o for c, o in zip(obj['center'], offset or [0, 0, 0])]


def approach(robot, world, args, theta):
    """Effect: the open gripper is at a pre-grasp pose next to `object` (offset from its centre, `quat`)."""
    target = _at(args['object'], args.get('offset'))
    _move(robot, world, target, args.get('quat'), args.get('grip', 1.0), args.get('waypoints', 1))
    return {'target': [round(c, 4) for c in target]}


def grasp(robot, world, args, theta):
    """Effect: the gripper is closed around the object (command `grip`, e.g. $P.grip_closed)."""
    _grip(robot, world, args.get('grip', 0.0))
    return {}


def lift(robot, world, args, theta):
    """Effect: the held object is raised by `height` (m)."""
    p, _ = _pose(world)
    target = [p[0], p[1], p[2] + float(args['height'])]
    _move(robot, world, target, args.get('quat'), None, args.get('waypoints', 1))
    return {'target': [round(c, 4) for c in target]}


def carry_to(robot, world, args, theta):
    """Effect: the held object is at `target` (an object state) + `offset`, orientation `quat`."""
    target = _at(args['target'], args.get('offset'))
    _move(robot, world, target, args.get('quat'), None, args.get('waypoints', 1))
    return {'target': [round(c, 4) for c in target]}


def release(robot, world, args, theta):
    """Effect: the gripper lets the object go (gripper to `grip`) and backs off upward by `retreat` m."""
    _grip(robot, world, args.get('grip', 1.0))
    p, _ = _pose(world)
    if float(args.get('retreat', 0)):
        _move(robot, world, [p[0], p[1], p[2] + float(args['retreat'])])
    return {}


PRIMITIVES = {'approach': approach, 'grasp': grasp, 'lift': lift, 'carry_to': carry_to, 'release': release}
