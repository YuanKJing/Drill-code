"""P: primitives (two ARX X5 arms). PRIMITIVES[name](robot, world, args, theta) -> dict. One object-level effect each
(a gripper is at the object, the object is held and raised, the object is at the target, the object is let go); act
only through `robot` (robot.call(<robodojo tool>, ...), robot.step(rows), robot.observe()). Every primitive takes
`arm` ('left' or 'right'); the other arm keeps its measured pose and gripper. Wrist poses are absolute link6 poses
in environment-origin metres with wxyz quaternions (the frame of `eef_positions` and of the demonstrations' state.npz).

`_move` and `_grip` are motion helpers, not primitives: do not register them. `_move` plans with
`robodojo_free_space_move` (cuRobo; check `transition.goal_reached` in its reply); `_grip` sends bounded EEF
waypoints that keep both wrists where they are. Grow a primitive by improving how it produces its effect and give it
the arguments the strategy needs (arm, offsets, heights from params.json); keep the choice itself in strategy.json."""
import obs as O


def _move(robot, world, arm, target, quat=None):
    """Plan and execute `arm`'s wrist to `target` (xyz) / `quat` (wxyz; default the current one). Returns the reply's
    goal_reached flag (None when the reply does not say)."""
    _, q, _ = O.wrist(world.obs, arm)
    reply = robot.call('robodojo_free_space_move', arm=arm,
                       target={'position': [float(c) for c in target], 'quaternion_wxyz': [float(c) for c in (quat or q)]})
    try:
        import json
        text = json.loads(next(b['text'] for b in reply['content'] if b.get('type') == 'text'))
        return (text.get('transition') or {}).get('goal_reached')
    except Exception:
        return None


def _grip(robot, world, arm, opening, steps=8):
    """Set `arm`'s gripper (0 closed .. 1 open) over `steps` waypoints, both wrists held at their measured poses."""
    target = {}
    for a in ('left', 'right'):
        p, q, g = O.wrist(world.obs, a)
        o = float(opening) if a == arm else g
        target[a] = {'position': p, 'quaternion_wxyz': q, 'gripper_closed': o < 0.5, 'gripper_opening': o}
    robot.call('robodojo_step_eef', targets=[target] * int(steps))


def _at(obj, offset):
    if obj is None:
        raise ValueError('object not located')
    return [c + o for c, o in zip(obj['center'], offset or [0, 0, 0])]


def approach(robot, world, args, theta):
    """Effect: `arm`'s open gripper is at a pre-grasp pose next to `object` (wrist offset from its centre, `quat`)."""
    target = _at(args['object'], args.get('offset'))
    reached = _move(robot, world, args['arm'], target, args.get('quat'))
    return {'target': [round(c, 4) for c in target], 'goal_reached': reached}


def grasp(robot, world, args, theta):
    """Effect: `arm`'s gripper is closed around the object (command `grip`, e.g. $P.grip_closed)."""
    _grip(robot, world, args['arm'], args.get('grip', 0.0))
    return {}


def lift(robot, world, args, theta):
    """Effect: the object held by `arm` is raised by `height` (m)."""
    p, q, _ = O.wrist(world.obs, args['arm'])
    target = [p[0], p[1], p[2] + float(args['height'])]
    return {'target': [round(c, 4) for c in target], 'goal_reached': _move(robot, world, args['arm'], target, q)}


def carry_to(robot, world, args, theta):
    """Effect: the object held by `arm` is at `target` (an object state) + `offset`, orientation `quat`."""
    target = _at(args['target'], args.get('offset'))
    return {'target': [round(c, 4) for c in target], 'goal_reached': _move(robot, world, args['arm'], target, args.get('quat'))}


def release(robot, world, args, theta):
    """Effect: `arm` lets the object go (gripper to `grip`) and its wrist backs off upward by `retreat` m."""
    _grip(robot, world, args['arm'], args.get('grip', 1.0))
    if float(args.get('retreat', 0)):
        world.refresh()
        p, q, _ = O.wrist(world.obs, args['arm'])
        _move(robot, world, args['arm'], [p[0], p[1], p[2] + float(args['retreat'])], q)
    return {}


PRIMITIVES = {'approach': approach, 'grasp': grasp, 'lift': lift, 'carry_to': carry_to, 'release': release}
