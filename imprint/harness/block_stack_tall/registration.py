"""Private-process registration of the additional environment, no shared source writes."""
from services.dexjoco.block_stack_tall_config import TASK, STEP_CAP, PROMPT

def config():
    return {'env_name':TASK,'prompt':PROMPT,'camera_mapping':{'base':'ego','wrist_left':'wrist_left','wrist_right':'wrist_right'}}

def register_catalog(table):
    table[TASK]=('dual_arm',STEP_CAP)

def register_env():
    from dexjoco.tasks import CONFIG_MAPPING
    if TASK in CONFIG_MAPPING:return
    from services.dexjoco.block_stack_tall_env import BlockStackTallEnv
    from dexjoco.tasks.config import TaskConfigBase
    from dexjoco.tasks.obs_adapters import DexjocoObsAdapter
    from dexjoco.tasks.policy_wrappers import DualArmPolicyWrapper
    class Config(TaskConfigBase):
        def process_demos(self, demo):
            return demo
        def get_environment(self,policy_mode=True,render_mode='rgb_array',randomize=False,**kw):
            env=BlockStackTallEnv(render_mode=render_mode,randomize=False,hz=30,**kw)
            return DexjocoObsAdapter(DualArmPolicyWrapper(env),proprio_keys=['tcp_pose','gripper_pose'])
    CONFIG_MAPPING[TASK]=Config
    from services.dexjoco.objects import POINTS
    from services.dexjoco.block_stack_tall_config import COLORS,N
    POINTS[TASK]={**{'block_'+n:'joint:block_'+n+'_joint' for n,_ in COLORS[:N]},'target':'site:stack_target_site'}

def provision_goal(cache_root,target,context_kind):
    """A rendered goal photograph, explicitly not an expert demonstration/trajectory."""
    import json,shutil
    from pathlib import Path
    if context_kind!='terminal_state':raise ValueError('Custom block task only provides a rendered terminal goal')
    src=Path(cache_root)/TASK/'goal.jpg'
    if not src.is_file():raise ValueError('Render the block task goal image before preparing a workspace')
    target=Path(target);target.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,target/'goal.jpg')
    (target/'manifest.json').write_text(json.dumps({'schema_version':1,'task':TASK,'context_kind':'terminal_state','demonstrator':'none','source':'operator_rendered_completed_state_no_trajectory','camera':'ego','image_count':1,'ordered_images':['goal.jpg'],'demonstrations':[],'contains':['rgb_images'],'expert_demonstrations':0},indent=2)+'\n')
    return {'kind':'terminal_state','image_count':1,'root':'runtime/demonstrations','manifest_path':'runtime/demonstrations/manifest.json'}
