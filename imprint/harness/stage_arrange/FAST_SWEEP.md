# Finding and fixing the problems of every step at once

A whole run stops at its first failed step. The problems of the later steps stay hidden until every earlier step
works, so they are found one at a time, in task order, and each needs the whole prefix to be replayed. In this
session the operator can also set the scene by hand as it stands after any number of the task's sub-goals, without
the robot. Two commands of the practice service use that (same client, same rules as in SKILL.md):

```
python3 <this-skill>/tools/rm.py sweep --program code/ns [--layout L3-0 | --layouts L3-0 L4-0 | --seed 3 --draw 2] [--variation 0]
python3 <this-skill>/tools/rm.py stage --program code/ns --after <k> [--layout L3-0 | --seed 3] [--variation 0]
```

- **`sweep`** runs every piece of the program once on each layout, each piece from its own start scene: the first
  piece from the layout's reset, the piece that starts at the rest boundary declaring `"after_stages": k` from the
  scene the operator arranges after k sub-goals. A piece runs to the next rest boundary that declares more sub-goals
  (or to the end of the program) and is judged there like a trial. The pieces of one layout together count at most
  1 unit, the same as one whole run, and a failure in one piece does not hide the others. Per piece the reply gives
  `ok`, `progress`, `target`, `steps`, `failed_checks`, `not_at_rest` (what the operator sees moving or touched when
  the scene is not at rest) and `frames`. At most 8 layouts per call. Nothing is stored.
- **`stage --after k`** returns the id of an arranged scene for `trial --state <id>`. It runs nothing and counts no
  unit; each trial from it counts its share of the phases as always. The scene does not depend on your earlier
  phases: it exists before they work, on any layout, in several arrangements of the same layout (`--variation 0, 1,
  2, ...`), and it never goes stale. A trial from it starts at the first rest boundary of the program you name that
  declares k sub-goals done.
- The operator can arrange the scene after 1 to <<TOP>> sub-goals. So give the program a rest boundary after each
  sub-goal where the task permits one (both hands off every object, everything still) and declare its
  `after_stages`. A piece between two boundaries is then a unit of work that can be written, tested and repaired
  without any other piece.
- **An arranged scene is the operator's, not your program's.** Both arms start at their initial pose and the episode
  clock at zero. <<SCENES>> What your own earlier phases leave can differ: the arm posture, the steps already used,
  where an object lies. A piece that passes from arranged scenes is ready for whole runs, it is not proven by them.
  Whole runs on new layouts with `--label` and the native rehearsal remain the evidence for the bundle you submit.
- The trials of `stage --upto`, `trial` and `practice` work as before; `practice` also draws on arranged scenes.

## An order of work that uses it

1. Perception, then a first version of every piece with a rest boundary after each sub-goal. A piece need not work
   before the next is written.
2. `sweep` on two layouts. Read every failed piece, not only the first. The sum of the pieces' `steps` is close to
   the step total of the program (each piece starts with the arms at their initial pose, which a whole run does
   not): compare it with the episode limit now, not after the pieces work.
3. Repair each failed piece from its arranged scene (`stage --after k`, then `trial --state <id>`; other layouts and
   variations for robustness). One trial of one piece costs a fraction of a unit and no prefix.
4. `sweep` on new layouts until every piece passes there. Then whole runs with `--label` on new layouts: they test
   what a sweep cannot, namely the hand-over from one piece to the next, the step total and the posture your earlier
   phases leave.
5. Rehearse natively only a bundle that passed those whole runs.

Hand-driven native episodes remain permitted. Weigh their cost: every command of a hand-driven episode is a model
turn, the episode uses one of the few native episodes, and a later step can only be tried after the earlier ones were
driven by hand. A piece tried by a short program from an arranged scene needs one command.
