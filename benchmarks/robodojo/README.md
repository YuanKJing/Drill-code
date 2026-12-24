# Drill on RoboDojo

This directory packages the **RoboDojo** Drill integration on top of public RAX (`robodojo-behavior/native`): exact rest-state snapshots/restores (`robodojo_rest`), the unified `manual-flex` skill, the shared episode/segment budget ledger (`shared_budget.py`), the advisory-v2 5-block S1 runtime, and demonstration conversion (`make_demos.py`).

## Contents

- `install_rest.py`, `rest.py`, `rest_tool.py`, `drill.py` — Patches a private RAX `robodojo-behavior/native` copy to expose the operator-managed `robodojo_rest` tool (kept episode starts, exact state restore, operator progress judge).
- `drill/` — Drill `manual-flex` skill (`SKILL.md`, `RETRY.md`, `experience/`, `template/s1/` RoboDojo advisory-v2 runtime, `tools/{rm.py, practice_cli.py, experience.py}`), `shared_budget.py`, `banner.md`, and `start_prompt.txt`.
- `make_demos.py` — Converts 3 teleoperated RoboDojo dataset episodes (`.hdf5`) into `runtime/experts/` with frames, proprioception (`state.npz`), and `brief.json`.
- `prepare_cell.py` — Creates a clean, private RAX cell with RoboDojo + Drill (or native RAX baseline) installed.

## Supported Tasks

Includes default RAX-protocol budgets for all 7 RAX RoboDojo benchmark tasks (`make_toast_random`, `hang_mugs_random`, `sweep_blocks_random`, `plug_in_charger`, `swap_blocks`, `make_kong`, `pour_by_language`), and works with any RoboDojo task supported by your RAX checkout.

## Prerequisites

1. Clone public RAX (`robodojo-behavior/native`):
   ```bash
   git clone --branch robodojo-behavior/native https://github.com/robot-agent-exploration/rax.git ~/rax/rax-robodojo
   ```
2. Follow RAX's RoboDojo installation instructions to install RoboDojo and its Python environment.
3. (Optional) Convert 3 teleoperated demonstrations (for tasks with dataset episodes):
   ```bash
   export ROBODOJO_DATA_ROOT=/path/to/RoboDojo/data/RoboDojo
   python3 benchmarks/robodojo/make_demos.py make_kong --out ~/data/robodojo-demos/make_kong
   ```

## Prepare a Drill Cell

```bash
python3 benchmarks/robodojo/prepare_cell.py \
    --rax ~/rax/rax-robodojo \
    --dest ~/runs/rd-make_kong-drill \
    --task make_kong \
    --mode drill \
    --episodes 32 \
    --formal-episodes 50 \
    --demos ~/data/robodojo-demos/make_kong
```

Then run the `next_command` printed in `CELL.json` to configure and launch the RAX session.
