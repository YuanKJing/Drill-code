# Fresh learning: connected task success

Start from the supplied task, three demonstrations and generic program template.
No previous controller, task-specific numerical parameters or learned notebook
snapshot is supplied. Build and test your own controller in this session.

The budget is 8 native exploration episodes plus 24 practice rollout units.
Native rehearsals may diagnose failures and motivate corrections to the next
registered candidate; a failure does not require ending development. Preserve
the best evidence-backed candidate separately when trying a different strategy.

Obtain a connected whole-task attempt early. Use short practice to investigate
an observed failure, then test whether the repair transfers to a connected
prefix or whole task on another development layout. A successful local check
does not establish whole-task success. Record actual rollout time and steps,
not only fractional units. Do not repeat an identical failed test without a
new hypothesis or informative observation.

Keep about 4 practice units for unchanged whole-program validation on fresh
development layouts and a correction cycle. Fit all observation, acquisition,
alignment, insertion, release and verification into the native 1500-step cap.
Use measured physical prerequisites and the recovery rules in RETRY.md and
GATED_EXECUTION.md. Distinguish unknown observations from confirmed failures.

Update the two experience notebooks with evidence, scope and counterexamples.
Keep untested lessons tentative. At budget exhaustion submit the best available
qualified unchanged bundle, even if development success is imperfect; report
its limitations. Do not invent a success threshold or withhold submission solely
because an arbitrary number of successful rehearsals was not reached. Formal
evaluation is separate and cannot guide further changes in this session.
