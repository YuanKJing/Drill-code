# Physical retries within a rollout

This runtime offers a bounded retry of a failed phase without restarting earlier phases. It does not offer an
interactive `retry` command: once a tool call ends, continuing a live in-hand state is unavailable.
Use existing stage/trial commands and a valid stored rest state for a later tool call.

On a phase (a step of `strategy.json`), optionally declare:

```json
"search": ["P.grasp_height"],
"recover": "return_to_attempt_start",
"recover_args": {"arm": "right"},
"gate": "attempt_start_is_ready"
```

with, in `params.json`, `"P.grasp_height": {"value": 0.01, "std": 0.005, "range": [0.0, 0.03]}` (optionally
`"prefer": "lower"`). The numbers above are format examples, not task priors. Supply values appropriate to the
scene, within the existing parameter ranges. The outcome check (the phase's `subgoal`) is required. Do not also
set legacy `retries`. The first attempt uses the current parameters; each later candidate moves one `search`
parameter of those original values (not of the previous failed candidate) by +-0.5, 1, 1.5 `std` inside its
`range`, the `prefer` side first, one parameter after another: at most six candidates per phase, each phase once
per rollout, at most twelve candidates per rollout.

Write the recovery primitive and the checks for this program and robot. On failure the runtime:

1. Runs `recover` physically on the same robot (with `recover_args`, else the phase's args), then refreshes
   perception.
2. If the phase declares a `gate` (a check that must hold before its motion), evaluates it on the refreshed
   observation; only when it holds, reruns the failed primitive with the next candidate; earlier phases do not run
   again. A candidate that undoes a part of the outcome check that held before it stops the retries.
3. On success, carries that candidate into later phases of this rollout (including placement).
4. On exhaustion or refused recovery, continues to the next phase under advisory-v2, unless that phase explicitly
   requests on_fail:abort or hard:true. The episode step limit still ends execution.

`recover` receives the phase's args (or `recover_args`) and the ordinary `theta` with the current values; it is
not told which candidate comes next. Do not blindly reverse motions or assume an empty hand; the gate must
discriminate the state in which your recovery is valid. Do not use simulator snapshots, true object poses, or
operator resets to implement this contract.

Every recovery action, observation and attempt uses the same episode's remaining step/observation limits.
The existing unit accounting remains by the requested phase span; retry time increases actual robot steps, which
must also be reported in comparisons. Exceptions that end the episode propagate; they are not retryable misses
(an error raised inside a primitive counts as a failed check).

Look at the `S1LOG` ladder / ladder_stop / advisory_check events (`--log` on service calls). A retry is local
evidence, not an independent whole-task success. The runtime never writes `params.json`: after reviewing evidence,
the agent may save a candidate and confirm it from clean starts and other layouts. If retained in the frozen
program, the finite recovery policy also executes at deployment; it is part of the controller, not hidden
training-only optimisation.
