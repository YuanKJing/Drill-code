"""Fresh PRIVATE checkout with the tall block task installed; no learner/model call, nothing shared is written.

Same recipe as imprint/analysis/block_stack_pilot_2026-12-04/prepare.py: copy the pinned RAX checkout lineage
without its runtime, give it a private runtime whose Python environments are a read-only symlink, run install.py.
    python -B prepare_checkout.py /private/root [--n N --side S --cap C]   ->   /private/root/{checkout,runtime}
"""
import argparse,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
# Configure via LONG_* (or DRILL_RAX_DEXJOCO / DRILL_DEXJOCO_*) environment variables; see ../dexjoco_long/host_paths.py
SOURCE=Path(os.environ.get('LONG_SOURCE_CHECKOUT') or os.environ.get('DRILL_RAX_DEXJOCO') or (Path.home() / 'rax/rax-dexjoco'))
ENVS=Path(os.environ.get('LONG_ENVS') or os.environ.get('DRILL_DEXJOCO_ENVS') or (SOURCE / 'runtime/envs'))

def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--source',type=Path,default=SOURCE)
    p.add_argument('--n',type=int);p.add_argument('--side',type=float);p.add_argument('--cap',type=int);a=p.parse_args()
    root=a.root.resolve();root.mkdir(parents=True,exist_ok=False)
    ck=root/'checkout';rt=root/'runtime';rt.mkdir()
    shutil.copytree(a.source,ck,symlinks=True,ignore=shutil.ignore_patterns('runtime','.git','__pycache__','*.pyc','learn-with-demo-structure-*'))
    (ck/'runtime').symlink_to(rt);(rt/'envs').symlink_to(ENVS)
    cmd=[sys.executable,'-B',str(Path(__file__).with_name('install.py')),str(ck)]
    for name in ('n','side','cap'):
        if getattr(a,name) is not None:cmd+=['--'+name,str(getattr(a,name))]
    installed=json.loads(subprocess.run(cmd,check=True,capture_output=True,text=True).stdout.splitlines()[-1])
    (rt/'reference-demos/dexjoco'/installed['task']/'experts').mkdir(parents=True)
    sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    record=installed|{'runtime':str(rt),'source':str(a.source),'task_files':{str(f.relative_to(ck)):sha(f) for f in sorted((ck/'services/dexjoco').glob('block_stack_tall*')) if f.is_file()}}
    (root/'PREPARED.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(record,indent=2))

if __name__=='__main__':main()
