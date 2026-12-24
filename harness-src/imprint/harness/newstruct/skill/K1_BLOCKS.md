Knowledge blocks "k1" (2026-11-25): the sentences of the d3 text (skill/D3_BLOCKS.md) that are advice or findings rather than a
description of the d3 commands, for a whole-episode (w3) build with `NEWSTRUCT_SKILL_EXTRA=k1`. Each block names in `AFTER` the
exact w3 text it is put after. The sentences marked SAME in build_skill.py must be word for word in the d3 text (checked at build
time); only the clause that names a d3 command is replaced by its whole-episode counterpart.
Why: prereg/2026-11-25_ywang_w3k-units30.md (the d3 and w3 texts of prereg 2026-11-24 differed in more than the commands).

<<BEGIN K1_CHECKS_AFTER>>
- **Your checks are all you have during a run.** They are computed from your perception, so they can be wrong in
  both directions. A check that fails wrongly stops good runs; a check that passes wrongly hides bad ones.
<<END>>
<<BEGIN K1_CHECKS>>
- **Why checks are wrong in perception:** a check on a held object is computed from a partly hidden object (the fingers cover
  part of it, and on a measured reference program the perceived centre of a held disk was about 30 mm off, so a 20 mm check
  on it failed on 76 to 88 percent of the runs in which the move succeeded); a tolerance chosen when poses were exact is too
  tight for your own perception; a check that tests a pose you cannot see well tests your perception, not the move.
  **Read, per phase, how often a check failed on runs whose `label` was true, and repair or relax that check before you change
  parameters.** While an object is in the hand, prefer its pose from proprioception (the flange pose plus the grasp
  offset you commanded) to the camera.
- **A program must not depend on memory that a new run lacks**: nothing your blocks kept in Python
  variables survives into the next run, so a disk that `ground.locate` does not see at the survey must be reported as missing
  (leave it out of `world`, let the survey's `seen` check fail and the phase retry), not filled in from the last world it saw
  and not raised as a `KeyError`.
<<END>>
<<BEGIN K1_FIRST_AFTER>>
   bad but you doubt them: a label is the only way to find a wrong check.
<<END>>
<<BEGIN K1_FIRST>>
   Then run three or four whole episodes with `--label` (`rm.py batch --draw 4 --seed <s> --label`) and count from the
   replies how many runs reached and completed each move.
<<END>>
<<BEGIN K1_RESERVE_AFTER>>
   hand): change the program, not the numbers.
<<END>>
<<BEGIN K1_RESERVE>>
 Keep about a third of the budget for steps 6 and 7.
<<END>>
