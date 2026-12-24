# Grasp-first physical retry: required design priority for this development session

Read RETRY.md before implementing the first manipulation program. Do not treat its retry policy as an optional
feature to add after a long sequence works. Build and validate local grasp recovery early, then reuse it across
moves. This session explicitly prioritizes making manipulation work with bounded, observation-based retries.

## Retry a complete acquisition, not just a lift

Represent approach + close + lift-and-verify as one retryable phase (one primitive may call those subroutines).
Give that phase a real outcome check and a `retry_policy` with your own recovery primitive, applicability check,
readiness check and a short ordered candidate list. Do not substitute legacy `retries`, repeated `trial` calls,
or repeated whole episodes for this physical recovery contract.

If the lift check finds the hand empty and the object still reachable, normally try recovery on the current
scene before requesting a reset. Do not continue empty-handed into carry/lower/release. The local retry phase's
outcome must represent verified acquisition; exhausted retry stops even an otherwise advisory d3 segment.
Design checks to distinguish a true miss from an occluded held object; unknown is not proof of either.

## A failed grasp may move or rotate the object

Do not require the object to remain at its original position or yaw to permit recovery. A small translation or
rotation is an expected recovery case, not automatically a reason to reset. Retract/open in an order appropriate
to the observed contact state, reach a clear observation/approach pose, then estimate the object's CURRENT pose
and supporting surface from cameras. Recompute approach, squeeze orientation and object-relative waypoints.
Do not replay stale world-space coordinates, reuse the pre-failure pose as truth, or hard-code the original yaw.
A changed pose does not guarantee recoverability: detect unreachable/unsupported objects, entanglement, unknown
contact or insufficient remaining budget and stop when the recovery primitive cannot handle the state.

Recovery must physically establish a usable attempt start. Its `ready` check verifies that condition using new
observations, not merely an unconditional True. The next attempt re-localizes and uses fresh geometry. Candidate
parameters should explore a few evidence-supported grasp alternatives within the declared ranges; an empty
override can retest the original strategy from the newly observed pose. Budget the whole recovery and attempt.

## Placement is a different contract

Never attach a blind "retry place" to lower/release. A placement adjustment is allowed only when independent
camera/proprioceptive evidence says the object is STILL held. Once released or slipped out of the hand, replaying
the placement motion cannot move it. If the task is already satisfied, continue after verifying it. Otherwise
reacquiring the released object is a separate, explicitly checked recovery skill (including updated object pose,
support and task state), not a retry of the old release phase. If that skill is unavailable or inapplicable, stop
and report; do not pretend the object is still in hand and do not always reset merely because its pose changed.

## Validate adoption and learn from it

Use early development attempts to inspect `recovery_start`, `recovery`, phase attempts and `retry_stop` events.
When a genuine recoverable grasp miss occurs, examine whether the policy actually retries on the same scene and
whether it prevents downstream empty-hand motion. Do not manufacture unsafe failures or unconditional checks to
produce a retry counter. If no valid miss occurs, report that recovery was not exercised.
After informative tests update the two scoped experience documents with evidence and counterexamples, including
what changed after contact and where recovery is applicable. Before submission audit every acquisition phase:
provide a retry contract or document the observation-based reason it cannot recover. Report placement/released
object handling separately. Physical retry remains bounded at deployment, with no language model in the loop.
