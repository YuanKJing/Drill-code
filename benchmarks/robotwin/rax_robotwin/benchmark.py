"""RoboTwin 2.0 (aloha-agilex, two arms with parallel grippers; clean and randomized task variants) hooks for the
shared harness (jmy, 2026-11-15); see services/benchmarks.py. Import-light: the host never imports sapien."""
from pathlib import Path


def tool_definitions():
    from services.robotwin.tools import tool_definitions
    return tool_definitions()


def backend(config):
    from services.robotwin.backend import RobotwinBackend
    return RobotwinBackend(config)


def task_names():
    from services.robotwin.tasks import task_names
    return task_names()


def task_timeouts(task):
    from services.robotwin.tasks import EPISODE_SECONDS, task_info
    task_info(task)
    return {"episode_seconds": EPISODE_SECONDS, "startup_seconds": 300}


def validate_config(config):
    from services.robotwin.tasks import EXPLORATION_COLLECTION, FORMAL_COLLECTION, task_info
    task_info(config.task)
    if (config.eval_seed, config.formal_collection) != (EXPLORATION_COLLECTION, FORMAL_COLLECTION):
        raise ValueError('RoboTwin explores collection 0 and evaluates the held-out formal layouts (collection 1)')
    if config.task_rules not in ('public',):
        raise ValueError('RoboTwin task_rules must be public')


def validate_settings(values):
    from services.robotwin.tasks import FORMAL_LAYOUTS
    if values['formal_seed'] + values['formal_episodes'] > FORMAL_LAYOUTS:
        raise ValueError(f'RoboTwin has {FORMAL_LAYOUTS} formal layouts per task')


def validate_layouts(config):
    from services.robotwin.tasks import check_collection
    for seed in range(config.formal_seed, config.formal_seed + config.formal_episodes):
        check_collection(config.formal_collection, seed)
    for seed in config.exploration_seeds:
        check_collection(config.eval_seed, seed)


def exploration_seeds(task, collection, start, episodes, **_):
    return tuple(range(start, start + episodes))


def task_context(config, demonstration, *, live_formal):
    from services.robotwin.tasks import CAMERAS, EPISODE_SECONDS, FORMAL_LAYOUTS, SUCCESS, task_info, step_limit, real_mode
    real = real_mode()
    info = task_info(config.task)
    randomized = info['config'] == 'demo_randomized'
    lines = [f"# Task: {config.task}", "", f"**Instruction:** {info['prompt']}", "",
             "Each episode also states its own instruction (`robotwin_status` / `robotwin_observe`), naming the "
             "objects of that layout.", "",
             "## Episode", "",
             "- Robot: two 6-joint arms with parallel-jaw grippers, facing a table.",
             f"- Cameras: {', '.join(f'`{c}`' for c in CAMERAS)} (RGB-D; a head camera and a front camera, fixed, and one on each wrist).",
             f"- Step limit: {step_limit(info['name'])} steps; one step is one row of `robotwin_step`, i.e. one planned "
             "motion of both arms. The episode ends there" + ("." if real else " or on success."),
             "- Object placement changes between layouts." + (
                 " The scene is randomized: other objects clutter the table, and the background, lighting and table "
                 "height change between layouts." if randomized else " The table is clean and the lighting fixed.")]
    if not live_formal:
        lines.append(f"- Wall-clock limit per episode: about {EPISODE_SECONDS // 60} minutes, including startup.")
    budget = __import__('services.robotwin.tasks', fromlist=['practice_budget']).practice_budget()
    if budget and not live_formal:
        lines.append(f"- Rollout budget for exploration: {budget['units']} units. One unit is {budget['rows_per_unit']} "
                     "executed rows, about one whole run of the program you carried; a segment trial costs only the rows "
                     "it runs. Operator restores and judgements (`robotwin_rest`) are recorded as time, not budgeted. "
                     "`robotwin_status` shows what is used; when it is used up, robot actions are refused and you submit.")
    if live_formal:
        lines.append("- This layout is new to you; there is no reset.")
    elif not config.agent_formal:
        lines.append(f"- Exploration episodes use their own layouts; formal episodes are {FORMAL_LAYOUTS} held-out "
                     "layouts, which exploration never uses.")
    lines += ["", "## Success", "",
              f"- Success: {SUCCESS[info['name']]} " + (
                  "In exploration episodes and rehearsals nothing reports success while the episode runs, and success "
                  "does not end it: the episode ends at the step limit or when you finish or evaluate it, and only then "
                  "gets one label, success or failure, judged from the final scene (as an operator would). Formal "
                  "episodes end at the first moment it holds." if real else
                  "The harness checks it during every motion; the episode ends at the first moment it holds."),
              "- An episode succeeds or fails. There is no partial credit: an episode that ends without the success "
              "condition, hits the step limit or errors does not succeed.", ""]
    return "\n".join(lines)


def refresh_workspace(config, workspace):
    return None


def reference_mounts(config):
    if not config.expert_demonstrations:
        return []
    from services.robotwin.demonstrations import expert_root
    return [(expert_root(config.task), '/workspace/runtime/experts')]


def fetch_demonstration(demos_root, task, kind):
    if kind != 'none':
        from services.robotwin.demonstrations import cached_experts
        cached_experts(Path(demos_root) / 'robotwin', task)


def provision_demonstration(config, target, demos_root):
    from services.robotwin.demonstrations import provision_trial_demonstration
    return provision_trial_demonstration(cache_root=Path(demos_root) / 'robotwin', target=target,
                                         task=config.task, context_kind=config.demonstration_context)


def episode_reviewer(root):
    return None


def review_analysis():
    return None


def task_robot(task):
    return {}


def unscoped_call(name, arguments):
    from services.robotwin.tools import ROTATION_MATH, rotation_math
    if name != ROTATION_MATH:
        raise ValueError(f'{name!r} is not a RoboTwin unscoped tool')
    return rotation_math(arguments)
