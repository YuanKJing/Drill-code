# Finding and fixing the problems of every step at once

A whole run stops at its first failed step. The problems of the later steps stay hidden until every earlier step
works, so they are found one at a time, in task order, and each needs the whole prefix to be replayed. In this
session the operator can also set the scene by hand as it stands after any number of the task's sub-goals, without
the robot. Two commands of the practice service use that (same client, same rules as in SKILL.md):

```
python3 <this-skill>/tools/rm.py sweep --program code/ns [--layout L3-0 | --layouts L3-0 L4-0 | --seed 3 --draw 2] [--pieces 2 5] [--variations 0 1]
python3 <this-skill>/tools/rm.py stage --program code/ns --after <k> [--layout L3-0 | --seed 3] [--variation 0]
```

- **`sweep`** runs every piece of the program once on each layout, each piece from its own start scene: the first
  piece from the layout's reset, the piece that starts at the rest boundary declaring `"after_stages": k` from the
  scene the operator arranges after k sub-goals. A piece runs to the next rest boundary that declares more sub-goals
  (or to the end of the program) and is judged there like a trial. The pieces of one layout together count at most
  1 unit, the same as one whole run, and a failure in one piece does not hide the others. Per piece the reply gives
  `ok`, `progress`, `target`, `steps`, `failed_checks`, `not_at_rest` (what the operator sees moving or touched when
  the scene is not at rest) and `frames`. At most 8 layouts per call. Nothing is stored.
- **`sweep --pieces k ...`** runs only the pieces that start after these numbers of sub-goals (0: the piece from the
  reset); **`--variations 0 1`** runs each arranged piece once per arrangement of the layout (at most 4). One command
  therefore tells you how one piece does on several layouts and arrangements, each rollout at that piece's share of
  a unit: `sweep --program code/ns --pieces 1 --seed 7 --draw 3 --variations 0 1` is six judged runs of the piece
  after sub-goal 1 on three new layouts.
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

## A check must be able to fail

For every phase ask what its check returns when the phase has done nothing. If the answer is "passed", it is not a
check: one that returns true and only records evidence, or one that only tests that the hand has moved away, is of
this kind. At the formal evaluation nobody tells the program that a sub-goal was missed; it carries on, and no later
sub-goal can count.

- The operator shows you these checks. In the reply of every judged run compare `checks` with `progress`: a phase
  whose check passed in a run where the operator did not count its sub-goal has a check that cannot be trusted.
  Repair the check before the piece counts as repaired, not only the motion.
- Some results the robot cannot see at all (a press that leaves nothing to look at). Then check the nearest thing
  that can be measured, from the measured arm pose and not from the command: where the fingertip was at the end of
  the push against where the target is, or that the arm stopped short of its command there (contact). When that
  measure is doubtful, do the action again (deeper, or with the other hand) instead of going on: a repeated press
  costs few steps, a missed sub-goal costs the episode.
- Because only the operator can tell whether such a piece worked, it needs more judged runs than the others before
  the whole runs: behind the piece before it (step 3), on at least four new layouts.

## An order of work that uses it

1. Perception, then a first version of every piece with a rest boundary after each sub-goal. A piece need not work
   before the next is written.
2. `sweep` on two layouts. Read every failed piece, not only the first. The sum of the pieces' `steps` is close to
   the step total of the program (each piece starts with the arms at their initial pose, which a whole run does
   not): compare it with the episode limit now, not after the pieces work.
3. Repair each failed piece from its arranged scene (`stage --after k`, then `trial --state <id>`). One trial of one
   piece costs a fraction of a unit and no prefix. A piece is not repaired when it passes on the layout you repaired
   it on: run it on three new layouts and two arrangements with one `sweep --pieces k` before you go on. A whole run
   that fails at a piece you never tried on a second layout costs a unit and tells you what that sweep tells you for
   a fraction of it.
   **A piece counts as repaired only when it has also passed behind the piece before it**, on two new layouts:
   `stage --after <the sub-goals done before the previous piece>`, then `trial --state <id> --through <the rest
   boundary that ends this piece>`. The piece then starts from what your own previous piece leaves and not from the
   operator's tidy scene. (The first piece has no predecessor: the reset is its scene. For the second piece the
   scene before its predecessor is the reset: `stage --upto <first phase>` gives its id.) When a piece passes from the
   arranged scene and fails behind its predecessor, the cause is in what the predecessor leaves. Look at the frames
   for: a hand still above or in front of the next object (it hides the object from the camera or is taken for part
   of it); an arm posture from which the next reach cannot be made; a door, lid or handle not exactly where the
   arranged scene has it; the steps already used. Repair it where it is cheap, usually by letting the predecessor
   end with its hands clear of the next object and in a known posture, and run the pair again.
4. `sweep` on new layouts until every piece passes there, and every pair of neighbouring pieces once on a new layout
   (step 3; all pairs of a program together cost about two units, and each failure they find would otherwise cost a
   whole run). Then whole runs with `--label` on new layouts: they test
   what a sweep cannot, namely the hand-over from one piece to the next, the step total and the posture your earlier
   phases leave. When a whole run fails at a piece, go back to step 3 for that piece; do not answer it with another
   whole run.
5. Rehearse natively only a bundle that passed those whole runs.

Hand-driven native episodes remain permitted. Weigh their cost: every command of a hand-driven episode is a model
turn, the episode uses one of the few native episodes, and a later step can only be tried after the earlier ones were
driven by hand. A piece tried by a short program from an arranged scene needs one command.
