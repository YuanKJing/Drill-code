# Drill: Not Every Trial Deserves a Token

![Overview of Drill](assets/drill-overview.webp)

Drill is a framework for coding agents that learn robot programs by trial and error. When a robot fails late in a task, retesting an edit can mean replaying every earlier step. Drill lets the agent retest only that stage from a saved rest state, and lets the program retry a missed grasp in place without a model call. See the [project page](https://yuankjing.github.io/Drill-project-page/) for the method and demonstrations.

## What is included

| Part | What it contains | Path |
| --- | --- | --- |
| Drill core | Practice service, stage judge, simulator and program runtime | `harness-src/imprint/newstruct/` |
| Agent interface | Agent skill, command-line tools and launch scripts | `harness-src/imprint/harness/newstruct/` |
| Long-horizon tasks | Hanoi7, Stack6, Stack9, Cook Pack, Microwave Serve, Cook Deliver | `imprint/harness/dexjoco_long/` |
| Official DexJoCo tasks | The 11 tasks of the benchmark | `imprint/harness/dexjoco11/` |

## Usage

Drill runs on Linux with an NVIDIA GPU, on top of [RAX](https://github.com/robot-agent-exploration/rax) (branch `dexjoco/native`, commit `4b577aa`) and [DexJoCo](https://github.com/brave-eai/dexjoco).

```bash
# prepare a workspace for one task
python3 imprint/harness/dexjoco_long/prepare_root.py <root> --task bimanual_hanoi7_wide

# start the agent
bash imprint/harness/dexjoco_long/launch_drill.sh <root> bimanual_hanoi7_wide run
```

The header of each script lists the inputs it needs. A full setup guide will come with the complete code.

## Acknowledgements

Drill builds on [RAX](https://github.com/robot-agent-exploration/rax) (Apache-2.0) and [DexJoCo](https://github.com/brave-eai/dexjoco) (MIT). `fastosc.py` and `hand_kinematics.xml` are derived from DexJoCo; see its [license](LICENSES/DexJoCo-MIT.txt).

## Citation

```bibtex
@misc{jing2026drill,
  title  = {Not Every Trial Deserves a Token: Accelerating Robot Agents with Local Drilling},
  author = {Jing, Junqi and Wang, Yuyang and Jia, Mingyuan and Xie, Yuxiang and Chen, Ruoqu and {Liangliang} and Sheng, Pingyue and Fang, Jiaxin and Cong, Xiaoyan and Wan, Weikang and Xu, Mengdi and Gao, Yuxiang},
  year   = {2026}
}
```

**This is v1. The complete code is being organized and will be released here.**
