# Necessary-state gates and efficient learning

This session uses `"execution_contract": "gated-v1"` in spec.json. Give every phase a `role`:
`observe`, `acquire`, `transport`, `place`, `release`, or `other`. These are semantic contracts,
not task-specific geometry or simulator truth. Keep normal diagnostic checks advisory; make only
necessary physical conditions gates. The runtime validates contracts before any motion.

An `acquire` phase combines approach, close and lift/verify, and MUST declare `"gate": true`, a
named `check`, and a complete `retry_policy` (RETRY.md). A failed outcome runs bounded physical
recovery in the same scene; exhaustion stops. Do not split acquisition into an unprotected failed
grasp followed by transport. Re-localize current object pose and yaw after contact/recovery.

Every `transport`, `place` (while held), and `release` phase MUST declare `"requires": "held_check"`
using YOUR named verification function. The runtime refreshes the world and checks this immediately
before dispatch, including in restored-state trials. Prerequisites return `(True|False|None, evidence)`:
None means unknown. False/unknown blocks that action, logs gate_check/gate_blocked and ends the run
without an end hold. No physical retry is dispatched on an unknown prerequisite. The held check must
use observable evidence of retention, not hand height alone or merely the absence of a visible object.

If occlusion is expected, put a bounded `observe` phase BEFORE the dependent action, using a different
viewpoint when the first one is uninformative. Resolve unknown with sensing, not a claim of success.
Avoid retrying the same uninformative camera pose. Stable board/peg anchors may be cached with a
scope and consistency check; invalidate movable-object poses after contact. Do not combine stale
object measurements from incompatible times. Never make all observation failures hard stops when
another informative, safe view is available.

`"gate": true` makes any phase's named outcome check necessary: after its declared attempts fail,
stop even in d3 advisory practice. A gate check also returns True/False/None; unknown is not success.
`release` cannot declare retry_policy or legacy retries. Once detached, moving the hand cannot redo
placement. Verify placement, or stop; reacquisition requires its own observed, applicable skill.
Use gate=true on release verification when later moves require verified placement.

## Spend the budget on transfer, not isolated patches

Keep the same 8 native exploration episodes + 24 practice units. Obtain a short connected sequence
early; use fresh full-prefix/whole runs by about 6 units, then after material strategy changes. Saved
states are useful diagnostics, not proof that previous phases will produce those states. Do not chase
one isolated success on every segment before checking transfer. Use small evidence-led parameter
batches, one causal hypothesis at a time, and record which change corrected which observed failure.

Reserve at least 4 practice units for unchanged fresh-layout whole-program checks and one correction
cycle. This is within the 24-unit budget. Validate a small exported controller in a native rehearsal
early, before spending most practice budget; repeated identical startup failures are infrastructure
incidents, not useful physical experiments. Report the blocker once with stderr. Do not keep consuming
rehearsals for an unchanged startup error unless the operator confirms a repair.

Maintain both experience documents through the provided helper. For each useful lesson record evidence,
its task/hardware scope, counterexamples and validation status. Separate general recovery principles from
hardware-specific contact geometry learned HERE. Speculative changes stay provisional. Do not silently
promote one restored-state success into a general rule. No other session's solution or numeric parameters
are supplied; cross-session reuse remains an explicit versioned snapshot choice.
