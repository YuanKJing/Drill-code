# Not Every Trial Deserves a Token: Accelerating Robot Agents with Local Drilling

![Overview of Drill](assets/drill-overview.webp)

Drill is a framework for coding agents that learn robot programs by trial and error. When a robot fails late in a task, retesting an edit can mean replaying every earlier step. Drill lets the agent retest only that stage from a saved rest state, and lets the program retry a missed grasp in place without a model call. See the [project page](https://yuankjing.github.io/Drill-project-page/) for the method and demonstrations.

## Method

From one or a few demos, a coding agent writes a 5-part program (`spec.json`, `strategy.json`, `params.json`, `verify.py`, and perception/primitive modules) whose stages can each be checked, paused at rest states, resumed, and retried locally.

[![Drill learns a task in five steps: learn, check, drill, retry, run](assets/drill-method.webp)](https://yuankjing.github.io/Drill-project-page/#method)

## What Is Included (v1 — Simulation Benchmarks)

This release covers all **four simulation benchmarks** on top of [RAX](https://github.com/robot-agent-exploration/rax). Real-robot adaptation will follow in a future release.

| Benchmark / Component | Tasks & Scope | Path |
| --- | --- | --- |
| **Drill Core (DexJoCo)** | 5-block runtime, practice service, stage judge, CLI tools, skills | `harness-src/imprint/` |
| **DexJoCo Official** | 11 official DexJoCo tasks (single-arm & bimanual) | `imprint/harness/dexjoco11/` |
| **DexJoCo Long-Horizon** | 6 staged tasks: Hanoi7, Stack6, Stack9, Cook Pack, Microwave Serve, Cook Deliver | `imprint/harness/dexjoco_long/` |
| **RoboTwin 2.0** | 50 official tasks (`demo_clean` & `demo_randomized` C2R), RAX backend + Drill `manual-flex` & shared budget | `benchmarks/robotwin/` |
| **LIBERO-10** | 10 official `libero_10` tasks (50 official init states), RAX backend + one-arm Drill `manual-flex` | `benchmarks/libero/` |
| **RoboDojo** | 7 RAX benchmark tasks (+ custom), `robodojo_rest` patch + Drill `manual-flex` & shared budget | `benchmarks/robodojo/` |
| **Setup & Preflight** | RAX bootstrapper, environment checker, offline unit test suite | `scripts/`, `docs/SETUP.md`, `tests/` |

## Quick Start

See [docs/SETUP.md](docs/SETUP.md) for complete installation instructions (RAX, simulators, demonstrations, and API keys).

### 1. Check your environment

```bash
python3 scripts/check_env.py
```

### 2. DexJoCo (Official & Long-Horizon)

```bash
# Bootstrap a fresh public RAX (dexjoco/native) checkout once
python3 scripts/bootstrap_rax_dexjoco.py ~/rax/rax-dexjoco

# Prepare a workspace for one long-horizon or official task
python3 imprint/harness/dexjoco_long/prepare_root.py ~/runs/hanoi7 --task bimanual_hanoi7_wide

# Dry check (no model call), then run
bash imprint/harness/dexjoco_long/launch_drill.sh ~/runs/hanoi7 bimanual_hanoi7_wide dry
bash imprint/harness/dexjoco_long/launch_drill.sh ~/runs/hanoi7 bimanual_hanoi7_wide run
```

### 3. RoboTwin 2.0 / LIBERO-10 / RoboDojo

```bash
# RoboTwin 2.0 (50 tasks)
python3 benchmarks/robotwin/prepare_cell.py \
    --rax ~/rax/rax-dexjoco --dest ~/runs/rt-handover_block_random \
    --task handover_block_random --mode drill --episodes 16

# LIBERO-10 (10 tasks)
python3 benchmarks/libero/prepare_cell.py \
    --rax ~/rax/rax-dexjoco --dest ~/runs/lb-kitchen4_bowl_drawer \
    --task kitchen4_bowl_drawer --mode drill --episodes 16

# RoboDojo (on RAX robodojo-behavior/native)
python3 benchmarks/robodojo/prepare_cell.py \
    --rax ~/rax/rax-robodojo --dest ~/runs/rd-make_kong \
    --task make_kong --mode drill --episodes 32
```

Each `prepare_cell.py` writes `CELL.json` with the exact `configure_auto_research.py` command for that cell.

### 4. Run Offline Unit Tests (CPU-Only)

```bash
pytest -v
```

## License

Drill is released under the [MIT License](LICENSE). Third-party benchmark license notices live in [LICENSES/](LICENSES/).

## Citation

```bibtex
@misc{jing2026drill,
  title  = {Not Every Trial Deserves a Token: Accelerating Robot Agents with Local Drilling},
  author = {Jing, Junqi and Wang, Yuyang and Jia, Mingyuan and Xie, Yuxiang and Chen, Ruoqu and {Liangliang} and Sheng, Pingyue and Fang, Jiaxin and Cong, Xiaoyan and Wan, Weikang and Xu, Mengdi and Gao, Yuxiang},
  year   = {2026}
}
```
