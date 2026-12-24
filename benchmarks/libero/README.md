# Drill on LIBERO-10

This directory packages the **LIBERO-10** RAX backend (all 10 official `libero_10` tasks, evaluated on LIBERO's 50 official `.pruned_init` states) together with the unified **Drill** harness (`manual-flex` skill, shared episode/segment budget ledger, exact rest-state restore/judge, and the one-arm advisory-v2 5-block S1 runtime).

## Contents

- `rax_libero/` — RAX `libero` backend (`install.py`, 10-task `tasks.py`, MuJoCo/robosuite `session.py` + `server.py` + `process.py`, `benchmark.py`, `demonstrations.py`, `make_demos.py`, `agent_skills/`). Its `backend.py` is generated cleanly from `benchmarks/robotwin/rax_robotwin/backend.py`.
- `drill/` — One-arm Drill `manual-flex` skill (`SKILL.md`, `RETRY.md`, `experience/`, `template/s1/` advisory-v2 runtime with single-arm `primitives.py` & `ground.py`, `tools/{rm.py, practice_cli.py, experience.py}`), `shared_budget.py`, `banner.md`, and `start_prompt.txt`.
- `skills/lb_brief.py` — Extracts gripper grasp/release priors and rest boundaries (`brief.json`) from RGB-D + proprioception demonstrations.
- `prepare_cell.py` — Creates a clean, private RAX cell with LIBERO-10 + Drill (or native RAX baseline) installed.

## Supported Tasks

`kitchen4_bowl_drawer`, `kitchen6_mug_microwave`, `kitchen3_stove_moka`, `kitchen8_two_moka`, `living2_soup_sauce_basket`, `living1_soup_cheese_basket`, `living2_cheese_butter_basket`, `living5_two_mugs_plates`, `living6_mug_plate_pudding`, `study1_book_caddy`.

## Prerequisites

1. Clone public RAX (`dexjoco/native`):
   ```bash
   git clone --branch dexjoco/native https://github.com/robot-agent-exploration/rax.git ~/rax/rax-dexjoco
   ```
2. Install [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) / LIBERO-PRO + `libero_10` `.hdf5` demonstrations and set:
   ```bash
   export LIBERO_ROOT=/path/to/LIBERO-PRO
   export LIBERO_PYTHON=/path/to/libero-venv/bin/python
   export LIBERO_CONFIG_PATH=/path/to/libero-config
   export LIBERO_DATASETS=/path/to/datasets/libero_10
   ```
3. (Optional) Convert 3 human demonstrations from `libero_10` `.hdf5` into RAX RGB-D + proprioception format:
   ```bash
   python3 benchmarks/libero/rax_libero/make_demos.py \
       --task kitchen4_bowl_drawer \
       --out ~/data/libero-demos/kitchen4_bowl_drawer
   python3 benchmarks/libero/skills/lb_brief.py ~/data/libero-demos/kitchen4_bowl_drawer/experts
   ```

## Prepare a Drill Cell

```bash
python3 benchmarks/libero/prepare_cell.py \
    --rax ~/rax/rax-dexjoco \
    --dest ~/runs/lb-kitchen4_bowl_drawer-drill \
    --task kitchen4_bowl_drawer \
    --mode drill \
    --episodes 16 \
    --formal-episodes 50 \
    --demos ~/data/libero-demos/kitchen4_bowl_drawer
```

Then run the `next_command` printed in `CELL.json` to configure and launch the RAX session.
