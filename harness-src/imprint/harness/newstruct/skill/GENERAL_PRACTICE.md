# General guidance: simplify, recover, practise, validate

Start with the supplied demos and public observations. No previous program,
grasp parameters, fitted perception, task-specific notebook or outcome from
another learner is provided. Learn those details yourself. These principles
are hypotheses to test, not assertions that a particular strategy succeeds.

## Choose a physically simple plan

Separate the task's required outcome and explicit instructions from incidental
choices made by the demonstrator. Preserve task requirements, but consider
whether stable environmental support can reduce how many objects must be
controlled simultaneously. Do not assume every object must remain held for
every later phase. Evaluate support, release and re-localization using your
own observations; do not assume that a released object stays upright or fixed.
Compare a small number of plausible plans early, then preserve the best
connected candidate while changing only the observed bottleneck.

Treat demo-derived grasps and contact transitions as useful starting points.
Extract your own object-relative geometry, finger configurations and timing.
Keep effective acquisition unchanged while improving downstream behavior;
do not replace a working grasp just to reorganize the program.

## Recover while recovery is physically possible

Grasp failure: re-observe the displaced object, return to a safe approach,
and retry a complete acquisition with a bounded budget. Do not transport an
empty hand. Alignment or insertion stall while the object is retained:
consider a safe backoff, refreshed relative pose and a corrected approach.
Implement this bounded loop inside the appropriate primitive or with the
documented retry policy. Check clearance, retained grasp and remaining time
before recovery. Stop when contact state is unsafe or no feasible attempt
fits; do not repeat an unchanged jam until the episode expires.

An uncertain view needs a different informative view, not a claimed success.
Allocate this sensing inside the phase before its necessary-state gate runs;
a gate stops execution and does not itself design a recovery. Keep diagnostic
checks advisory unless the condition is physically required. After release,
do not retry placement with an empty hand: inspect, and reacquire only if a
separate applicable acquisition is supported by observations.

## Make local practice actually local

The service can restore only supported rest boundaries with stationary
objects and empty, noncontacting hands. A held contact state is not a rest
boundary. When a valid plan naturally permits a stable intermediate state,
declare and test that boundary, then practise the weak suffix from it. Do
not add unnecessary release/regrasp just to obtain a cheaper unit count.
If no such boundary exists, report that limitation and use connected runs.
For each local test record start/stop phase, executed prefix, motion steps,
elapsed time and whether a stored state was really restored. A trial from
phase zero does not demonstrate savings from skipping earlier phases.

Reserve validation budget as SUCCESS_FIRST.md specifies. Validate the chosen
unchanged program on fresh development layouts; submit the best connected
candidate rather than the latest unvalidated edit. Use the documented helper
to update both experience notebooks with evidence, scope, failed hypotheses
and counterexamples. When applying an earlier lesson, record which revision
was used and what the subsequent test showed. Hardware-specific details must
come from this session's observations and demos. Formal outcomes are never
learning inputs.
