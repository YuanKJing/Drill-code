---
name: manual-flex
description: Manual exploration and optional local practice - one shared budget of 16 episode-equivalent units for native episodes and the practice client, optional program structure (S1 template) whose checks retry then continue, session-local experience notes.
---

# Manual exploration and optional local practice

Read TASK.md and MCP_SESSION.md, call status, and follow the native RAX workflow and its manual-robot-control,
autonomous-control and supplied-demonstration skills. The following changes the available tools and budget;
it supplies no task solution, geometry, parameter values or decomposition.

## Workflow

First learn how to complete the task yourself through the native robot tools. Continue manual exploration until
one complete manual success is confirmed, or record why you cannot obtain one with the remaining budget.
Then reproduce your decisions in an observation-driven autonomous controller. After a failed attempt inspect
images and record a diagnosis before another attempt. Add recovery branches for failures you have observed.
Before submission, measure the controller's whole-episode step count and leave step headroom for recovery.
Pressure-test on fresh layouts, including several consecutive end-to-end rehearsals of the final candidate.
Register, rehearse and submit according to the native RAX qualification contract. An edit requires a new
registration and rehearsal. Submit the best normally qualified bundle even without task success; do not
bypass qualification. Formal outcomes are never learning inputs.

## One shared budget

There are **16 total episode-equivalent units**, shared between native episodes and this practice service.
Every native manual or program/rehearsal episode costs 1. Every practice whole run costs 1; a segment
[start, stop) of an N-phase program costs (stop-start)/N, even if it fails early. Physical retries inside that
rollout consume its remaining robot steps, not another episode unit. Native episodes are capped at 16;
practice may spend only what native episodes and other practice have left. You choose the allocation.
Reserve capacity to qualify and rehearse your final bundle. Consult native status.shared_episode_budget
or the practice service's info: reservations in progress count against availability, and refused calls run
nothing. Operator reset, restore, observation and judgement steps are recorded separately.

## Optional program structure

You may write an ordinary RAX controller and use native episodes throughout. Phases, checks and stored
static states are optional tools, not required motions. No phase has to end with the hands away from an
object. If no useful static boundary exists, use a whole program without interior rest boundaries.

To use the practice service, copy this skill's template/s1 directory to code/s1, and write spec.json (objects,
subgoals with their checks, success), strategy.json (ordered phases: its steps, each with a primitive, args and
a subgoal check), params.json (values and bounded ranges), ground.py (observation-based localization),
primitives.py and verify.py; obs.py decodes observations. The template is an API scaffold, not an executable
solution. Use the service client's --help for supported commands. For deployment code/s1 is itself the
bundle (its controller.py runs runtime.py on the program's files): register/rehearse code/s1.

A phase with "rest_after" declares that the END of the phase (the start of the next) is a real static
boundary: all task objects are stationary and neither hand contacts them. Only declare it when observations
support it. The service checks rest eligibility before storing; no artificial hands-away motion is required
elsewhere. Restored states retain consumed episode steps; restoration does not grant a new full step budget.
Practice uses the layouts of your exploration episodes (each episode's start is kept) without extra placement
noise. Use different layouts to test generalization.

The structured runtime uses execution_contract=advisory-v2 by default in this session. After a false or unknown
phase check, execute its declared bounded retries first, then continue to the next phase. Prerequisite checks
are evidence too. Checks do not provide task truth. A phase may explicitly set on_fail:abort or hard:true to
stop on a failed check; the controller may also stop explicitly. Exceptions and environment limits still end
execution. Recovery applicability/readiness checks still decide whether a physical retry can execute.
Read RETRY.md before using search/recover. Recovery is optional and must use observed state.

## Practice client

The practice service runs inside your current exploration episode (start_episode first; motion from a restored
state runs only under a practice request). Run `python .agents/skills/manual-flex/tools/rm.py info` to see the
budget and available commands. Paths are workspace-relative.
- `run --program code/s1 --state S --params '{...}'`: whole execution from a kept episode start and operator whole-task label.
- `stage --program code/s1 --state S --upto PHASE`: execute the prefix and store the declared rest boundary.
- `trial --program code/s1 --state ID --through segment --params '{...}' --log`: restore a stored state and
  run the next segment; `--through end` executes the suffix. Program checks are evidence, not an operator's
  task success label. Confirm local changes with whole runs on fresh layouts.
- `ledger --program code/s1`: saved boundaries and prior outcomes.
- `tune` is an optional existing tool; inspect --help and request only affordable calls.

Use the native `learn-from-experts` skill for the demonstrations in `runtime/experts/`;
do not seek simulator state or other sessions.

Maintain the two session-local experience documents: read experience/WORKFLOW.md and initialize with
`python .agents/skills/manual-flex/tools/experience.py init`. Record evidence and uncertainty after informative tests.
No other session's notes, programs or parameters are provided.
