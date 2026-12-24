<<BEGIN SERVICE_W0>>
It runs your program on layouts of the task's training range and answers in JSON. The budget counts **whole-episode
rollout units**, not control steps; the robot's time is recorded as well, in control steps, as a second measure:

| what | counts against the budget | recorded (control steps) |
|---|---|---|
| a whole run: `run`, each episode of a `batch` or `deploy`, a run you ask a label for | 1 unit | 1 per control step your program ran |
| scene reset by the operator | 0 | 500 + 300 per object moved (a new layout moves every object) |
| `robot.observe()` (each call of your program; `ground.locate` usually makes one) | 0 | 15, at most 40 calls per episode |
| operator label of a whole run (`--label`) | 0 | 150 |

**Budget: at most <<BUDGET>> whole-episode rollout units for the whole session.** A whole run counts 1 unit; resets and
operator time are not charged to the budget but are recorded. Every reply carries `units` (what the request counted),
`units_used`, `units_left` and `budget` (`total_units`, `used_units`, `remaining_units`), and the secondary records:
`charge` (`motion`, `operator`, `observe`, `label`) and `charged_steps`. `rm.py ping` shows what is left without
spending anything. A request is admitted only when its upper bound in units fits in what is left; a refused request
costs nothing. Plan the budget: the whole runs of the last workflow steps must still fit.
<<END>>
<<BEGIN SERVICE_D0R>>
It runs your program on layouts of the task's training range and answers in JSON. The budget counts **whole-episode
rollout units**, not control steps; the robot's time is recorded as well, in control steps, as a second measure:

| what | counts against the budget | recorded (control steps) |
|---|---|---|
| a whole run: `run`, each episode of a `batch` or `deploy`, a run you ask a label for | 1 unit | 1 per control step your program ran |
| a rollout of one segment: `stage`, `trial` | its share of the phases: (stop - start) / N units, where start and stop are the numbers of the first phase it runs and of the phase it stops before, and N is the number of phases in your `spec.json` | the same |
| scene reset or restore by the operator | 0 | 500 + 300 per object moved (a new layout moves every object) |
| `robot.observe()` (each call of your program; `ground.locate` usually makes one) | 0 | 15, at most 40 calls per episode |
| operator label of a whole run (`--label`) | 0 | 150 |

**Budget: at most <<BUDGET>> whole-episode rollout units for the whole session.** A whole run counts 1 unit; a rollout of
one segment counts its share of the phases; resets and operator time are not charged to the budget but are recorded. A
trial that stops early at a failed check still counts its whole range of phases. Every reply carries `units` (what the
request counted), `units_used`, `units_left` and `budget` (`total_units`, `used_units`, `remaining_units`), and the
secondary records: `charge` (`motion`, `operator`, `observe`, `label`) and `charged_steps`. `rm.py ping` shows what is
left without spending anything. A request is admitted only when its upper bound in units fits in what is left; a
refused request costs nothing. Plan the budget: the whole runs of the last workflow steps must still fit.
<<END>>
<<BEGIN SERVICE_D1R>>
It runs your program on layouts of the task's training range and answers in JSON. The budget counts **whole-episode
rollout units**, not control steps; the robot's time is recorded as well, in control steps, as a second measure:

| what | counts against the budget | recorded (control steps) |
|---|---|---|
| a whole run: `run`, each episode of a `batch` or `deploy`, a run you ask a label for | 1 unit | 1 per control step your program ran |
| a rollout of one segment: `stage`, `trial`, a sample of `tune` | its share of the phases: (stop - start) / N units, where start and stop are the numbers of the first phase it runs and of the phase it stops before, and N is the number of phases in your `spec.json` | the same |
| scene reset or restore by the operator | 0 | 500 + 300 per object moved (a new layout moves every object) |
| `robot.observe()` (each call of your program; `ground.locate` usually makes one) | 0 | 15, at most 40 calls per episode |
| operator label of a whole run (`--label`) | 0 | 150 |

**Budget: at most <<BUDGET>> whole-episode rollout units for the whole session.** A whole run counts 1 unit; a rollout of
one segment counts its share of the phases; resets and operator time are not charged to the budget but are recorded. A
trial that stops early at a failed check still counts its whole range of phases. Every reply carries `units` (what the
request counted), `units_used`, `units_left` and `budget` (`total_units`, `used_units`, `remaining_units`), and the
secondary records: `charge` (`motion`, `operator`, `observe`, `label`) and `charged_steps`. `rm.py ping` shows what is
left without spending anything. A request is admitted only when its upper bound in units fits in what is left; a
refused request costs nothing. Plan the budget: the whole runs of the last workflow steps must still fit.
<<END>>
<<BEGIN RESTORE_D0R>>
- A restore costs the operator's time of a reset (500 + 300 steps per object moved: recorded, not charged to the
  budget). A segment trial saves the phases before it: it counts only its own share of the phases.
<<END>>
<<BEGIN TUNE_HEAD_D1R>>
`rm.py tune --program code/ns --allowance-units U` spends at most U rollout units (a segment trial counts its share of
the phases, a labelled whole run-through 1; operator, observation and label charges are recorded, not budgeted; and
never more than is left of the budget) on trials that it chooses itself:
<<END>>
<<BEGIN TUNE_LABELS_D1R>>
- **Labels and the `checks` table.** `tune` asks the operator for labels by itself (each is a whole run-through: 1 unit):
<<END>>
<<BEGIN TUNE_REPLY_D1R>>
  `labels`, `checks`, `advisory`, `spent_units` (of `allowance_units`), `stopped` (`allowance`, `threshold`, `nothing left to try`).
<<END>>
