"""The table of the EXTENDED LONG-HORIZON suite: six custom tasks, one entry each. Operator-only; plain Python (no
numpy), so prepare_root.py, the launchers and the tests can all load it.

Every task keeps its own environment, registration and retarget code where it exists (``../cook_pack``,
``../hanoi_long``, ``../microwave_serve``, block_stack on branch ywang, ``../block_stack_tall``); this table says how
the common scripts of this directory reach it:

- ``goals``: the ordered sub-goals as the Drill skill's judge counts them (the words the learner reads are the
  task's own TASK.md and skill texts; this list is the operator's);
- ``top``: the largest k for which the operator can arrange the scene after k sub-goals (``stage --after k``, ``sweep``);
- ``key``: the word a program's rest boundary declares its count with (``after_stages`` / ``after_layers`` / ``after_move``);
- ``experts_mounted``: how many expert episodes RAX mounts at ``runtime/experts`` in the DRILL launch (the private
  harness copy's launcher decides; recorded here to be checked); ``skill_demos``: demonstration copies inside the
  Drill skill; ``rax_experts``: ``--expert-demonstrations`` of the native RAX launch (the same episodes);
- ``goal``: 'rendered' (one operator-rendered image of the completed task, ``goal.jpg`` in the task's demo folder)
  or 'experts' (RAX's terminal_state context: the last keyframe of each expert);
- ``installed``: a file of the private checkout that exists only when the task is installed there.
"""

def _deliver_cap():
    """The cap of the new task is one line of its own configuration (cook_deliver/task.py)."""
    import re
    from pathlib import Path
    return int(re.search(r'(?m)^STEP_CAP = (\d+)', (Path(__file__).resolve().parent / 'cook_deliver/task.py').read_text()).group(1))


DELIVER_CAP = _deliver_cap()
TASKS = {
    'bimanual_cook_pack': dict(
        cap=2600, key='after_stages', top=5,
        goals=('door open', 'hot dog inside the microwave', 'door closed with the hot dog inside', 'START pressed (cooked)',
               'boxed food inside the basket, released', 'basket lifted by its handle with the boxed food inside'),
        experts_mounted=3, skill_demos=0, rax_experts=3, goal='rendered',
        installed='services/dexjoco/cook_pack_env.py',
        truth_words=('pack_progress', 'hot_dog_free', 'bucket_joint_0', 'boxed_food_0', 'stage_flags', 'cook_pack_env', '_basket_bottom'),
        code='../cook_pack (task, env, registration, retarget), ../stage_arrange (arranged scenes, FAST texts)'),
    'bimanual_hanoi7_wide': dict(
        cap=7350, key='after_move', top=6,
        goals=('small disk from the left peg to the right peg', 'medium disk from the left peg to the middle peg',
               'small disk from the right peg onto the medium disk', 'large disk from the left peg to the right peg',
               'small disk from the middle peg to the left peg', 'medium disk from the middle peg onto the large disk',
               'small disk from the left peg onto the medium disk: all three on the right peg (the official success)'),
        experts_mounted=0, skill_demos=3, rax_experts=3, goal='experts',
        installed='services/dexjoco/task_rules/bimanual_hanoi7_wide.md',
        truth_words=('hanoi_base', '_reconstruct_tower_state', 'tower_state', '_disk_qpos', 'disk_positions'),
        code='../hanoi_long/apply_hanoi_long.sh + ../hanoi_wide/wide_layouts.py (task), the base harness (judge, scenes), '
             '../stage_arrange (arranged scenes after 1..6 moves), long_patch.py (FAST scene sentence, after_move)'),
    'bimanual_block_stack6': dict(
        cap=11000, key='after_layers', top=5,
        goals=('red cube in the marked target area', 'orange cube on it', 'yellow cube on it', 'green cube on it', 'blue cube on it',
               'purple cube on top: the tower stands, hands clear, everything still (the task\'s success)'),
        experts_mounted=0, skill_demos=0, rax_experts=0, goal='rendered',
        installed='services/dexjoco/block_stack_env.py',
        truth_words=('_block_qpos', 'stack_target', '_stack_rng', 'block_stack_env', '_compute_success_metrics'),
        code='block_stack (branch ywang: task, generated env, registration), the base harness (stack_judge, scenes), '
             '../stage_arrange (stage --after, sweep, FAST texts), long_patch.py + makers/block_stack.py (arranged scenes after 1..5 layers)'),
    'bimanual_block_stack9': dict(
        cap=16500, key='after_layers', top=8,
        goals=('red cube in the marked target area', 'orange cube on it', 'yellow cube on it', 'green cube on it', 'blue cube on it',
               'purple cube on it', 'pink cube on it', 'cyan cube on it',
               'brown cube on top: the tower stands, hands clear, everything still (the task\'s success)'),
        experts_mounted=0, skill_demos=0, rax_experts=0, goal='rendered',
        installed='services/dexjoco/block_stack_tall_env.py',
        truth_words=('_block_qpos', 'stack_target', '_stack_rng', 'block_stack_tall_env', '_compute_success_metrics'),
        code='../block_stack_tall (task, generated env, registration, retarget of the newstruct package), stack9_launch_path.py '
             '(skill builder and launcher), ../stage_arrange, long_patch.py + makers/block_stack.py (arranged scenes after 1..8 layers)'),
    'bimanual_microwave_serve': dict(
        cap=5700, key='after_stages', top=7,
        goals=('door open', 'food inside the microwave', 'door closed with the food inside', 'START pressed (cooked)',
               'door open again', 'food out of the microwave', 'food resting on the serving mark, released',
               'door closed again, hands clear (the task\'s success)'),
        experts_mounted=3, skill_demos=0, rax_experts=3, goal='rendered',
        installed='services/dexjoco/microwave_serve_env.py',
        truth_words=('serve_progress', 'hot_dog_free', 'serve_mark_site', 'microwave_serve_env', '_serve_cooked', 'stage_flags'),
        code='../microwave_serve (task, env, registration, retarget of the newstruct package), serve_launch_path.py (skill builder and '
             'launcher, derived from ../cook_pack\'s table), ../stage_arrange, long_patch.py + makers/microwave_serve.py (arranged scenes after 1..7)'),
    'bimanual_cook_deliver': dict(
        cap=DELIVER_CAP, key='after_stages', top=7,
        goals=('door open', 'hot dog inside the microwave', 'door closed with the hot dog inside', 'START pressed (cooked)',
               'door open again', 'hot dog out of the microwave', 'hot dog inside the basket, released',
               'basket lifted by its handle with the hot dog inside (the task\'s success)'),
        experts_mounted=3, skill_demos=0, rax_experts=3, goal='rendered',
        installed='services/dexjoco/cook_deliver_env.py',
        truth_words=('deliver_progress', 'hot_dog_free', 'bucket_joint_0', 'stage_flags', 'cook_deliver_env', '_basket_bottom'),
        code='cook_deliver/ (task, scene, env, registration, install, judge, retarget: each derived from ../cook_pack\'s), '
             '../stage_arrange, long_patch.py + makers/cook_deliver.py (arranged scenes after 1..7)'),
}
NAMES = tuple(TASKS)


def spec(task):
    if task not in TASKS:
        raise SystemExit(f'task: one of {", ".join(NAMES)}')
    return TASKS[task]
