<<BEGIN SERVICE_D3>>
It runs your program on layouts of the task's training range and answers in JSON. The budget counts **whole-episode
rollout units**, not control steps; the robot's time is recorded as well, in control steps, as a second measure:

| what | counts against the budget | recorded (control steps) |
|---|---|---|
| a whole run: `run`, each episode of a `batch` or `deploy`, a run you ask a label for | 1 unit | 1 per control step your program ran |
| a rollout of one segment: `stage`, `trial`, each trial `practice` runs | its share of the phases: (stop - start) / N units, where start and stop are the numbers of the first phase it runs and of the phase it stops before, and N is the number of phases in your `spec.json` | the same |
| scene reset or restore by the operator | 0 | 500 + 300 per object moved (a new layout moves every object) |
| `robot.observe()` (each call of your program; `ground.locate` usually makes one) | 0 | 15, at most 40 calls per episode |
| operator label of a whole run (`--label`) | 0 | 150 |
| the operator's judgement of the end of a segment rollout (every `stage`, `trial`, `practice` trial) | 0 | 150 |
| `digest`, `ping`, `info` | 0 | 0 |

**Budget: at most <<BUDGET>> whole-episode rollout units for the whole session.** A whole run counts 1 unit; a rollout of
one segment counts its share of the phases, and it counts all of it: a segment rollout runs to the end of the segment
(see "Segments" above), so a trial of a segment of 6 phases in a program of 18 phases counts 1/3. `practice --units K` spends at most K
units (and never more than is left). Resets, operator time and the operator's judgements are not charged to the budget but
are recorded. Every reply carries `units` (what the request counted), `units_used`, `units_left` and `budget`
(`total_units`, `used_units`, `remaining_units`), and the secondary records: `charge` (`motion`, `operator`, `observe`,
`label`) and `charged_steps`. `rm.py ping` shows what is left without spending anything. A request is admitted only when its upper bound in units fits in what is left; a
refused request costs nothing. Plan the budget: the whole runs of the last workflow steps must still fit.
<<END>>
<<BEGIN DESC_D3>>
, with practice one segment at a time that an operator judges
<<END>>
<<BEGIN INTROEND_D3>>
A task is a chain of layers, and a whole episode reaches a late layer only when every earlier layer worked, so whole
episodes give the late layers the least practice. Here you can also practise one **segment** at a time: the service keeps
the rest states your program reaches, the operator puts the scene back into one, and a trial runs the phases from there
**to the end of the segment**. What a trial says about the segment is the **operator's judgement of the scene it leaves**
(how many of the task's layers are done and whether everything is at rest), not your program's own checks: your checks
come back beside it as evidence, so that you can see which of them were wrong.
<<END>>
<<BEGIN TOOLROW_D3>>
whole episodes (`ping`, `info`, `run`, `batch`, `deploy`), segment practice (`stage`, `trial`) and the service's own practice loop (`practice`, `digest`)
<<END>>
<<BEGIN BRIEFREST_D3>>
, where the task comes to rest (your rest boundaries) and how many of the task's layers are done at each of them
<<END>>
<<BEGIN PROGRAMREST_D3>>
, rest boundaries wherever the task comes to rest, each with its `"after_layers": k` (see "Segments, rest boundaries and what a trial tells you")
<<END>>
<<BEGIN SEGMENTS_D3>>
## Segments, rest boundaries and operator judgement

- Declare a rest boundary with `"rest": true` at the start of a phase. Every object must be static and both hands clear of every object. Phase zero is always a boundary.
- Each later boundary declares `"after_layers": k`: the number of correctly ordered layers already standing in the marked target area there, an integer 0..6 that must not decrease. Phase zero defaults to 0. This declares an outcome, not an action recipe; choose the phases and boundaries yourself.
- A segment runs from one boundary up to the next, or the program's end. Its target is the ending boundary's `after_layers`, or six at the program's end.
- **A segment rollout runs to its end.** Phase checks, prerequisites, `gate`, `hard` and `on_fail` cannot stop a judged segment. Declared bounded retries still run first; recovery applicability/readiness guards still control whether a retry can run. After exhaustion or refusal, continue to the next phase. Exceptions and the environment step limit still stop execution. Whole runs, native rehearsals and formal evaluation retain their normal gated execution contract.
- **`ok` is the operator's judgement of the end state**, not a program check. `progress` counts consecutive correctly ordered layers from the bottom, using the task's target, height, alignment and upright tolerances. It is `ok` when progress is at least the target, all objects are static and both hands are clear. `checks` reports your own checks separately as evidence; `static` and `hands_clear` report the end conditions. No poses are returned.
- Read `digest` to find false alarms (your check failed but the operator judged success) and misses. Diagnose images before changing a parameter or running again. Occlusion can make a correct manipulation look like a failed check.
- Successful segment ends at a rest boundary can be stored. A restore returns objects to their saved poses without extra pose noise, returns arms to their initial pose, preserves consumed episode steps, and starts a fresh program. Python memory does not survive restoration: use current observations and handle missing detections explicitly.
- Whole runs also retain valid declared rest boundaries for later practice. A saved state does not establish that the earlier phases will reliably produce it; verify the full program on fresh layouts.
- Each segment costs its phase fraction of a whole episode. Operator reset/restore and end-state judgement costs are reported separately. Prefix steps skipped by a restore are recorded, not counted as executed motion.
<<END>>
<<BEGIN CMDLINES_D3>>
python3 <<SKILLDIR>>/tools/rm.py stage --program code/ns --upto <phase> [--layout L3-0 | --seed 3]
python3 <<SKILLDIR>>/tools/rm.py trial --program code/ns --state <id> [--through segment|end|<rest boundary>] [--repeat 3]
python3 <<SKILLDIR>>/tools/rm.py trial --program code/ns --state <id> --variants '[{}, {"<param>": 0.3}]'
python3 <<SKILLDIR>>/tools/rm.py practice --program code/ns [--units 3] [--segment auto|<phase>] [--per-state 2] [--seed 0]
python3 <<SKILLDIR>>/tools/rm.py digest --program code/ns
<<END>>
<<BEGIN CMDNOTES_D3>>
- Whole runs (`run`, `batch`, `deploy`) work as before and also report `progress` per episode: the largest number of layers
  the operator found done with the scene at rest at some phase end of the run (`progress_end`: at the end of the run).
  `batch` groups carry the counts per progress. `digest` turns them into the funnel (how often each layer was reached and
  completed). `--label` still asks the operator about the whole task and costs the 150 steps.
- `stage`: one episode from a reset of a layout up to the rest boundary `--upto` (a phase name); it does not stop at a
  failed check. When the operator finds the boundary's `after_layers` layers done and the scene at rest, the state is kept:
  reply `{"ok": true, "state": id, "stored": true}`; otherwise `{"stored": false, "reason"}`. The reply has `progress`,
  `target`, `checks`, `first_failed_check` (the first phase whose check failed). `--upto <first phase>` gives the id of
  the layout's initial state at no cost.
- `trial`: the operator restores a state, then the program runs from its phase to the end of the segment (default), to a
  later rest boundary (`--through <phase>`), or to the end of the program (`--through end`, judged against the last layer).
  Reply per run: `ok`, `progress`, `target`, `rest`, `checks`, `first_failed_check`, `steps`, `charge`, `units`; a run that
  is `ok` and ends at a rest boundary also gives `state`, the id of the next segment's start. `--variants`: one run per
  parameter override. `--repeat n`: n runs; repeat a stored state for execution repeatability, and use different layouts to test generalization.
  `frames`: the camera images of the first failed check of the run are kept under `output/d3/frames/` when that kind of
  case has fewer than two (see `digest`).
- `practice`: the service's own loop, below. `digest`: its report, free.
- A state is `stale` when a phase before its boundary has changed since it was made: stage again before you trust results
  from it.
<<END>>
<<BEGIN TUNE_D3>>
## The practice loop of the service: `practice` and `digest`

`rm.py practice --program code/ns --units K` practises for you, with the operator's judgement as the outcome, and returns a
**digest**. It never changes your program or its parameters; you do that, from what the digest shows.

- **What it does.** It chooses the segment (`--segment auto`, the default: the segment with the lowest judged success so far
  for the current version of your program, a segment with fewer than 3 judged trials first; or name one by its first phase),
  takes a stored state at its start (states are pooled over layouts; whole runs you already made have left some; a missing
  one is made: the first segment from a new layout `L<seed>-<k>` at no cost, a later one by judged trials of the segment before
  it), runs a judged trial to the end of the segment (`--per-state` trials from one state before it takes the next, and no more than twice that from one layout in one call), and repeats.
  It stops when K units are spent, or when every segment has a judged success above 0.9 on at least 5 trials, or when it
  cannot make a state. Every rollout it makes counts its share of the phases against the budget, the ones that make states too.
- **The version.** The service identifies the current version of your program by a hash of its files (`spec.json`, `params.json`,
  every `.py`). Any change starts a new version: the counts of the digest restart, and `versions` lists the earlier ones.
  Stored states stay usable while the phases before their boundary are unchanged.
- **The digest** (`practice` returns it, `digest` gives it for nothing): per segment, for the current version: `judged_trials`,
  `judged_ok`, `rate`, `interval95`; `first_failed_check_of_judged_failures` (the phase whose check failed first on the trials
  that were not `ok`; `no check failed` = every check passed on a trial that was not `ok`); `checks` (per phase: `ran`,
  `failed`, `false_alarms`: failed on a trial that was `ok`, `misses`: passed on a trial that was not `ok`,
  `false_alarm_rate`); `states` (usable stored states with their ids); `funnel_whole_runs` (per layer: runs that reached it,
  runs that completed it); `frames` (per kind of case, at most two trials each: `dir` holds `<camera>_rgb.png`,
  `<camera>_depth_mm.png` and `calibration.json` as the program saw them at its first failed check, or at the end of the
  rollout when no check failed; look at them); `budget` (units used and left) and `time_record_steps` (motion, operator,
  observation, judgements: the robot's time).
- **How long.** Trials run sequentially and wall time depends on executed steps and host load: `--units 3` on a
  program of three equal segments is about nine trials. Call it with a unit count you can wait for, or in the background.
<<END>>
<<BEGIN PRACTICESTEP_D3>>
   Then run three or four whole episodes with `--label` (`rm.py batch --draw 4 --seed <s> --label`) and read `rm.py digest`:
   its `funnel_whole_runs` says how many runs reached and completed each layer, and that tells you which segment to practise
   first. Each rest boundary needs its `after_layers` before `practice`, `stage` and `trial` work.
5. **Practise with `practice`, then read the digest, then change the program.** Call `rm.py practice --program code/ns
   --units 3` (the weakest segment is chosen for you) and read the digest in this order: (i) the checks of the weak segment:
   a check with false alarms is wrong, repair or relax it first (a false alarm hides which trials really failed, and a
   program with a wrong check misleads every later reading); (ii) `first_failed_check_of_judged_failures` and the frames of
   those cases: which phase really fails and what the cameras show; (iii) only then the structure and the parameters
   (`trial --variants` compares values from one stored state). Change one thing, call `practice` again: the digest of the
   new version starts from zero. Use `trial --state <id> --repeat 3` and `stage` by hand to look at one failure closely.
   Regions of layouts where no value works are a structural problem (approach side, symmetry, which hand): change the
   program, not the numbers. Keep about a third of the budget for steps 6 and 7.
<<END>>
