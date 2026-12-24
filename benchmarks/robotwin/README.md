# Drill on RoboTwin 2.0

This directory packages the **RoboTwin 2.0** RAX backend (all 50 official tasks, clean `demo_clean` and domain-randomized `demo_randomized` / `<task>_random`) together with the unified **Drill** harness (`manual-flex` skill, shared episode/segment budget ledger, exact rest-state restore/judge, and the advisory-v2 5-block S1 runtime).

## Contents

- `rax_robotwin/` — RAX `robotwin` backend (`install.py`, 50-task `tasks.py`, SAPIEN/Vulkan `session.py` + `server.py` + `process.py`, `backend.py`, `benchmark.py`, `demonstrations.py`, `make_demos.py`, `agent_skills/`).
- `drill/` — Drill `manual-flex` skill (`SKILL.md`, `RETRY.md`, `experience/`, `template/s1/` advisory-v2 runtime, `tools/{rm.py, practice_cli.py, experience.py}`), `shared_budget.py`, `banner.md`, and `start_prompt.txt`.
- `skills/rt_brief.py` — Extracts grasp/release/handover priors and rest boundaries (`brief.json`) from RGB-D + proprioception demonstrations.
- `prepare_cell.py` — Creates a clean, private RAX cell with RoboTwin 2.0 + Drill (or native RAX baseline) installed.

## Prerequisites

1. Clone public RAX (`dexjoco/native`):
   ```bash
   git clone --branch dexjoco/native https://github.com/robot-agent-exploration/rax.git ~/rax/rax-dexjoco
   ```
2. Install [RoboTwin 2.0](https://github.com/RoboTwin-Platform/RoboTwin) and set:
   ```bash
   export ROBOTWIN_ROOT=/path/to/RoboTwin
   export ROBOTWIN_PYTHON=/path/to/robotwin-env/bin/python
   ```
3. (Optional) Generate 3 RGB-D + proprioception demonstrations for a task (using RoboTwin's scripted expert):
   ```bash
   python3 benchmarks/robotwin/rax_robotwin/make_demos.py \
       --task handover_block_random \
       --out ~/data/robotwin-demos/handover_block_random \
       --rgbdp
   python3 benchmarks/robotwin/skills/rt_brief.py ~/data/robotwin-demos/handover_block_random/experts
   ```

## Prepare a Drill Cell

```bash
python3 benchmarks/robotwin/prepare_cell.py \
    --rax ~/rax/rax-dexjoco \
    --dest ~/runs/rt-handover_block_random-drill \
    --task handover_block_random \
    --mode drill \
    --episodes 16 \
    --formal-episodes 50 \
    --demos ~/data/robotwin-demos/handover_block_random
```

Then run the `next_command` printed in `CELL.json` to configure and launch the RAX session.
