"""P: primitives (two arms). PRIMITIVES[name](robot, world, args, theta) -> dict. One object-level effect each (a
gripper is at the object, the object is held and raised, the object is at the target, the object is let go); act only
through `robot` (step / hold / observe). Rows are official rows: for the left then the right arm, wrist xyz,
quaternion wxyz, gripper (0 closed .. 1 open); each row is one planned motion and costs one step. Every primitive
takes `arm` ('left' or 'right'); the other arm keeps its measured pose and gripper.

`_move` and `_grip` are motion helpers, not primitives: do not register them. Grow a primitive by improving how it
produces its effect and give it the arguments the strategy needs to choose between variants (arm, side, offset, pose
names from params.json); keep the choice itself in strategy.json."""

ARM = {'left': (slice(0, 7), 14), 'right': (slice(7, 14), 15)}


def _arm(world, arm):
    pose, g = ARM[arm]; s = world.obs['state']
    return list(s[pose]), float(s[g])


def _row(world, arm, pose, grip):
    other = 'right' if arm == 'left' else 'left'
    op, og = _arm(world, other)
    mine, theirs = list(pose) + [float(grip)], op + [og]
    return mine + theirs if arm == 'left' else theirs + mine


def _move(robot, world, arm, target, quat=None, grip=None, waypoints=1):
    """Move `arm`'s wrist to `target` (xyz) / `quat` (wxyz; default current) in `waypoints` planned motions."""
    p0, g0 = _arm(world, arm); q = list(quat or p0[3:7]); g = g0 if grip is None else float(grip)
    n = max(1, int(waypoints))
    robot.step([_row(world, arm, [a + i / n * (b - a) for a, b in zip(p0[:3], target)] + q, g) for i in range(1, n + 1)])
    return [round(c, 4) for c in target]


def _grip(robot, world, arm, grip):
    """Set `arm`'s gripper (0 closed .. 1 open) keeping its wrist pose (one step)."""
    p, _ = _arm(world, arm)
    robot.step([_row(world, arm, p, grip)])


def _at(obj, offset):
    if obj is None:
        raise ValueError('object not located')
    return [c + o for c, o in zip(obj['center'], offset or [0, 0, 0])]


def approach(robot, world, args, theta):
    """Effect: `arm`'s open gripper is at a pre-grasp pose next to `object` (wrist offset from its centre, `quat`)."""
    target = _at(args['object'], args.get('offset'))
    _move(robot, world, args['arm'], target, args.get('quat'), args.get('grip', 1.0), args.get('waypoints', 1))
    return {'target': [round(c, 4) for c in target]}


def grasp(robot, world, args, theta):
    """Effect: `arm`'s gripper is closed around the object (command `grip`, e.g. $P.grip_closed)."""
    _grip(robot, world, args['arm'], args.get('grip', 0.0))
    return {}


def lift(robot, world, args, theta):
    """Effect: the object held by `arm` is raised by `height` (m)."""
    p, _ = _arm(world, args['arm'])
    target = [p[0], p[1], p[2] + float(args['height'])]
    _move(robot, world, args['arm'], target, args.get('quat'), None, args.get('waypoints', 1))
    return {'target': [round(c, 4) for c in target]}


def carry_to(robot, world, args, theta):
    """Effect: the object held by `arm` is at `target` (an object state) + `offset`, orientation `quat`."""
    target = _at(args['target'], args.get('offset'))
    _move(robot, world, args['arm'], target, args.get('quat'), None, args.get('waypoints', 1))
    return {'target': [round(c, 4) for c in target]}


def release(robot, world, args, theta):
    """Effect: `arm` lets the object go (gripper to `grip`) and its wrist backs off upward by `retreat` m."""
    _grip(robot, world, args['arm'], args.get('grip', 1.0))
    p, _ = _arm(world, args['arm'])
    if float(args.get('retreat', 0)):
        _move(robot, world, args['arm'], [p[0], p[1], p[2] + float(args['retreat'])])
    return {}


PRIMITIVES = {'approach': approach, 'grasp': grasp, 'lift': lift, 'carry_to': carry_to, 'release': release}
