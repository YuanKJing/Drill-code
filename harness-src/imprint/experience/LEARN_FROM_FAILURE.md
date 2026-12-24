# How to learn from failure

This document is a session-local notebook of tested diagnostic methods.
There are no inherited hardware-specific lessons in this initial version.

For a failure, record what executed, what was observed, what the program's check said, and any independent
development feedback. Separate the observation from your explanation. State an alternative explanation and a
test that distinguishes them, then record the result. A local retry is not evidence of clean whole-task success.
Use the workflow's application record to separate mechanism execution, local prediction outcome and whole-task
outcome. A skipped phase provides no test of its lesson, even when the episode succeeds. Before searching a phase's
parameters, verify that trials actually reach and execute that phase; failures in its prerequisites cannot validate
or reject those parameters.

Audit adjacent phase contracts: a local phase pass may still leave the next phase's prerequisite false. Record both
predicates at the same observed state. Either make the preceding action establish the next required state, or
provide a bounded repair transition with enough remaining budget. Keep necessary-state gates; loosening a gate to
permit progress does not establish the physical condition it was meant to verify. Reaching an iteration cap is not
proof of completion, even if a weaker local check passes.

Audit failure-path reachability as well: distinguish a failed prerequisite from a failed postcondition after an
action executed. Trace what the runner actually does next; a repair in a later phase cannot help if the current
failure terminates execution or blocks that phase's prerequisite. A declared failure transition may itself be
unreachable because an earlier runtime branch exits first. For a retained object, place bounded correction where
the verified failure can reach it, with fresh retention/observation checks and budget for the remaining task.
Check which recovery modes the runner supports; do not assume an acquisition-only retry interface also handles
alignment. Never bypass the release gate or retry a held-object placement after release. Record whether recovery
was reached, physically executed, locally effective, and followed by whole-task success as separate outcomes.

Similarly, finishing a release command establishes that the hand opened, not that the object reached its destination.
Keep pre-release alignment and observed post-release placement as separate evidence; inspect the final object state
before attributing a whole-task failure only to later cleanup or timing.

When a check changes abruptly, retain the observation step, estimator/source, coordinate frame, age and uncertainty
on both sides of the change. A switch from tracked to visible geometry can change the estimated state without
establishing physical motion. Missing uncertainty is unknown, not zero. Distinguish sensor evidence, an estimated
state and a commanded state; use observation replay or an informative view to test the explanation before changing
control gains or thresholds. An observation recovery must accept the missing inputs it is intended to recover:
requiring a visible object before performing its visibility recovery can make that recovery unreachable.

When an object is visible in an image but its estimate is rejected, replay the original public sensor packet and
inspect candidate selection separately from geometric fitting. Color can propose a region while also discarding
surface points needed to fit it. A prospective repair may use additional current depth support inside that region,
but must preserve spatial, surface-quality and robot-exclusion checks and test alternative objects and views.
Record rejected frames and material pose changes as well as recovered fits. Agreement between two views is useful
evidence, not a true-pose label; an offline recovered estimate does not establish successful physical execution.

Replay successful observation sequences as well as isolated rejected frames before broadening an estimator.
Additional support can move an already accepted pose and change the model used by later tracking. When the
verified problem is a missing initial fit, test a fallback restricted to that failure state before replacing all
accepted fits. Check the fallback's trigger, recovery and downstream estimates separately. Preserve any baseline
replay discrepancies; fixed recorded images cannot show how changed commands would alter future observations.

For a motion failure, distinguish a rejected plan with no execution, executed commands that have not converged,
and an incorrect target. Compare target, commanded and measured motion over time. A fixed iteration limit reached
while error is shrinking is not proof of an unreachable target or failed grasp. If the object is still retained,
test a bounded continuation with progress and whole-route budget checks; holding the last joint target is different
from asking the Cartesian controller for further corrections. A rejected path requires a newly accepted plan,
not blind execution of its endpoint. Preserve the original physical checks and record the repair's actual outcome.

At an intermediate waypoint, check motion arrival separately from object retention. A held object may coexist with
a large commanded-versus-measured wrist error. Before chaining the next movement, inspect whether interpolation
starts from the previous command or the current measured pose; a continuous command sequence can still be far
from the actual robot. Diagnose a large lag before extending the path. If testing a measured-start replan, preserve
the holding hand's target and the other arm's command; never replace a loaded hand command with its measured joint
angles without considering grip loss. Choose arrival and reserve checks from development evidence, including
successful counterexamples, rather than requiring an arbitrarily tiny endpoint error everywhere.

For repeated feedback corrections, track object-relative error as well as wrist tracking error. A wrist close to
its commanded pose does not establish that the held object is becoming better aligned. Detect sustained worsening
before exhausting the loop: keep a short history of comparable observations, including their source and uncertainty,
and distinguish initial improvement from later regression. If correction stops helping, use the remaining budget
to test a fresh observation or a different feasible motion with retention checks, rather than repeating the same
correction merely because iterations remain. Do not infer slip, contact or a gain-sign error from the trend alone;
compare the observed in-hand relation and target geometry. Treat a proposed early-stop or repair rule as tentative
until tested on both successful and failing development cases; an earlier exit alone is not improved task success.

After a diagnostic test changes your explanation or establishes a useful method, use `experience.py update` before
the next relevant decision. Keep the scope, evidence and counterexamples with the lesson. Mark a single observation
tentative; a repeated result is supported only in the tested scope. Retract contradicted lessons rather than deleting
the history. Record locally learned hardware-specific recoveries and failure signals as `scope_kind: hardware`,
with the robot, gripper, sensors and setup named in `context`; task-dependent lessons use `task`. Preserve useful
measured numbers with units/frame and evidence, not as unqualified rules for other robots. Revalidate after changes
to the setup. Do not change a check merely to report success or learn from held-out evaluation outcomes.

The initial snapshot is fixed for a comparison; updates stay within this session. Cross-session inheritance requires
explicitly selecting an exported snapshot for a new session. These notes do not change the robot's enforced limits.
