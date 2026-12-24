"""LIBERO-PRO (LIBERO-10 tasks; one 7-joint arm with a parallel-jaw gripper) hooks for the shared harness (jmy,
2026-12-10); see services/benchmarks.py. Import-light: the host never imports mujoco or robosuite."""
from pathlib import Path


def tool_definitions():
    from services.libero.tools import tool_definitions
    return tool_definitions()


def backend(config):
    from services.libero.backend import LiberoBackend
    return LiberoBackend(config)


def task_names():
    from services.libero.tasks import task_names
    return task_names()


def task_timeouts(task):
    from services.libero.tasks import EPISODE_SECONDS, task_info
    task_info(task)
    return {"episode_seconds": EPISODE_SECONDS, "startup_seconds": 300}


def validate_config(config):
    from services.libero.tasks import EXPLORATION_COLLECTION, FORMAL_COLLECTION, task_info
    task_info(config.task)
    if (config.eval_seed, config.formal_collection) != (EXPLORATION_COLLECTION, FORMAL_COLLECTION):
        raise ValueError('LIBERO explores collection 0 and evaluates the held-out formal layouts (collection 1)')
    if config.task_rules not in ('public',):
        raise ValueError('LIBERO task_rules must be public')


def validate_settings(values):
    from services.libero.tasks import FORMAL_LAYOUTS
    if values['formal_seed'] + values['formal_episodes'] > FORMAL_LAYOUTS:
        raise ValueError(f'LIBERO has {FORMAL_LAYOUTS} formal layouts per task')


def validate_layouts(config):
    from services.libero.tasks import check_collection
    for seed in range(config.formal_seed, config.formal_seed + config.formal_episodes):
        check_collection(config.formal_collection, seed)
    for seed in config.exploration_seeds:
        check_collection(config.eval_seed, seed)


def exploration_seeds(task, collection, start, episodes, **_):
    return tuple(range(start, start + episodes))


def task_context(config, demonstration, *, live_formal):
    from services.libero import tasks as TK
    real, info, budget = TK.real_mode(), TK.task_info(config.task), TK.practice_budget()
    lines = [f"# Task: {config.task}", "", f"**Instruction:** {info['prompt']}", "",
             "## Episode", "",
             "- Robot: one 7-joint arm with a parallel-jaw gripper, at a table; an operational-space controller moves "
             "the gripper to the pose of each row.",
             f"- Camera: {', '.join(f'`{c}`' for c in TK.CAMERAS)} (RGB-D, {TK.IMAGE_SIZE}x{TK.IMAGE_SIZE}, fixed, in "
             "front of the robot looking down at the table). There is no wrist camera.",
             f"- Step limit: {TK.step_limit(config.task)} steps; one step is one row of `libero_step`, i.e. one motion "
             f"of the gripper to the row's pose, run until it converges (at most {TK.ROW_MAX_CONTROL_STEPS * TK.CONTROL_SECONDS:g} s). "
             "The episode ends there" + ("." if real else " or on success."),
             "- The placement of the objects and of the furniture (by a few centimetres) changes between layouts; the "
             "scene's appearance and lighting do not."]
    if not live_formal:
        lines.append(f"- Wall-clock limit per episode: about {TK.EPISODE_SECONDS // 60} minutes, including startup.")
    if budget and not live_formal:
        lines.append(f"- Rollout budget for exploration: {budget['units']} units. One unit is {budget['rows_per_unit']} "
                     "executed rows, about one whole run of the program you carried; a segment trial costs only the rows "
                     "it runs. Operator restores and judgements (`libero_rest`) are recorded as time, not budgeted. "
                     "`libero_status` shows what is used; when it is used up, robot actions are refused and you submit.")
    if live_formal:
        lines.append("- This layout is new to you; there is no reset.")
    elif not config.agent_formal:
        lines.append(f"- Exploration episodes use their own layouts; formal episodes are {TK.FORMAL_LAYOUTS} held-out "
                     "layouts, which exploration never uses.")
    lines += ["", "## Success", "",
              f"- Success: {TK.SUCCESS[config.task]} " + (
                  "In exploration episodes and rehearsals nothing reports success while the episode runs, and success "
                  "does not end it: the episode ends at the step limit or when you finish or evaluate it, and only then "
                  "gets one label, success or failure, judged from the final scene (as an operator would). Formal "
                  "episodes end at the first moment it holds." if real else
                  "The harness checks it after every control step; the episode ends at the first moment it holds."),
              "- An episode succeeds or fails. There is no partial credit: an episode that ends without the success "
              "condition, hits the step limit or errors does not succeed.", ""]
    return "\n".join(lines)


def refresh_workspace(config, workspace):
    return None


def reference_mounts(config):
    if not config.expert_demonstrations:
        return []
    from services.libero.demonstrations import expert_root
    return [(expert_root(config.task), '/workspace/runtime/experts')]


def fetch_demonstration(demos_root, task, kind):
    if kind != 'none':
        from services.libero.demonstrations import cached_experts
        cached_experts(Path(demos_root) / 'libero', task)


def provision_demonstration(config, target, demos_root):
    from services.libero.demonstrations import provision_trial_demonstration
    return provision_trial_demonstration(cache_root=Path(demos_root) / 'libero', target=target,
                                         task=config.task, context_kind=config.demonstration_context)


def episode_reviewer(root):
    return None


def review_analysis():
    return None


def task_robot(task):
    return {}


def unscoped_call(name, arguments):
    from services.libero.tools import ROTATION_MATH, rotation_math
    if name != ROTATION_MATH:
        raise ValueError(f'{name!r} is not a LIBERO unscoped tool')
    return rotation_math(arguments)
