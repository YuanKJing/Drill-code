"""Operator-only stage judgement of bimanual_microwave_serve; never copied into learner bundles.

Copied by retarget_newstruct.py into the private practice-harness copy as ``newstruct/serve_judge.py``, where it has
the place ``stack_judge.py`` has for the stacking task: ``judge.truth`` returns this for the task, ``judge.progress``
reads ``stages``. The count is the environment's own latched stage record (0..8, in order, never decreasing within an
episode); nothing here latches or changes anything.
"""


def truth(sim, rest):
    from services.dexjoco.microwave_serve_config import ANGULAR_TOL
    raw = sim.raw
    _, m = raw._compute_success_metrics()
    door_speed = abs(float(raw._data.qvel[raw._micro_dof_id]))
    static = bool(m["food_still"] and door_speed < ANGULAR_TOL)
    hands_clear = not m["hand_contacts"]
    r = rest(sim)
    return {"stages": int(m["progress"]), "cooked": bool(m["cooked"]), "static": static, "hands_clear": hands_clear,
            "rest": bool(r["ok"] and static and hands_clear), "rest_reason": r["reason"]}
