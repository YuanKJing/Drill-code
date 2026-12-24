"""Operator-only ordered-layer judgement; never copied into learner bundles.

Uses the custom environment's geometry/tolerances. Only counts the contiguous
correct bottom prefix; an upper block in isolation cannot earn layer credit.
"""
import numpy as np

def truth(sim, rest):
    from services.dexjoco.block_stack_config import SIDE, XY_TOL, HEIGHT_TOL, LINEAR_TOL, ANGULAR_TOL
    raw = sim.raw
    count, previous = 0, None
    for i, name in enumerate(raw._block_names):
        body = raw._data.body(name)
        pos = body.xpos
        if (np.linalg.norm(pos[:2] - raw.target[:2]) > XY_TOL or
            abs(pos[2] - (raw.target[2] + SIDE * (i + .5))) > HEIGHT_TOL or
            body.xmat.reshape(3, 3)[2, 2] <= .98 or
            (previous is not None and np.linalg.norm(pos[:2] - previous[:2]) > XY_TOL)):
            break
        count += 1
        previous = pos.copy()
    static = all(np.linalg.norm(raw._data.qvel[raw._block_qvel[n]:raw._block_qvel[n]+3]) < LINEAR_TOL and
                 np.linalg.norm(raw._data.qvel[raw._block_qvel[n]+3:raw._block_qvel[n]+6]) < ANGULAR_TOL
                 for n in raw._block_names)
    hands_clear = not bool(raw.hand_contacts())
    r = rest(sim)
    return {"layers": count, "static": bool(static), "hands_clear": hands_clear,
            "rest": bool(r["ok"] and static and hands_clear), "rest_reason": r["reason"]}
