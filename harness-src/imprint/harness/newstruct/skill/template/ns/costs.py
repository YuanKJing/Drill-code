"""Costs for the simulator search (inner loop only). ``COSTS[phase name](trace, world0, args, P) -> float``, lower is
better; ``trace`` = [(step, state46, true objects)] of one rollout of the phase, ``world0`` = true objects at its
start. Make reaching the phase's goal dominate (every outcome that passes the check scores better than every one that
fails); secondary terms (tilt, time, disturbance) only order outcomes of the same kind."""

COSTS = {}
