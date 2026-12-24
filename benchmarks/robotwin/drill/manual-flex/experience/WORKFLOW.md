# Session-local experience

At session start, run `python <skill>/tools/experience.py init`. This copies the installed seed into
`memory/experience/USE_DEMOS.md` and `memory/experience/LEARN_FROM_FAILURE.md`; rerunning init preserves local updates.
Read the demo document when extracting demonstrations and the failure document when diagnosing a failure.

After a diagnostic test establishes or contradicts a useful lesson, update the relevant document before the next
design decision, without asking the operator. Write one JSON entry under `memory/`, then run
`python <skill>/tools/experience.py update --entry memory/lesson.json`. Example schema (replace every example field):

```json
{
  "id": "stable-lesson-id",
  "topic": "failure",
  "status": "tentative",
  "lesson": "The method or locally learned hardware/task fact",
  "scope_kind": "hardware",
  "scope": "Conditions under which the observation applies",
  "context": "Robot/gripper, sensors, calibration/setup, task and demo set identifiers",
  "observation": "What was actually measured",
  "hypothesis": "The explanation tested and an alternative",
  "test": "What distinguished those explanations",
  "outcome": "The result, including failures",
  "counterexamples": "Known exceptions, or explicitly none tested",
  "evidence": ["output/development_trial.json"]
}
```

Topics: `demo`, `failure`. Scope: `general`, `hardware`, `task`. Status: `tentative`, `supported` (only within tested
scope), `retracted`. Hardware-specific knowledge is learned here, not copied from the Piper: keep the measured
signal, units/frame, setup and counterexamples. Check inherited entries against the current context before using
them; changing hardware does not make an old lesson general. Revise a lesson
by reusing its id; history is retained in `memory/experience/state.json`. The tool hashes evidence files under this
workspace's memory/output/code directories, saves their cited bytes under `memory/experience/evidence/<sha256>`,
records revisions and renders the two documents. Later edits to a source file do not overwrite a saved citation.
The original workspace path remains recorded; `snapshot_path` identifies the saved bytes relative to the experience
directory. It validates structure
and provenance, not the truth of a claim. The agent supplies the interpretation; there is no extra model invocation.
Do not cite or use held-out evaluation data even if somebody copied it to an allowed folder.

Export with `python <skill>/tools/experience.py snapshot --out output/experience-v1`. A snapshot contains the two
documents, history, hashes and the saved evidence for new citations. Old snapshots without saved evidence remain
readable; their missing original bytes cannot be reconstructed by this feature. The host may explicitly select that directory as
`NEWSTRUCT_EXPERIENCE=<snapshot directory>` in a future build. No session writes to a shared knowledge base or imports
another active session's lessons. All arms of a comparison should start from the same chosen snapshot; changes to
that policy need to be part of the design before launching.
Saved evidence can include binary development artifacts. Keep full exported snapshots outside Git;
version compact provenance/manifests and analysis separately, and never commit session artifacts or videos.

## Applying inherited experience

An inherited `supported` status describes its original tested context; it is not a new
validation on this controller or setup. Before a relevant change, name the lesson id and
revision, the predicted effect, a competing explanation and the result that would reject
it. After the test, record outcome and regressions with the same id; a different failure
must not silently become evidence for the old explanation. Distinguish a tool executing,
a local check passing, and an independently labelled whole-task success.

Record a specific application with `python <skill>/tools/experience.py application
--entry memory/application.json`. This is separate from revising the lesson:

```json
{
  "lesson_id": "stable-lesson-id",
  "lesson_revision": 1,
  "trial_id": "development-09",
  "code_sha256": "<64 lowercase hex characters identifying the tested code>",
  "mechanism": "receiver approach offset",
  "context": "Current robot/setup/controller and same-arm route",
  "prediction": "The new offset avoids contact with the donor before closure",
  "observation": "This episode succeeded through the same-arm route; handover was skipped",
  "exposure": "not_exercised",
  "local_outcome": "not_exercised",
  "whole_outcome": "success",
  "evidence": ["output/development_trial.json"]
}
```

Use `exposure: executed` only when the named mechanism physically ran; merely reaching
a containing phase is insufficient. Its local outcome is `success`, `failure`, or
`unknown`, judged against the stated prediction. An unexecuted mechanism requires
`not_exercised` for both exposure and local outcome; uncertain exposure requires
`unknown` for both. Whole outcome is independently `success`, `failure`, or `unknown`.
A grasp recovery may succeed locally while the task later fails at handover. A whole
success through a different route provides no test of the skipped handover mechanism.
Include logs and code evidence; the tool verifies hashes/structure, not execution or
truth. It never promotes a lesson automatically. Current context stays separate from
inherited lesson context. The last five reports appear under the lesson in Markdown;
the full application history and referenced revisions remain in the snapshot. Duplicate
identical records are idempotent; a correction needs a new explicit trial id referencing
the original in its observation, rather than silently replacing the original record.

Before parameter search, confirm a development rollout actually executes the target
phase. Count target execution and local prediction outcomes alongside generated
candidates. Trials stopped at an earlier prerequisite do not test downstream parameters.
Repair the prerequisite or use a valid available segment start before spending more
search budget on that target. Never invent a held-object restoration that the environment
does not support.

Evidence paths in a snapshot refer to the original workspace. A seed may provide an
`experience_evidence_index.json` mapping original hashes to supplied development files.
Use exact mapped evidence where available; missing originals are not current evidence,
and a prose summary is not a replacement for them. Keep such inherited lessons as
historical guidance and revalidate before relying on their numerical/action advice.
Do not search outside the allowed workspace to recover missing files. For cross-session
packaging, the operator can use `evidence_index.py` on an explicit allowlisted seed; the
index reports missing evidence without changing the historical lesson or its provenance.
