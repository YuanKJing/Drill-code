"""V: checks. CHECKS[name](world, args, theta) -> (ok, evidence dict). Never read the benchmark's success flag."""
import math


def _dist(a, b):
    return math.dist(a, b)


def located(world, args, theta):
    state = world.objects.get(args['object'])
    return state is not None, {'found': state is not None}


def lifted(world, args, theta):
    """Object's top is at least `min_rise` above its first observed top (object moved with the hand)."""
    first = next((h.get(args['object']) for h in world.history if h.get(args['object'])), None)
    state = world.objects.get(args['object'])
    if not state or first is None:
        return False, {'state': state is not None}
    rise = state['center'][2] - first[2]
    return rise >= args.get('min_rise', 0.04), {'rise': round(rise, 4)}


def near(world, args, theta):
    """Two located objects within `max_dist` (m), optionally only in the xy plane."""
    a, b = world.objects.get(args['a']), world.objects.get(args['b'])
    if not a or not b:
        return False, {'a': a is not None, 'b': b is not None}
    pa, pb = (a['center'][:2], b['center'][:2]) if args.get('xy') else (a['center'], b['center'])
    d = _dist(pa, pb)
    return d <= args['max_dist'], {'dist': round(d, 4)}


CHECKS = {'located': located, 'lifted': lifted, 'near': near}
