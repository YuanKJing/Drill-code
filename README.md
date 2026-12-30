<div align="center">

<img src="assets/drill-logo.svg" alt="Drill logo" width="210">

# Not Every Trial Deserves a Token: Accelerating Robot Agents with Local Drilling

![Paper](https://img.shields.io/badge/Paper-coming%20soon-b31b1b) [![Project webpage](https://img.shields.io/badge/Project-webpage-00a3a6)](https://yuankjing.github.io/Drill-project-page/) [![Robot videos](https://img.shields.io/badge/Robot-videos-blue)](https://yuankjing.github.io/Drill-project-page/#demos) [![Film](https://img.shields.io/badge/Overview-film-6f42c1)](https://yuankjing.github.io/Drill-project-page/#film)

**🤖 The real-robot code is being organized. Star ⭐ this repo to follow the latest updates!**

</div>

> [Not Every Trial Deserves a Token: Accelerating Robot Agents with Local Drilling](https://yuankjing.github.io/Drill-project-page/) \
> [Junqi Jing](https://yuankjing.github.io/JunqiJing/)<sup>1\*</sup>, [Yuyang Wang](https://scholar.google.com/citations?user=ngpg42wAAAAJ)<sup>2\*</sup>, [Mingyuan Jia](https://benjamin0227.github.io/)<sup>1,3\*</sup>, [Yuxiang Xie](https://openreview.net/profile?id=~Yuxiang_Xie5)<sup>4,1</sup>, [Ruoqu Chen](https://ruoqu.cc/)<sup>3</sup>, [Liangliang](https://openreview.net/profile?id=~Liangliang1)<sup>5</sup>, [Pingyue Sheng](https://scholar.google.com/citations?user=9VMVcJQAAAAJ)<sup>1,3</sup>, [Jiaxin Fang](https://jxfang04.github.io/self-page/)<sup>6,1</sup>, [Xiaoyan Cong](https://oliver-cong02.github.io/)<sup>7</sup>, [Weikang Wan](https://wkwan7.github.io/)<sup>1†</sup>, [Mengdi Xu](https://www.mengdixu.me/)<sup>3†</sup>, [Yuxiang Gao](https://about.yuxiang.io/)<sup>1†</sup> \
> <sup>1</sup>COCOMatrix &nbsp; <sup>2</sup>California Institute of Technology &nbsp; <sup>3</sup>Tsinghua University &nbsp; <sup>4</sup>The Chinese University of Hong Kong, Shenzhen &nbsp; <sup>5</sup>Shanghai Jiao Tong University &nbsp; <sup>6</sup>Fudan University &nbsp; <sup>7</sup>Brown University \
> <sup>\*</sup>Equal contribution &nbsp; <sup>†</sup>Corresponding authors

Drill is a framework for coding agents that learn robot programs by trial and error. When a robot fails late in a task, retesting an edit can mean replaying every earlier step. Drill lets the agent retest only that stage from a saved rest state, and lets the program retry a missed grasp in place without a model call. See the [project page](https://yuankjing.github.io/Drill-project-page/) for the method and demonstrations.

## Method

From one or a few demos, a coding agent writes a program whose stages can each be checked, paused and resumed.

[![Drill learns a task in five steps: learn, check, drill, retry, run](assets/drill-method.webp)](https://yuankjing.github.io/Drill-project-page/#method)

## What is included

This is v1 of the code; we will keep cleaning it up and add the complete simulation and real-robot branches here.

| Part | What it contains | Path |
| --- | --- | --- |
| Drill core | Practice service, stage judge, simulator and program runtime | `harness-src/imprint/newstruct/` |
| Agent interface | Agent skill, command-line tools and launch scripts | `harness-src/imprint/harness/newstruct/` |
| Long-horizon tasks | Hanoi7, Stack6, Stack9, Cook Pack, Microwave Serve, Cook Deliver | `imprint/harness/dexjoco_long/` |
| Official DexJoCo tasks | The 11 tasks of the benchmark | `imprint/harness/dexjoco11/` |

## Usage

Drill runs on Linux with an NVIDIA GPU, on top of [DexJoCo](https://github.com/brave-eai/dexjoco).

```bash
# prepare a workspace for one task
python3 imprint/harness/dexjoco_long/prepare_root.py <root> --task bimanual_hanoi7_wide

# start the agent
bash imprint/harness/dexjoco_long/launch_drill.sh <root> bimanual_hanoi7_wide run
```

The header of each script lists the inputs it needs. A full setup guide will come with the complete code.

## Citation

```bibtex
@misc{jing2026drill,
  title  = {Not Every Trial Deserves a Token: Accelerating Robot Agents with Local Drilling},
  author = {Jing, Junqi and Wang, Yuyang and Jia, Mingyuan and Xie, Yuxiang and Chen, Ruoqu and {Liangliang} and Sheng, Pingyue and Fang, Jiaxin and Cong, Xiaoyan and Wan, Weikang and Xu, Mengdi and Gao, Yuxiang},
  year   = {2026}
}
```

## To do

| Branch | Setting | Contents | Status |
| --- | --- | --- | --- |
| `real/piper` | 🦾&nbsp;Real | Dual-arm Piper: two arms with parallel grippers. The real-robot workflow. | 🚧&nbsp;in&nbsp;progress |
| `real/sharpa` | 🦾&nbsp;Real | Sharpa dexterous hands: the dexterous manipulation workflow, with the agent combined with [DexFly](https://github.com/gcfy63821/dexfly-code). | 🚧&nbsp;in&nbsp;progress |
| `real/astribot` | 🦾&nbsp;Real | Astribot: the workflow for the humanoid robot. | 🚧&nbsp;in&nbsp;progress |

**This is v1. The complete code is being organized and will be released here.**
