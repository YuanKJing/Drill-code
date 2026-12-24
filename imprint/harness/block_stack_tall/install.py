"""Generate the additive tall block task into a PRIVATE RAX checkout; shared DexJoCo remains read-only.

Parameterized copy of ../block_stack/install.py. Module names and patch markers are distinct
(block_stack_tall*, BLOCK_STACK_TALL), so the six-layer task may be installed in the same checkout.
--n/--side/--cap write a feasibility variant: the three lines N, SIDE, STEP_CAP of the installed
configuration are replaced; without them the installed configuration is task.py byte for byte.
"""
import argparse,ast,json,re,shutil,textwrap,xml.etree.ElementTree as ET
from pathlib import Path
HERE=Path(__file__).resolve().parent

def config_text(n=None,side=None,cap=None):
    text=(HERE/'task.py').read_text()
    for name,value in (('N',n),('SIDE',side),('STEP_CAP',cap)):
        if value is None:continue
        text,count=re.subn(r'(?m)^%s = .*$'%name,'%s = %r  # feasibility variant (install.py override)'%(name,value),text)
        assert count==1,name
    return text

def generate(ck,source,n=None,side=None,cap=None):
    dest=ck/'services/dexjoco';dest.mkdir(parents=True,exist_ok=True)
    (dest/'block_stack_tall_config.py').write_text(config_text(n,side,cap))
    import importlib.util
    spec=importlib.util.spec_from_file_location('stack_tall_cfg',dest/'block_stack_tall_config.py');cfg=importlib.util.module_from_spec(spec);spec.loader.exec_module(cfg)
    xmlroot=source/'dexjoco/dexjoco/sim/envs/xmls'
    root=ET.parse(xmlroot/'arena_arm_hand_bimanual_hanoi.xml').getroot()
    for inc in list(root.findall('include')):
        if inc.attrib['file'].startswith('hanoi'):root.remove(inc)
        else:inc.set('file',str(xmlroot/inc.attrib['file']))
    for el in root.iter():
        if 'file' in el.attrib and el.tag!='include':el.set('file',str((xmlroot/el.attrib['file']).resolve()))
    root.remove(root.find('sensor'))
    world=root.find('worldbody')
    target=ET.SubElement(world,'body',name='stack_target',pos='-.18 0 .92')
    ET.SubElement(target,'site',name='stack_target_site',type='box',size='.04 .04 .0002',rgba='.1 .1 .1 .8')
    for name,rgba in cfg.COLORS[:cfg.N]:
        b=ET.SubElement(world,'body',name='block_'+name,pos='0 0 1')
        ET.SubElement(b,'freejoint',name='block_'+name+'_joint')
        ET.SubElement(b,'geom',name='block_'+name+'_geom',type='box',size=' '.join([str(cfg.SIDE/2)]*3),mass=str(cfg.MASS),rgba=' '.join(map(str,rgba)),friction=' '.join(map(str,cfg.FRICTION)),condim='4')
    ET.ElementTree(root).write(dest/'block_stack_tall_scene.xml')
    base=source/'dexjoco/dexjoco/sim/envs/panda_bimanual_hanoi_env.py';text=base.read_text();tree=ast.parse(text)
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef));wanted=['__init__','_get_cam_id_by_name','_prime_rgb_array_renderer','step','render','_compute_observation','get_end_effector_pose_matrix']
    methods=[]
    for node in cls.body:
        if not isinstance(node,ast.FunctionDef) or node.name not in wanted:continue
        t=ast.get_source_segment(text,node)
        if node.name=='__init__':
            begin=t.index('        # Scene objects');end=t.index('        self._table_body_id',begin)
            setup='''        self._stack_rng = np.random.default_rng(seed)
        self._block_names = ['block_'+n for n,_ in COLORS[:N]]
        self._block_qpos = {n:int(self._model.joint(n+'_joint').qposadr[0]) for n in self._block_names}
        self._block_qvel = {n:int(self._model.joint(n+'_joint').dofadr[0]) for n in self._block_names}
        self._block_body_ids = {self._model.body(n).id for n in self._block_names}
        self._hand_body_ids = set()
        for side in ('right','left'):
            root = self._model.body('allegro_palm_'+side).id
            for i in range(self._model.nbody):
                ancestor = i
                while ancestor and ancestor != root:
                    ancestor = int(self._model.body_parentid[ancestor])
                if ancestor == root:
                    self._hand_body_ids.add(i)
'''
            t=t[:begin]+setup+t[end:]
            begin=t.index('        self._base_upper_geom_id');end=t.index('        self._front_camera_id',begin);t=t[:begin]+t[end:]
            t=t.replace('self.randomize = randomize','self.randomize = False').replace('self._randomize_dynamics = randomize_dynamics','self._randomize_dynamics = False')
        t=t.replace('if self.env_step >= 1500:', 'if self.env_step >= STEP_CAP:')
        t=t.replace('"hanoi_base_ori_pos": self.base_ori_pos,','"hanoi_base_ori_pos": np.zeros(3),')
        methods.append(textwrap.indent(textwrap.dedent(t),'    '))
    custom=ast.parse((HERE/'env_methods.py').read_text())
    methods += [textwrap.indent(ast.get_source_segment((HERE/'env_methods.py').read_text(),n),'    ') for n in custom.body if isinstance(n,ast.FunctionDef)]
    header=text[:text.index('_HANOI_BASE_SAMPLING_BOUNDS')]
    header=header.replace('from ..','from dexjoco.sim.').replace('_HERE = Path(__file__).parent',f'_HERE = Path({str(base.parent)!r})').replace('_XML_PATH = _HERE / "xmls" / "arena_arm_hand_bimanual_hanoi.xml"','_XML_PATH = Path(__file__).with_name("block_stack_tall_scene.xml")')
    header+='\nfrom services.dexjoco.block_stack_tall_config import *\n_N_ALLEGRO=16\n'
    (dest/'block_stack_tall_env.py').write_text(header+'\nclass BlockStackTallEnv(MujocoGymEnv):\n'+ '\n\n'.join(methods)+'\n')
    shutil.copy2(HERE/'registration.py',dest/'block_stack_tall.py')
    def patch(rel,old,new,marker):
        p=ck/rel;s=p.read_text()
        if marker in s:return
        assert s.count(old)==1,(rel,old);p.write_text(s.replace(old,new))
    patch('services/dexjoco/tasks.py','def task_names():','def task_names():\n    from services.dexjoco.block_stack_tall import register_catalog as register_tall_catalog  # BLOCK_STACK_TALL catalog\n    register_tall_catalog(OFFICIAL_TASKS)', 'BLOCK_STACK_TALL catalog')
    patch('services/dexjoco/tasks.py','    name, regime = official_task(task)\n    robot_type, cap', '    from services.dexjoco.block_stack_tall import register_catalog as register_tall_catalog  # BLOCK_STACK_TALL info\n    register_tall_catalog(OFFICIAL_TASKS)\n    name, regime = official_task(task)\n    robot_type, cap','BLOCK_STACK_TALL info')
    patch('services/dexjoco/tasks.py','    import yaml\n','    import yaml\n    from services.dexjoco.block_stack_tall import config as stack_tall_config  # BLOCK_STACK_TALL config\n    if task == stack_tall_config()["env_name"]:\n        return stack_tall_config()\n','BLOCK_STACK_TALL config')
    patch('services/dexjoco/tasks.py','    if task in OFFICIAL_TASKS:', '    from services.dexjoco.block_stack_tall import register_catalog as register_tall_catalog  # BLOCK_STACK_TALL resolve\n    register_tall_catalog(OFFICIAL_TASKS)\n    if task in OFFICIAL_TASKS:','BLOCK_STACK_TALL resolve')
    for rel,anchor,indent in [('services/dexjoco/session.py','        from dexjoco_openpi_client.dexjoco_openpi_env import DexJoCoOpenPIEnv','        '),('services/dexjoco/checks.py','    from dexjoco_openpi_client.dexjoco_openpi_env import DexJoCoOpenPIEnv','    ')]:
        patch(rel,anchor,indent+'from services.dexjoco.block_stack_tall import register_env as register_tall_env  # BLOCK_STACK_TALL env\n'+indent+'register_tall_env()\n'+anchor,'BLOCK_STACK_TALL env')
    patch('services/dexjoco/demonstrations.py','    demos = [keyframes(demo) for demo in cached_experts(cache_root, task)] if context_kind != "none" else []',
          '    from services.dexjoco.block_stack_tall import TASK as TALL_TASK, provision_goal as provision_tall_goal  # BLOCK_STACK_TALL goal\n'
          '    if task == TALL_TASK and context_kind != "none":\n'
          '        return provision_tall_goal(cache_root,target,context_kind)\n'
          '    demos = [keyframes(demo) for demo in cached_experts(cache_root, task)] if context_kind != "none" else []','BLOCK_STACK_TALL goal')
    patch('services/dexjoco/benchmark.py', 'def fetch_demonstration(demos_root, task, kind):',
          'def fetch_demonstration(demos_root, task, kind):\n'
          '    from services.dexjoco.block_stack_tall import TASK as TALL_TASK  # BLOCK_STACK_TALL fetch\n'
          '    if task == TALL_TASK:\n'
          '        if kind != "none" and not (Path(demos_root)/"dexjoco"/TALL_TASK/"goal.jpg").is_file():\n'
          '            raise ValueError("Missing rendered tall block-task goal")\n'
          '        return', 'BLOCK_STACK_TALL fetch')
    patch('services/workspace/recipes.py', 'def _imprint_task_marker(setup, name):',
          'def _imprint_task_marker(setup, name):\n'
          '    from services.dexjoco.block_stack_tall import TASK as TALL_TASK  # BLOCK_STACK_TALL marker\n'
          '    if setup.task == TALL_TASK:\n'
          '        from services.dexjoco.demonstrations import demos_root\n'
          '        return (demos_root()/TALL_TASK/name).is_file()', 'BLOCK_STACK_TALL marker')
    patch('services/dexjoco/task_rules.py', '    return "\\n".join(lines)',
          '    from services.dexjoco.block_stack_tall import TASK as TALL_TASK  # BLOCK_STACK_TALL public wording\n'
          '    if task == TALL_TASK:\n'
          '        lines = [line.replace("official evaluation", "custom held-out") for line in lines]\n'
          '    return "\\n".join(lines)', 'BLOCK_STACK_TALL public wording')
    print(json.dumps({'checkout':str(ck),'task':cfg.TASK,'N':cfg.N,'side':cfg.SIDE,'mass':cfg.MASS,'cap':cfg.STEP_CAP}))

if __name__=='__main__':
    import os
    p=argparse.ArgumentParser();p.add_argument('checkout',type=Path);p.add_argument('--source',type=Path,default=Path(os.environ.get('LONG_DEXJOCO_SRC') or os.environ.get('DRILL_DEXJOCO_SRC') or (Path.home() / 'rax/DexJoCo')))
    p.add_argument('--n',type=int);p.add_argument('--side',type=float);p.add_argument('--cap',type=int);a=p.parse_args()
    shared=Path(os.environ.get('DRILL_RAX_DEXJOCO') or (Path.home() / 'rax/rax-dexjoco')).resolve()
    if a.checkout.resolve()==shared or (a.checkout / '.git').exists():raise SystemExit('Refuse shared checkout or git working tree')
    generate(a.checkout.resolve(),a.source.resolve(),a.n,a.side,a.cap)
