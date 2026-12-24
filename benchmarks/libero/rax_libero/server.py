"""LIBERO simulator process: one episode (runs in LIBERO-PRO's venv; LIBERO_CONFIG_PATH and PYTHONPATH from process.py)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--collection", type=int, choices=(0, 1, 2), required=True)
    parser.add_argument("--episode-timeout-seconds", type=int, default=0)
    parser.add_argument("--depth", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--real-mode", action="store_true")
    return parser.parse_args(argv)


def own_robosuite_log():
    """robosuite opens the fixed file /tmp/robosuite.log when imported; on a shared host it may belong to another user.
    This process's copy goes to its working directory (the run's native_runtime) instead."""
    import logging
    init = logging.FileHandler.__init__

    def opened_here(self, filename, *args, **kwargs):
        if Path(filename).name == "robosuite.log":
            filename = Path.cwd() / "robosuite.log"
        init(self, filename, *args, **kwargs)
    logging.FileHandler.__init__ = opened_here


def main(argv=None):
    args = parse_args(argv)
    own_robosuite_log()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    from services.libero.tasks import ROOT
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from services.libero.session import LiberoSession
    from services.simulator.rpc import serve
    session = LiberoSession(output, args.task, args.collection, include_depth=args.depth, real_mode=args.real_mode)
    print(json.dumps({"event": "environment_loaded", "task": args.task, "collection": args.collection}), flush=True)
    try:
        serve(session, args.port, episode_timeout_seconds=args.episode_timeout_seconds)
    finally:
        try:
            if session.episode_id is not None and session.video is not None:
                session.finish(session.finish_reason or "process_exit")
        finally:
            session.close()


if __name__ == "__main__":
    main()
