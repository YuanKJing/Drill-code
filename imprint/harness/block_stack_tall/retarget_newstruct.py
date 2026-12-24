"""Operator-only test scaffolding: a PRIVATE copy of the practice harness that serves the tall block task.

imprint/newstruct knows the six-layer task by its literal name (reset, rest test, truth, judge, step cap). This
script copies ``<source>/newstruct``, ``<source>/harness`` and ``<source>/experience`` (a tree that has the six-layer
support, for example ``git archive <commit of branch ywang> imprint/newstruct imprint/harness imprint/experience |
tar -x -C <dir>``) to ``<dest>/imprint``
and rewrites, in the copy only, the six-layer task's name, modules, layer count and cap source to the tall task
installed in ``--checkout``. Each rewrite asserts the number of places it expects. The copy then serves the tall task
INSTEAD of the six-layer one; it exists to run this folder's tests without touching shared code. A launch needs the
task added to newstruct itself (and to the skill builder and launchers), which is not done here.

    python -B retarget_newstruct.py --source /private/src/imprint --checkout /private/checkout --dest /private/retargeted
"""
import argparse,importlib.util,shutil
from pathlib import Path

OLD='bimanual_block_stack6'
# file -> [(old text, new text template, expected count)]; {task} and {n} are filled from the installed configuration
EDITS={
 'caps.py':[('Path(__file__).resolve().parents[1] / "harness/block_stack/task.py"','Path(__import__("os").environ["NEWSTRUCT_RAX"]) / "services/dexjoco/block_stack_tall_config.py"',1)],
 'judge.py':[('return 6 if task == "%s"'%OLD,'return {n} if task == "%s"'%OLD,1)],
 'realmode.py':[('"%s": 6,'%OLD,'"%s": {n},'%OLD,1)],
}
NAME_COUNT={'caps.py':1,'judge.py':7,'sim.py':10,'realmode.py':8,'d3.py':2,'practice.py':1,'bridge/ctx_shim.py':1}
MODULE_COUNT={'sim.py':3,'stack_judge.py':1}

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--checkout',type=Path,required=True);p.add_argument('--dest',type=Path,required=True);a=p.parse_args()
    dest=a.dest.resolve()
    if any((d/'.git').exists() for d in [dest,*dest.parents]):raise SystemExit('Refuse a destination inside a git tree')
    spec=importlib.util.spec_from_file_location('stack_tall_cfg',a.checkout/'services/dexjoco/block_stack_tall_config.py');cfg=importlib.util.module_from_spec(spec);spec.loader.exec_module(cfg)
    texts={}
    for f in sorted((a.source/'newstruct').rglob('*.py')):  # every rewrite is checked before anything is written
        rel=str(f.relative_to(a.source/'newstruct'));s=f.read_text()
        for old,new,count in EDITS.get(rel,[]):
            assert s.count(old)==count,(rel,old,s.count(old));s=s.replace(old,new.format(task=cfg.TASK,n=cfg.N))
        assert s.count(OLD)==NAME_COUNT.get(rel,0),(rel,'task name',s.count(OLD))
        assert s.count('services.dexjoco.block_stack')==MODULE_COUNT.get(rel,0),(rel,'modules',s.count('services.dexjoco.block_stack'))
        texts[rel]=s.replace(OLD,cfg.TASK).replace('services.dexjoco.block_stack','services.dexjoco.block_stack_tall')
    out=dest/'imprint';out.mkdir(parents=True,exist_ok=False)
    for part in ('newstruct','harness','experience'):
        shutil.copytree(a.source/part,out/part,ignore=shutil.ignore_patterns('__pycache__','*.pyc','block_stack','block_stack_tall'))
    for rel,text in texts.items():(out/'newstruct'/rel).write_text(text)
    print({'dest':str(out),'task':cfg.TASK,'N':cfg.N,'task_name_rewrites':sum(NAME_COUNT.values()),'module_rewrites':sum(MODULE_COUNT.values())})

if __name__=='__main__':main()
