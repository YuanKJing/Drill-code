# Physical retries within a rollout

This runtime offers a bounded retry of a failed phase without restarting earlier phases. It does not offer the
Piper service's interactive `retry` command: once a tool call ends, continuing a live in-hand state is unavailable.
Use existing stage/trial commands and a valid stored rest state for a later tool call.

On a phase in `spec.json`, optionally declare:

```json
"retry_policy": {
  "recover": "return_to_attempt_start",
  "can_recover": "recovery_is_applicable",
  "ready": "attempt_start_is_ready",
  "variants": [{"grasp_height": 0.01}, {"grasp_height": 0.015}],
  "min_remaining": 100
}
```

The numbers above are format examples, not task priors. Supply values appropriate to the scene, within the existing
parameter ranges. The outcome `check` is required. Do not also set legacy `retries`. At most eight retry variants
are allowed. The first attempt uses the current parameters; later variants each overlay those original parameters,
not the previous failed variant. An empty override retries with the original values.

Write the recovery primitive and both checks for this program and hardware. On failure the runtime:

1. Checks the remaining steps and `can_recover` from fresh program perception and proprioception.
2. Runs `recover` physically on the same robot, then refreshes perception and evaluates `ready`.
3. Only when ready, reruns the failed primitive with the next candidate; earlier phases do not run again.
4. On success, carries that candidate's overrides into later phases of this rollout (including placement).
5. On exhaustion, failed recovery, or insufficient steps, stops the rollout. This stops even an advisory d3 segment.

`recover` receives the phase's args plus `args["retry_context"]` containing `previous` and `candidate` parameter
overrides and the attempt number. The previous overrides matter if a grasp offset changed. These are overrides,
not a complete parameter table; the ordinary `P` argument contains the candidate values. Do not blindly reverse
motions or assume an empty hand; the recovery checks must discriminate the state in which your recovery is valid.
Do not use simulator snapshots, true object poses, or operator resets to implement this contract.

`min_remaining` is an admission threshold before recovery and before the next attempt, not a new per-primitive
timeout. Every recovery action, observation and attempt uses the same episode's remaining step/observation limits.
The existing unit accounting remains by the requested phase span; retry time increases actual robot steps, which
must also be reported in comparisons. Exceptions and an ended episode propagate; they are not retryable misses.

Look at `NSLOG` phase/recovery/retry_stop events (`--log` on service calls). A retry is local evidence, not an
independent whole-task success. The runtime never writes `params.json`: after reviewing evidence, the agent may save
a candidate and confirm it from clean starts and other layouts. If retained in the frozen spec, the finite recovery
policy also executes at deployment; it is part of the controller, not hidden training-only optimisation.
