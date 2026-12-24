"""RoboTwin simulator process: one episode (runs only in runtime/envs/robotwin, cwd = the RoboTwin root)."""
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


def main(argv=None):
    args = parse_args(argv)
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    import os
    from services.robotwin.tasks import ROOT
    for path in (str(ROOT), str(ROOT / "description" / "utils")):
        if path not in sys.path:
            sys.path.insert(0, path)
    os.chdir(ROOT)  # RoboTwin loads its assets by relative paths
    from services.robotwin.session import RobotwinSession
    from services.simulator.rpc import serve
    session = RobotwinSession(output, args.task, args.collection, include_depth=args.depth, real_mode=args.real_mode)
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
