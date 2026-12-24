
## Step 3 is done by workers, at the same time

This session has up to <<CAP>> subagents (your Agent tool; AGENTS.md and the skill `multi-agent-exploration`). Use
them: the failed pieces of the first sweep are separate jobs, and a learner that repairs them one after another
spends most of its time on one piece while the others wait. Two things differ here from what the skill
`multi-agent-exploration` assumes:

- **Nobody has to hold the practice robot.** The practice service queues requests and serves them one at a time, so
  every worker calls `rm.py` whenever it wants; no turn-taking, no hand-over. Native episodes (manual control,
  `register`, `rehearse`, `submit`) stay with you, the main agent.
- **A worker does not have to create its starting state.** `stage --after k` and `sweep --pieces k` give the scene
  after k sub-goals on any layout before any earlier piece works.

What you do:

1. Before the first sweep (steps 1 and 2 of the order of work), alone: perception for every object of the task, the
   program with all phases, a rest boundary after each sub-goal with its `after_stages`, the conventions every piece
   shares (names in `world`, which hand does what, a parameter prefix per piece). Keep this short; a piece need not
   work.
2. **Right after the first sweep, start the workers: one per group of neighbouring failed pieces, all in one message
   so that they run at the same time.** Do not first try to repair a piece yourself. If only one piece failed, split
   it or give the second worker the piece you trust least. For each worker, `cp -r code/ns code/w_<name>` (the
   service runs any program folder of the workspace) and tell it, in its task text, everything it needs, because a
   worker starts without your context:
   - to read TASK.md, the d3 SKILL.md and FAST.md first;
   - its program folder, the phases and sub-goal numbers that are its own, and what the first sweep said about them
     (the reply and the frames folder);
   - the rules: it changes only the primitives, checks and parameters of its own phases, in its own folder; it uses
     only the practice service (`stage --after`, `trial`, `sweep --pieces`), never a native episode; a change it
     needs in code that several pieces share it reports instead of making;
   - its allowance of practice units (`rm.py ping` shows what is left of the one shared budget; keep what your whole
     runs at the end need);
   - when to return: as soon as its pieces pass one `sweep --pieces` on three new layouts and two arrangements, or
     when its allowance is spent, or when the same failure has survived five different repairs;
   - what to return: the functions and parameters to merge, its judged counts per layout, and what is still weak;
     for each check of its phases what it measures and whether it was seen to fail in a run the operator judged
     not reached (FAST.md, "A check must be able to fail"); and where its last phase leaves both hands.
3. When the workers return, merge the accepted pieces into `code/ns` (only you edit `code/ns`). The workers tested
   their pieces from the operator's scenes, each alone; nobody has yet run a piece behind another worker's piece.
   So first run every piece behind the piece before it on a new layout (order of work, step 3), then `sweep` on new
   layouts, and go on with step 4. A piece that fails there goes back to a worker with the layout, the reply and the
   frames, and with the instruction to start its trials from the scene before the previous piece (`stage --after`
   for that scene, `trial --through` the end of its own piece). What no piece owns is yours: the step total, the hand-over between pieces, the bundle export.
