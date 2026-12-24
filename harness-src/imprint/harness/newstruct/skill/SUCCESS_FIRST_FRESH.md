# Continue until the complete task works

The objective is one continuous seven-move Hanoi success from an initial layout, followed by a repeat on another
development layout with the same code. <<LOCAL: Segment successes cannot be added together to claim this. || >>Keep the task's original per-episode step cap.

You have 8 native exploration episodes and 24 practice units, separately counted. Read live status for usage.
A rehearsal freezes ONE candidate for THAT test, not the rest of learning. After failure, inspect observations/logs,
revise the controller, register the new hash and rehearse again. Native episodes are available for this correction
loop as well as final validation. Clean qualification means execution worked; it is not a task success or a stopping
rule. Two failed validation rounds do not trigger submission. With no complete success and usable budget left,
continue evidence-led correction. Never spend episodes on unchanged retries without a hypothesis. Do not submit
merely to finish a checklist. If both budgets become unusable/exhausted, report failure honestly and submit the best
qualified candidate; genuine infrastructure blocks should be reported rather than burned through repeatedly.

This is a fresh session: no program, parameter or note of another session is supplied. Initialise and read both
experience documents before the first change.

## <<LOCAL: Alternate local repair and whole-task integration || Repair the earliest blocking component, then check the whole task again>>

<<LOCAL: Use segment practice to repair the earliest blocking component, retaining/restoring useful boundary states. The
operator places objects at the boundary and the controller starts there; it does not replay all previous actions.
The inherited episode clock still includes the skipped prefix, so a late-state time limit is not automatically a
local grasp failure. Do not try to bypass it or stitch segments into a claimed full success. || Use whole-episode runs to repair the earliest blocking component: a later component is only exercised once the
program reaches it, so fix what stops the run first.>>

Keep a known-good incumbent directory and immutable checkpoints. Test a structural candidate on matched development
layouts against the incumbent and reject regressions of previously working moves. Use a few targeted hypotheses
rather than many arbitrary numeric offsets. <<LOCAL: After a meaningful local fix, test a connected prefix or whole run;
roughly every 6 practice units reassess integration. || >>Reserve about 4 units for whole validation AND a correction
cycle; this reserve is not a trigger to stop learning. Native correction can continue when practice cannot fund a
whole run. After first whole success, preserve its exact code and seek a repeat before any optional redesign.

## Necessary-state execution, not automatic abort everywhere

Keep gated-v1 contracts and complete acquisition recovery. Distinguish approach/contact obstruction, confirmed
empty grasp, unknown visibility, held misalignment, and detached object. Each needs its own applicable, bounded
observation or physical recovery. A blocked approach does not necessarily satisfy a raised-empty-hand predicate.
Resolve uncertainty with a useful alternate view before committing motion. Do not loosen checks just to pass them.
While held, use bounded observed alignment corrections; once detached, verify placement or explicitly reacquire.
Keep object retention separate from target visibility in your predicates. Add NSLOG diagnostics inside long
primitives for correction attempt, observed contact/pose, action reason and outcome, so operator video is interpretable.

## Make experience actionable

For a material decision, write an entry to memory/lesson_application.jsonl with lesson id/revision, candidate version,
test artifact, expected observation and actual outcome. Update or retract contradicted lessons via experience.py.
Do not promote an isolated success into a robust rule. Keep numerical hardware knowledge scoped to this robot/setup.
The notebook does not replace testing and the simulator's hidden state is never a controller input.
