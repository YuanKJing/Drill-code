"""V: checks. ``CHECKS[name](world, state, args, P) -> (ok, evidence)``; ``world`` as ground.locate returns it,
``state`` the 46-d proprio, ``args`` the phase's args, ``P`` the parameters (``P["name"]``). Evidence: a small
JSON-able dict of the numbers the decision used."""

CHECKS = {}
