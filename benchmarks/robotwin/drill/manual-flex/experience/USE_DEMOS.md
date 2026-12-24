# How to use demonstrations

This document is a session-local notebook of tested methods, not a source of task answers.
There are no inherited hardware-specific lessons in this initial version.

Before the first program, record which supplied demonstration supports each selected subgoal, initial parameter
and check. Include units, coordinate frame, uncertainty and the assumptions needed to transfer it to this scene.
Distinguish observed values from inferred ones. Test the transfer assumptions using development observations.
Record which proposed demo-derived action actually executed and whether its local prediction held. A successful
episode that skipped that action does not validate the transfer assumption; use the workflow's application record
to retain both the local test and independent whole-task outcome.

For a contact transition, inspect observations before, during and after the demonstrated action. A final hand
posture alone does not identify when release occurred, whether the object had already separated, or which earlier
motion made the transition possible. Keep the demonstrated posture as a scoped prior until its transfer is tested.
Compare the commanded posture with observed joint motion and object response; more opening, longer holding or
deeper motion is a hypothesis to test, not a guaranteed improvement. Record the event-relative timing and local
geometry needed to reuse the example, rather than treating the last frame as the whole procedure.

After evidence changes how a demonstration should be used, update one lesson with `experience.py update`:
observation, hypothesis, test, outcome, applicable scope, counterexamples and evidence files. A single observation
remains tentative. Retain contradicted lessons as retracted entries. Read the current document before the next
relevant design decision. Record locally learned hardware-specific lessons too: label `scope_kind` as `hardware`
and name the robot, gripper, sensors, calibration/setup and demonstration set in `context`. A numerical calibration
can be part of the evidence-linked lesson (with units/frame), while executable values live in program parameters.
Label task-specific lessons `task`. Do not apply inherited hardware lessons to a different setup without validation.

Do not use held-out evaluation results. The initial snapshot is fixed for a comparison; updates stay within this
session. Cross-session inheritance requires explicitly selecting an exported snapshot for a new session.
