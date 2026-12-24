"""RAX entry point (fixed). All behaviour lives in the five S1 parts; see runtime.py."""
from pathlib import Path
import importlib.util

_spec = importlib.util.spec_from_file_location('s1_runtime', Path(__file__).resolve().parent / 'runtime.py')
_runtime = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_runtime)


def main(ctx):
    return _runtime.run(ctx)
