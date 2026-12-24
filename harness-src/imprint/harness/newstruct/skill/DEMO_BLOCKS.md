<<BEGIN NOGATE>>
> **This protocol replaces step 1 of the workflow in `AGENTS.md` for this session.** Ignore the sentences of `AGENTS.md`
> that say to control the robot yourself and to confirm a manual success before automating, and the sentence that says
> to report a blocker when a prerequisite is not met. **A manual success is NOT required** before you write or practise
> the program, and it is **not a prerequisite** for `register`, `rehearse` or `submit` (they check only that the bundle
> exists and, for `submit`, that a rehearsal of that exact bundle ran cleanly to its end). **Do not spend exploration
> episodes on manual teleoperation.** Write the program from the task text, the goal images and the demonstrations;
> <<PRACTISE>>; keep the exploration episodes for rehearsals of the frozen bundle.
<<END>>
<<BEGIN PRACTISE_W3>>
practise it with whole simulated episodes (`rm.py run`, `rm.py batch`, `rm.py deploy`)
<<END>>
<<BEGIN PRACTISE_D1R3>>
practise it with the simulator commands of this skill (`rm.py run`, `batch`, `deploy`, `stage`, `trial`, `tune`)
<<END>>
<<BEGIN PRACTISE_D3>>
practise it with the simulator commands of this skill (`rm.py run`, `batch`, `deploy`, `stage`, `trial`, `practice`, `digest`)
<<END>>
<<BEGIN PRACTISE_N3>>
this session has no simulator, so your exploration episodes are the only episodes of your program you can run: use them to rehearse frozen bundles of your program (`register`, `rehearse`), never for manual control, and test everything else offline on the demonstrations and the images
<<END>>
<<BEGIN FACTS_bimanual_hanoi3_wide>>
**What the demonstrations show of THIS task, and what they do not.** They are the three official demonstrations of the
two-move task `bimanual_hanoi_random` (the same three that RAX's expert mode would show), recorded on the official, narrow
layouts. The instruction they were recorded for is: "Execute the final two moves of the three-level Tower of Hanoi: move
the medium disk from the middle peg to the right peg with the right hand, then move the small disk from the left peg to
the right peg with the left hand." So they show **moves 2 and 3** of the three-move task in `TASK.md` (medium disk
middle peg to right peg with the right hand; small disk left peg to right peg with the left hand), starting with the
large disk on the right peg and the small disk already on the left peg. **Move 1, the small disk lifted off the top of
the medium disk on the middle peg and put on the left peg, is NOT demonstrated**: the demonstrations show disks being
put down on top of another disk, never one being taken off another, and they do not say which hand should do move 1.
For move 1 you have only `TASK.md`, the goal images, your cameras and what your own episodes show; the demonstrations
are a prior for the small disk's grasp and release (move 3) and for the whole task's timing, not a recording of move 1.
<<END>>
<<BEGIN FACTS_bimanual_hanoi7_wide>>
**What the demonstrations show of THIS task, and what they do not.** They are the three official demonstrations of the
two-move task `bimanual_hanoi_random` (the same three that RAX's expert mode would show), recorded on the official, narrow
layouts. The instruction they were recorded for is: "Execute the final two moves of the three-level Tower of Hanoi: move
the medium disk from the middle peg to the right peg with the right hand, then move the small disk from the left peg to
the right peg with the left hand." So they show **moves 6 and 7** of the seven-move task in `TASK.md` (medium disk
middle peg to right peg with the right hand; small disk left peg to right peg with the left hand), starting from the
arrangement after move 5: the large disk on the right peg, the medium disk on the middle peg and the small disk on the
left peg. **Moves 1 to 5 are NOT demonstrated**: the small disk lifted off the top of the three-disk stack on the left
peg and put on the empty right peg (move 1), the medium disk lifted off the large disk and put on the empty middle peg
(move 2), the small disk taken from the right peg and put on the medium disk (move 3), the large disk moved from the
left peg to the right peg (move 4), and the small disk lifted off the medium disk and put on the empty left peg
(move 5). The demonstrations show the medium and the small disk being put down on top of another disk; they never show
a disk being taken off another disk, a disk being put on an empty peg, or the large disk being moved, and they do not
say which hand should do moves 1 to 5. For those moves you have only `TASK.md`, the goal images, your cameras and what
your own episodes show; the demonstrations are a prior for the medium and the small disk's grasp and release (moves 6
and 7) and for the time one move takes, not a recording of moves 1 to 5.
<<END>>
<<BEGIN REAL_INTRO>>
This session gives you three demonstrations of a person doing the task on the official, narrow layouts, recorded as a
real robot would record them (proprioception, commands, timestamps and camera video; no object poses), plus the task
text (`TASK.md`) and the goal images it names. Use the demonstrations for three things only:

1. **Structure**: the sub-goals in order, which hand does what (and what can run in parallel), the contact mode, the
   object relations at key moments, what "done" looks like, and where the person slowed down (delicate phases).
2. **Parameter priors**: object-relative values with an uncertainty (grasp point and approach in the object frame,
   heights, hand postures, durations). A prior is a starting point; evidence may overrule it.
3. **Check calibration**: your sub-goal checks and your success check must accept every demonstrated state.

Never replay demonstration rows (whole or in pieces, re-posed or not) as motion: that fails on wide layouts. Your motions
are generated by your own object-relative program for the layout at hand.
<<END>>
<<BEGIN REAL_HAVE_ROWS>>
| `demos/demo_k/trajectory.npz` | `state` (T, 46) proprio: 0:3 right flange position, 3:7 right flange quaternion wxyz, 7:10 left position, 10:14 left quaternion, 14:30 right hand joints, 30:46 left hand joints (finger order right ff mf rf th, left rf mf ff th); `action` (T, 46): commanded right flange position 3 + quaternion wxyz 4 + hand 16, then the left the same; `action_rotvec` (T, 44): the same with rotation vectors (the row format the robot takes); `timestamp` (T,): the teleoperation clock (30 Hz). One row = one control step (0.02 s of the recording's own clock) |
| `demos/demo_k/videos/` | `random_camera.mp4` (scene camera), `wrist_left.mp4`, `wrist_right.mp4` |
| `demos/demo_k/frames/` | keyframes of the scene camera; `index.json` gives each one's step |
| `demos/MANIFEST.json` | what each demonstration holds, with hashes; no camera calibration was recorded |
| `template/newstruct/brief/` | the brief tool (step 1 of the workflow) and the hand model it needs |
| `tools/brief.py` | runs the brief tool with the Python that has MuJoCo |
<<END>>
<<BEGIN REAL_BRIEF>>
1. **Before episode 1: the brief.** Read `TASK.md`, look at the goal images and run `rm.py info`. Run the brief tool on
   the demonstrations, from the workspace root, as one command (`tools/brief.py` runs it with `<<PY>>`, the Python that
   has MuJoCo for the hand's forward kinematics; the hand model ships with the tool):

   ```
   python3 <<SKILLDIR>>/tools/brief.py <<DEMOLIST>> --out memory/brief.json [--hand-object right=<name>] [--hand-object left=<name>] [--symmetry <name>=<deg>] [--yaw-offset <name>=<deg>] [--target <name>=release|none|<other object>]
   ```

   The tool knows no task; tell it what you read from `TASK.md` and the images: which object each hand moves (default
   `right_object` / `left_object`), an object's yaw symmetry (90 square, 180 rod; default 360), its axis relative to the
   hand's squeeze direction at the grasp (`--yaw-offset`, default 0), and where it goes (`--target`: `release` =
   relative to where it was let go, the default; another object's name = relative to that object's frame). It prints
   and saves per hand the phases and key moments (contact, lift-off, release), the objects' poses at grasp and release
   estimated from the fingertips (the demonstrations hold no object poses; an object's position is the grasp point
   between the fingertips), the hands' trajectories in those object frames and a priors table (value +- std, which
   demonstration and step; the std reflects the demonstrations' spread only, not the estimation error). Watch the
   videos' keyframes too. Then write `memory/BRIEF.md`: the sub-goals in order, which hand does what, what "done" looks
   like in the cameras, the checks<<BRIEFREST>>, the delicate phases, and a parameter table: priors from the brief
   where the demonstrations show the motion, hand-set values with a wide `std` and a `range` where they do not. Your
   checks must accept every demonstrated state (build `world` from the brief's object estimates at that moment and
   `state` from the demonstration's row).
<<END>>
<<BEGIN REAL_DESC>>
A five-block object-relative program built from the task text, the goal images and demonstrations (structure and priors, never replayed)
<<END>>
