"""Select the host environment's bwrap and test the real bundle mount/namespace command.

Run with the RAX host Python and checkout on PYTHONPATH. No robot or learner calls.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace


def select_bwrap():
    bindir = Path(sys.executable).absolute().parent
    candidate = bindir / 'bwrap'
    if not candidate.is_file():
        raise RuntimeError(f'Missing host-environment bwrap: {candidate}')
    os.environ['PATH'] = str(bindir) + os.pathsep + os.environ.get('PATH', '')
    help_text = subprocess.check_output([str(candidate), '--help'], text=True)
    if '--size' not in help_text:
        raise RuntimeError(f'{candidate} does not support scratch-size limits')
    return str(candidate)


def preflight():
    binary = select_bwrap()
    from services.controller.sandbox import BundleSandbox
    with tempfile.TemporaryDirectory(prefix='rax-bundle-preflight-') as temp:
        root = Path(temp)
        layout, bundle, writable = (root / n for n in ('layout', 'bundle', 'writable'))
        for p in (layout / 'code/controller', layout / 'api', layout / 'output', bundle, writable):
            p.mkdir(parents=True, exist_ok=True)
        (layout / 'api/runtime.py').touch()
        sdk = root / 'probe.py'
        sdk.write_text("from pathlib import Path\nPath('output/probe').write_text('ok')\nprint('BUNDLE_SANDBOX_OK')\n")
        sandbox = BundleSandbox(SimpleNamespace(scratch_mb=16, cpus=1))
        command = sandbox.command(bundle, 'rehearsal', 'controller.py', workspace=root / 'workspace',
                                  layout=layout, writable=writable, sdk=sdk)
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        if result.returncode or result.stdout.strip() != 'BUNDLE_SANDBOX_OK' or not (writable / 'probe').is_file():
            raise RuntimeError(f'Bundle sandbox preflight failed: {result.stderr} {result.stdout}')
    print(f'BUNDLE SANDBOX OK: {binary}', flush=True)


if __name__ == '__main__':
    preflight()
