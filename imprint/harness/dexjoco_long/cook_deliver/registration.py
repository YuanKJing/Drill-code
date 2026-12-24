"""Private-process registration of the additional environment, no shared source writes.

Installed by install.py as ``services/dexjoco/cook_deliver.py`` of a private RAX checkout.
(../../cook_pack/registration.py with this task's names; the goal report has no boxed food.)
"""
from services.dexjoco.cook_deliver_config import DEMO_NOTE, OFFICIAL_TASK, PROMPT, STEP_CAP, TASK


def config():
    """What the official configs/rand_obj/bimanual_microwave_cook.yaml holds, with this task's name and prompt."""
    return {'env_name': TASK, 'prompt': PROMPT, 'robot_type': 'dual_arm',
            'camera_mapping': {'base': 'ego', 'wrist_left': 'wrist_left', 'wrist_right': 'wrist_right'}}


def register_catalog(table):
    table[TASK] = ('dual_arm', STEP_CAP)


def register_env():
    from dexjoco.tasks import CONFIG_MAPPING
    if TASK in CONFIG_MAPPING:
        return
    from dexjoco.tasks.config import TaskConfigBase
    from dexjoco.tasks.obs_adapters import DexjocoObsAdapter
    from dexjoco.tasks.policy_wrappers import DualArmPolicyWrapper
    from services.dexjoco.cook_deliver_env import CookDeliverEnv
    official = CONFIG_MAPPING[OFFICIAL_TASK]

    class Config(TaskConfigBase):
        proprio_keys = list(official.proprio_keys)  # the official state vector, privileged tail included

        def process_demos(self, demo):
            return demo

        def get_environment(self, policy_mode=True, render_mode='rgb_array', randomize=False, **kw):
            # As the official config in policy mode (the harness never uses teleoperation).
            env = CookDeliverEnv(render_mode=render_mode, randomize=randomize, hz=30, **kw)
            return DexjocoObsAdapter(DualArmPolicyWrapper(env), proprio_keys=self.proprio_keys)

    CONFIG_MAPPING[TASK] = Config
    # Operator-side goal reports (services/dexjoco/objects.py): the official task's measurements plus the basket.
    from services.dexjoco.objects import POINTS, TAIL
    TAIL[TASK] = TAIL[OFFICIAL_TASK]
    POINTS[TASK] = {**POINTS[OFFICIAL_TASK], 'basket': 'body:bucket',
                    'basket handle hinge': 'hinge:bucket_joint_0', 'table top': 'site:table_top'}


def task_lines(lines):
    """TASK.md lines of this task: the one sentence about the demonstrations, after the instruction."""
    lines = list(lines)
    at = next(i for i, line in enumerate(lines) if line.startswith('**Instruction:**'))
    return lines[:at + 1] + ['', '**Demonstrations:** ' + DEMO_NOTE] + lines[at + 1:]


def provision_goal(cache_root, target, context_kind):
    """A rendered photograph of the completed task from the task's ego camera (not an expert frame: the experts stop
    after START and were recorded from the official camera position)."""
    import json
    import shutil
    from pathlib import Path
    if context_kind != 'terminal_state':
        raise ValueError('bimanual_cook_deliver provides one rendered terminal goal image (terminal_state) only')
    src = Path(cache_root) / TASK / 'goal.jpg'
    if not src.is_file():
        raise ValueError('Render the cook-and-deliver goal image before preparing a workspace')
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, target / 'goal.jpg')
    (target / 'manifest.json').write_text(json.dumps({
        'schema_version': 1, 'task': TASK, 'context_kind': 'terminal_state', 'demonstrator': 'none',
        'source': 'operator_rendered_completed_state_no_trajectory', 'camera': 'ego', 'image_count': 1,
        'ordered_images': ['goal.jpg'], 'demonstrations': [], 'contains': ['rgb_images'],
        'expert_demonstrations_note': DEMO_NOTE}, indent=2) + '\n')
    return {'kind': 'terminal_state', 'image_count': 1, 'root': 'runtime/demonstrations',
            'manifest_path': 'runtime/demonstrations/manifest.json'}
