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
A task is a chain of moves, and a whole episode reaches a late move only when every earlier move worked, so whole
episodes give the late moves the least practice. Here you can also practise one **segment** at a time: the service keeps
the rest states your program reaches, the operator puts the scene back into one, and a trial runs the phases from there
**to the end of the segment**. What a trial says about the segment is the **operator's judgement of the scene it leaves**
(how many of the task's moves are done and whether everything is at rest), not your program's own checks: your checks
come back beside it as evidence, so that you can see which of them were wrong.
<<END>>
<<BEGIN TOOLROW_D3>>
whole episodes (`ping`, `info`, `run`, `batch`, `deploy`), segment practice (`stage`, `trial`) and the service's own practice loop (`practice`, `digest`)
<<END>>
<<BEGIN BRIEFREST_D3>>
, where the task comes to rest (your rest boundaries) and how many of the task's moves are done at each of them
<<END>>
<<BEGIN PROGRAMREST_D3>>
, rest boundaries wherever the task comes to rest, each with its `"after_move": k` (see "Segments, rest boundaries and what a trial tells you")
<<END>>
<<BEGIN SEGMENTS_D3>>
## Segments, rest boundaries and what a trial tells you

- A **rest boundary** is the start of a phase at which every task object is static and no hand touches a task object.
  Declare it with `"rest": true` on that phase in `spec.json`. The first phase always is one.
- **Every rest boundary after the first declares `"after_move": k`: how many of the task's moves are done when the scene is
  at that boundary.** Find k in the task text: it describes the task as a sequence of moves (one object taken from one place
  and put in another, with one hand), in order; count them in that order, 1 for the first, 2 for the second, and so on. At
  the start of the program no move is done (the first phase's `after_move` is 0, you may leave it out); between the first
  and the second move k is 1; the end of the program is after the last move of the task text. A boundary sits only where
  the scene is at rest between two moves, so its k is a whole number that you can read off the task text; the phases
  inside a move (reach, grasp, lift, carry, lower, release) are not moves. The service refuses `stage`, `trial` and
  `practice` for a program that has a rest boundary without `after_move`, and says which one.
- A **segment** is the phases from one rest boundary up to the next (the last one: up to the end of the program). A
  program without `rest` keys has one segment, the whole program.
- Only rest boundaries can be returned to: an operator can put a scene back only with the objects at rest and the hands
  empty. A program that holds an object from its first phase to its last has no place to return to; design the program so
  that the task comes to rest in between (put the object down, let go, move the hand clear).
- **A segment rollout runs to the end of the segment. It does not stop at a failed check.** Your phases that have a
  failed check carry on with the next phase, whatever their `on_fail` says (a whole run still follows `on_fail`). A phase
  marked `"hard": true` is the exception: the rollout ends there when its check fails. Mark only a check that you know
  to be right, for example the survey's `seen` check (nothing useful follows a scene you could not see).
- **`ok` is the operator's judgement of the end of the rollout, not your checks.** A rollout of a segment has a `target`: the
  `after_move` of the boundary where the segment ends (the end of the program: the task's last move). It is `ok` when the
  operator finds that at least `target` moves are done and the scene at rest. The reply carries `ok`, `progress` (how many of
  the task's moves are done, `null` when the scene is at none of the task's rest states: for example a disk on the table),
  `target`, `rest`, and `checks`: every phase's check with `passed` and `value` (the evidence your check returned). The
  judgement costs the operator's look (150 steps, recorded, not budgeted); it is never a pose.
- **Use the checks as evidence about the checks.** Over many trials, `digest` counts for each check how often it failed
  on a trial that was `ok` (a false alarm) and how often it passed on a trial that was not `ok` (a miss: for a check early in
  the segment this is expected when a later phase failed; for the check that tests the segment's outcome it is a wrong check).
  Why checks are wrong in perception: a check on a held object is computed from a partly hidden object (the fingers cover
  part of it, and on a measured reference program the perceived centre of a held disk was about 30 mm off, so a 20 mm check
  on it failed on 76 to 88 percent of the runs in which the move succeeded); a tolerance chosen when poses were exact is too
  tight for your own perception; a check that tests a pose you cannot see well tests your perception, not the move.
  **Read, per phase, how often a check failed on trials whose `ok` was true, and repair or relax that check before you change
  parameters.** While an object is in the hand, prefer its pose from proprioception (the flange pose plus the grasp
  offset you commanded) to the camera.
- When a trial or stage that is `ok` ends at a rest boundary with the scene at rest, the service keeps the scene as a
  **state** (an id). A later trial from that state starts with the operator restoring it: the objects go back to where they
  were, with the operator's placement error, and the arms go to their start pose. So a segment must work from the arms'
  start pose, and **a fresh program must not depend on memory that a restore lacks**: nothing your blocks kept in Python
  variables survives into a trial, so a disk that `ground.locate` does not see at the survey must be reported as missing
  (leave it out of `world`, let the survey's `seen` check fail and the phase retry), not filled in from the last world it saw
  and not raised as a `KeyError`.
- Whole runs leave states too: when a whole run passes a rest boundary with at least its `after_move` moves done and
  the scene at rest, that state joins the pool that `practice` draws from.
- A restore costs the operator's time of a reset (500 + 300 steps per object moved: recorded, not charged to the budget). A
  segment trial saves the phases before it: it counts only its own share of the phases.
<<END>>
<<BEGIN CMDLINES_D3>>
python3 <<SKILLDIR>>/tools/rm.py stage --program code/ns --upto <phase> [--layout L3-0 | --seed 3]
python3 <<SKILLDIR>>/tools/rm.py trial --program code/ns --state <id> [--through segment|end|<rest boundary>] [--repeat 3]
python3 <<SKILLDIR>>/tools/rm.py trial --program code/ns --state <id> --variants '[{}, {"<param>": 0.3}]'
python3 <<SKILLDIR>>/tools/rm.py practice --program code/ns [--units 3] [--segment auto|<phase>] [--per-state 2] [--seed 0]
python3 <<SKILLDIR>>/tools/rm.py digest --program code/ns
<<END>>
<<BEGIN CMDNOTES_D3>>
- Whole runs (`run`, `batch`, `deploy`) work as before and also report `progress` per episode: the largest number of moves
  the operator found done with the scene at rest at some phase end of the run (`progress_end`: at the end of the run).
  `batch` groups carry the counts per progress. `digest` turns them into the funnel (how often each move was reached and
  completed). `--label` still asks the operator about the whole task and costs the 150 steps.
- `stage`: one episode from a reset of a layout up to the rest boundary `--upto` (a phase name); it does not stop at a
  failed check. When the operator finds the boundary's `after_move` moves done and the scene at rest, the state is kept:
  reply `{"ok": true, "state": id, "stored": true}`; otherwise `{"stored": false, "reason"}`. The reply has `progress`,
  `target`, `checks`, `first_failed_check` (the first phase whose check failed). `--upto <first phase>` gives the id of
  the layout's initial state at no cost.
- `trial`: the operator restores a state, then the program runs from its phase to the end of the segment (default), to a
  later rest boundary (`--through <phase>`), or to the end of the program (`--through end`, judged against the last move).
  Reply per run: `ok`, `progress`, `target`, `rest`, `checks`, `first_failed_check`, `steps`, `charge`, `units`; a run that
  is `ok` and ends at a rest boundary also gives `state`, the id of the next segment's start. `--variants`: one run per
  parameter override. `--repeat n`: n runs; each restore differs a little, so repeats tell you how reliable the segment is.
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
  `false_alarm_rate`); `states` (usable stored states with their ids); `funnel_whole_runs` (per move: runs that reached it,
  runs that completed it); `frames` (per kind of case, at most two trials each: `dir` holds `<camera>_rgb.png`,
  `<camera>_depth_mm.png` and `calibration.json` as the program saw them at its first failed check, or at the end of the
  rollout when no check failed; look at them); `budget` (units used and left) and `time_record_steps` (motion, operator,
  observation, judgements: the robot's time).
- **How long.** A trial takes about half a minute of waiting, and `practice` runs one after another: `--units 3` on a
  program of three moves is about nine trials. Call it with a unit count you can wait for, or in the background.
<<END>>
<<BEGIN PRACTICESTEP_D3>>
   Then run three or four whole episodes with `--label` (`rm.py batch --draw 4 --seed <s> --label`) and read `rm.py digest`:
   its `funnel_whole_runs` says how many runs reached and completed each move, and that tells you which segment to practise
   first. Each rest boundary needs its `after_move` before `practice`, `stage` and `trial` work.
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
