"""Operator-only stage judgement of bimanual_cook_pack; never copied into learner bundles.

Copied by retarget_newstruct.py into the private practice-harness copy as ``newstruct/pack_judge.py`` (the place
``stack_judge.py`` has for the stacking task): ``judge.truth`` returns this for the task, ``judge.progress`` reads
``stages``. The count is the environment's own latched stage record (0..6, in order, never decreasing within an
episode); nothing here latches or changes anything.

``rest`` (what a stored practice state and an ok judgement need): the harness's rest test (hot dog, boxed food,
basket not touched and not moving; door and START not touched; door not turning), the basket handle not turning and
no hand on the handle. At stage 6 the task is complete with the basket hanging from the hand: the episode has ended,
nothing is stored after it, and ``rest`` is reported true there (``static`` and ``hands_clear`` stay what they are).
"""


def truth(sim, rest):
    from services.dexjoco.cook_pack_config import ANGULAR_TOL, N_STAGES
    raw = sim.raw
    _, m = raw._compute_success_metrics()
    d = raw._data
    door_speed = abs(float(d.qvel[raw._micro_dof_id]))
    handle_speed = abs(float(d.joint("bucket_joint_0").qvel[0]))
    r = rest(sim)
    hands_clear = not m["hand_contacts"]
    moving = [w for w in (r["reason"] or "").split("; ") if "moving" in w or "turning" in w]
    static = bool(not moving and door_speed < ANGULAR_TOL and handle_speed < ANGULAR_TOL)
    done = int(m["progress"]) >= N_STAGES
    reason = r["reason"] if not r["ok"] else None if hands_clear and static else \
        "basket handle is turning" if handle_speed >= ANGULAR_TOL else "a hand touches the basket handle"
    return {"stages": int(m["progress"]), "static": static, "hands_clear": hands_clear,
            "rest": bool(done or (r["ok"] and static and hands_clear)), "rest_reason": None if done else reason,
            "basket_lift": float(m["basket_lift"]), "box_in_basket": bool(m["box_in_basket"])}
