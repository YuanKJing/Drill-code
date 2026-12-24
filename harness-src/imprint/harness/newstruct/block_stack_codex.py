"""Official Codex frontend with only the shared no-progress watchdog.

No discovery gate, success threshold, inherited controller or restart loop.
"""
import os
from pathlib import Path
import subprocess
import sys

import codex_official

install = codex_official.install

if __name__ == '__main__':
    import json
    config = Path(sys.argv[sys.argv.index('--config') + 1]).resolve()
    root = config.parent
    assert json.loads(config.read_text())['task'] == 'bimanual_block_stack6'
    with (root/'progress_watchdog.log').open('ab',buffering=0) as log:
        p = subprocess.Popen([sys.executable,str(Path(__file__).with_name('progress_watchdog.py')),
                              str(root),'--seconds','300'],stdin=subprocess.DEVNULL,
                             stdout=log,stderr=log,start_new_session=True,
                             env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
    (root/'progress_watchdog.pid').write_text(str(p.pid)+'\n')
    sys.argv += codex_official.protocol_args(sys.argv)
    codex_official.install()
    from harness.codex_cli.auto_research import main
    main()
