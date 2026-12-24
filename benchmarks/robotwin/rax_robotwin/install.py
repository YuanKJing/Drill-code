"""Install the 'robotwin' backend into a RAX checkout copy (never the shared source):
services/robotwin/*, the registry entry in services/benchmarks.py, and agent_skills/{control/robotwin,
perception/depth-robotwin}.   python3 install.py <rax copy>"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODULES = ('tasks.py', 'session.py', 'tools.py', 'process.py', 'server.py', 'backend.py', 'benchmark.py',
           'demonstrations.py', 'analyst.py')


def install(rax, real_mode=False, practice=None):
    rax = Path(rax)
    assert (rax / 'services/benchmarks.py').is_file(), rax
    target = rax / 'services/robotwin'
    target.mkdir(exist_ok=True)
    (target / '__init__.py').write_text('')
    for name in MODULES:
        shutil.copy2(HERE / name, target / name)
    if real_mode:  # jmy 2026-11-21: one end-of-episode label; the frontend's evaluate tool says so
        (target / 'protocol.json').write_text(json.dumps({'real_mode': True, **(practice or {})}) + '\n')
        front = rax / 'services/controller/frontend.py'; text = front.read_text()
        old = "'Check the current exploration episode against the task; a success confirms manual success.'"
        new = ("'End the current exploration episode now and get its one success/failure label, judged from the final "
               "scene; nothing else reports success, and the episode takes no further actions.'")
        assert text.count(old) == 1
        front.write_text(text.replace(old, new))
    sys.path.insert(0, str(HERE))
    import registry_entry as R
    path = rax / 'services/benchmarks.py'; text = path.read_text()
    if "BENCHMARKS['robotwin']" not in text:
        assert text.count(R.ANCHOR) == 1
        path.write_text(text.replace(R.ANCHOR, R.ENTRY + R.ANCHOR))
    for sub in ('control/robotwin', 'perception/depth-robotwin'):
        dst = rax / 'agent_skills' / sub
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(HERE / 'agent_skills' / sub, dst)
    return target


if __name__ == '__main__':
    print(install(sys.argv[1], real_mode='--real-mode' in sys.argv[2:]))
