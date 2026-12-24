
## Working on the pieces at the same time

Up to <<CAP>> subagents may run at once in this session (AGENTS.md and the skill `multi-agent-exploration`). Two
things differ here from what that skill assumes:

- **Nobody has to hold the practice robot.** The practice service queues requests and serves them one at a time, so
  every worker may call `rm.py` whenever it wants; no turn-taking, no hand-over. Native episodes (manual control,
  `register`, `rehearse`, `submit`) stay with the main agent.
- **A worker does not have to create its starting state.** `stage --after k` gives the scene after k sub-goals on any
  layout before any earlier piece works. The pieces between rest boundaries are therefore independent pieces of
  work from the first minute.

A division that fits this:

1. The main agent, alone and briefly: the brief; `ground.locate` for every object of the task; `spec.json` with all
   phases, a rest boundary after each sub-goal with its `after_stages`, and a placeholder primitive and check per
   phase; the conventions every piece shares (names in `world`, which hand does what, a parameter prefix per piece).
   Workers can start as soon as this skeleton loads in the service (`rm.py sweep` on one layout shows that it does).
2. One worker per group of neighbouring sub-goals, each with its own copy of the program (`cp -r code/ns
   code/w_<name>`: the service runs any program folder of the workspace) and an allowance of practice units. A
   worker changes only the primitives, checks and parameters of its own phases in its own copy, practises from
   arranged scenes on at least three layouts and two variations, and reports: the functions and parameters to
   merge, its judged trial counts per layout, and what is still weak. A change it needs in shared code
   (`ground.py`, a helper several pieces use) it proposes to the main agent.
3. The main agent merges accepted pieces into `code/ns` (only the main agent edits `code/ns`), runs `sweep` and then
   whole runs on new layouts, and hands a failed piece back to its worker with the layout, the reply and the frames.
   While workers practise, the main agent can prepare what no piece owns: the step total, the hand-over between
   pieces, the bundle export.

The practice units are one shared budget (`rm.py ping` shows what is left); give each worker an allowance and keep
what the whole runs of the end need. Each worker reads TASK.md, SKILL.md and this file before it starts.
