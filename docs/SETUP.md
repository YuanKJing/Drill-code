# Setup Guide (Simulation Benchmarks v1)

Drill builds on top of the open-source [RAX](https://github.com/robot-agent-exploration/rax) harness (`dexjoco/native` for DexJoCo, RoboTwin 2.0, and LIBERO-10; `robodojo-behavior/native` for RoboDojo) and runs on Linux with an NVIDIA GPU and Bubblewrap (`bwrap`).

Real-robot adaptation is excluded from v1 and will be added in a subsequent release.

---

## 1. Prerequisites

- **OS & GPU**: Linux (Ubuntu 20.04/22.04+), NVIDIA GPU with EGL/Vulkan support (`nvidia-smi` working), `bwrap` (Bubblewrap) installed for sandboxed agent execution.
- **Python**: Python 3.10+ on the host (`pip install -e ".[dev]"` for running offline tests).
- **Agent CLI & credentials**:
  - **Claude Code** (`claude`): set one of `CLAUDE_CODE_OAUTH_TOKEN` (RAX `claude-login` provider), `ANTHROPIC_API_KEY` (`NEWSTRUCT_PROVIDER=anthropic`), or `OPENROUTER_API_KEY` (`NEWSTRUCT_PROVIDER=openrouter`).
  - **Codex CLI** (`codex`): set `OPENAI_API_KEY` (or a configured Codex profile).

Run the preflight checker at any time to verify paths and binaries:

```bash
python3 scripts/check_env.py
```

---

## 2. Clone Upstream RAX

Drill patches private per-run copies of RAX (your base clone stays clean except for the idempotent DexJoCo wide-layout bootstrap).

### For DexJoCo, RoboTwin 2.0, and LIBERO-10

```bash
mkdir -p ~/rax
git clone --branch dexjoco/native https://github.com/robot-agent-exploration/rax.git ~/rax/rax-dexjoco
export DRILL_RAX_DEXJOCO=~/rax/rax-dexjoco
```

Follow the RAX README inside `~/rax/rax-dexjoco` to set up the `host` and `dexjoco` Python environments (`runtime/envs/{host,dexjoco}`).

### For RoboDojo

```bash
git clone --branch robodojo-behavior/native https://github.com/robot-agent-exploration/rax.git ~/rax/rax-robodojo
export DRILL_RAX_ROBODOJO=~/rax/rax-robodojo
```

Follow the RAX README inside `~/rax/rax-robodojo` to install RoboDojo and its Python environment.

---

## 3. Benchmark-Specific Setup

### 3.1 DexJoCo (11 Official + 6 Long-Horizon Tasks)

1. Bootstrap your RAX `dexjoco/native` checkout once (installs `wide_layouts.py` and gated hooks):
   ```bash
   python3 scripts/bootstrap_rax_dexjoco.py "$DRILL_RAX_DEXJOCO"
   ```
2. Install reference demonstrations for official tasks (via RAX's script inside `$DRILL_RAX_DEXJOCO`):
   ```bash
   cd "$DRILL_RAX_DEXJOCO"
   runtime/envs/host/bin/python scripts/setup_dexjoco_demos.py --gpu 0 --task bimanual_hanoi
   ```
3. Point the optional environment variables if your paths differ from `~/rax/...`:
   ```bash
   export DRILL_RAX_DEXJOCO=~/rax/rax-dexjoco
   export DRILL_DEXJOCO_SRC=~/rax/rax-dexjoco/DexJoCo
   export DRILL_DEXJOCO_DEMOS=~/rax/runtime-dexjoco/reference-demos/dexjoco
   ```
4. Prepare a private run root and run a dry check (no model call) or full run:
   ```bash
   # Official DexJoCo task (11 tasks; pass --no-demos if running without experts)
   python3 imprint/harness/dexjoco11/prepare_root.py ~/runs/d11-hanoi --task bimanual_hanoi
   bash imprint/harness/dexjoco11/launch_drill.sh ~/runs/d11-hanoi bimanual_hanoi dry

   # Long-horizon task (bimanual_hanoi7_wide, bimanual_block_stack6, bimanual_block_stack9,
   #                    bimanual_cook_pack, bimanual_microwave_serve, bimanual_cook_deliver)
   python3 imprint/harness/dexjoco_long/prepare_root.py ~/runs/long-hanoi7 --task bimanual_hanoi7_wide
   bash imprint/harness/dexjoco_long/launch_drill.sh ~/runs/long-hanoi7 bimanual_hanoi7_wide dry
   ```
   Replace `dry` with `run` (with `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` set) to start the agent.

---

### 3.2 RoboTwin 2.0 (50 Official Tasks)

1. Install [RoboTwin 2.0](https://github.com/RoboTwin-Platform/RoboTwin) in its own Python environment and export:
   ```bash
   export ROBOTWIN_ROOT=/path/to/RoboTwin
   export ROBOTWIN_PYTHON=/path/to/robotwin-env/bin/python
   ```
2. (Optional) Generate 3 RGB-D + proprioception demonstrations and their `brief.json`:
   ```bash
   python3 benchmarks/robotwin/rax_robotwin/make_demos.py \
       --task handover_block_random \
       --out ~/data/robotwin-demos/handover_block_random \
       --rgbdp
   python3 benchmarks/robotwin/skills/rt_brief.py ~/data/robotwin-demos/handover_block_random/experts
   ```
3. Prepare a private Drill cell (or `--mode rax` for the native RAX baseline):
   ```bash
   python3 benchmarks/robotwin/prepare_cell.py \
       --rax "$DRILL_RAX_DEXJOCO" \
       --dest ~/runs/rt-handover_block_random-drill \
       --task handover_block_random \
       --mode drill \
       --episodes 16 \
       --formal-episodes 50 \
       --demos ~/data/robotwin-demos/handover_block_random
   ```
   See [benchmarks/robotwin/README.md](../benchmarks/robotwin/README.md) for details.

---

### 3.3 LIBERO-10 (10 Official Tasks)

1. Install [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) / LIBERO-PRO and download the `libero_10` `.hdf5` dataset, then export:
   ```bash
   export LIBERO_ROOT=/path/to/LIBERO-PRO
   export LIBERO_PYTHON=/path/to/libero-venv/bin/python
   export LIBERO_CONFIG_PATH=/path/to/libero-config
   export LIBERO_DATASETS=/path/to/datasets/libero_10
   ```
2. (Optional) Convert 3 human demonstrations and extract `brief.json`:
   ```bash
   python3 benchmarks/libero/rax_libero/make_demos.py \
       --task kitchen4_bowl_drawer \
       --out ~/data/libero-demos/kitchen4_bowl_drawer
   python3 benchmarks/libero/skills/lb_brief.py ~/data/libero-demos/kitchen4_bowl_drawer/experts
   ```
3. Prepare a private Drill cell:
   ```bash
   python3 benchmarks/libero/prepare_cell.py \
       --rax "$DRILL_RAX_DEXJOCO" \
       --dest ~/runs/lb-kitchen4_bowl_drawer-drill \
       --task kitchen4_bowl_drawer \
       --mode drill \
       --episodes 16 \
       --formal-episodes 50 \
       --demos ~/data/libero-demos/kitchen4_bowl_drawer
   ```
   See [benchmarks/libero/README.md](../benchmarks/libero/README.md) for all 10 task names.

---

### 3.4 RoboDojo (7 RAX Benchmark Tasks + Custom)

1. Clone RAX `robodojo-behavior/native` (`$DRILL_RAX_ROBODOJO`) and install RoboDojo per RAX's instructions.
2. (Optional) Convert 3 teleoperated dataset episodes into `runtime/experts/`:
   ```bash
   export ROBODOJO_DATA_ROOT=/path/to/RoboDojo/data/RoboDojo
   python3 benchmarks/robodojo/make_demos.py make_kong --out ~/data/robodojo-demos/make_kong
   ```
3. Prepare a private Drill cell:
   ```bash
   python3 benchmarks/robodojo/prepare_cell.py \
       --rax "$DRILL_RAX_ROBODOJO" \
       --dest ~/runs/rd-make_kong-drill \
       --task make_kong \
       --mode drill \
       --episodes 32 \
       --formal-episodes 50 \
       --demos ~/data/robodojo-demos/make_kong
   ```
   See [benchmarks/robodojo/README.md](../benchmarks/robodojo/README.md) for the full 7-task table.

---

## 4. Offline Verification (No GPU / No Model Calls)

You can run the full CPU-only unit test suite without any GPU, simulator, or API key:

```bash
pytest -v
```

To also verify all RAX installers and patch anchors against local clones of public RAX:

```bash
DRILL_TEST_RAX_DEXJOCO=~/rax/rax-dexjoco \
DRILL_TEST_RAX_ROBODOJO=~/rax/rax-robodojo \
pytest -v
```
