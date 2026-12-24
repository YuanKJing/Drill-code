#!/usr/bin/env python3
"""Score a bundle built outside a RAX agent session (e.g. by export.py) exactly as RAX scores a (b) submission.

What RAX does for a (b) session, and what this script does with the same code (services/controller/supervisor.py):
the agent registers a bundle (``Supervisor.register``: a content-addressed snapshot under <root>/bundles), rehearses
it on an exploration layout (``Supervisor.run(formal=False)``; a qualifying rehearsal is the admission rule), submits
it, and after the agent is frozen ``Supervisor.run_submission()`` runs the formal batch on the official evaluation
layouts (formal_seed .. formal_seed + formal_episodes - 1 of collection 1, formal_workers parallel worker processes,
each episode a fresh simulator, the bundle in the bubblewrap sandbox) and writes formal-scores.json.
imprint/harness/reeval_bundle.py re-runs that for a session's submitted bundle (its --patch path is register +
own rehearsal + formal). A bundle that never lived in a session has no source state.json, so this script creates the
session: a new trial root next to the RAX sessions with a (b) session's configuration (task, formal seed and
collection, episode count, workers, limits, observation profile, no Gemini; only root, simulator GPU, task and the
episode/worker counts replaced, as reeval_bundle.py replaces them), an empty agent-workspace (the sandbox only uses
its path), then register -> rehearsal -> submission -> run_submission(). Nothing is faked: the rehearsal is real and
must qualify, and the formal batch is RAX's own. The new root is afterwards a valid --source for reeval_bundle.py
(e.g. to re-score the same bundle on another layout variant with --task).

Run with any Python; it re-executes itself with the RAX host Python in the RAX checkout (the sandbox runs bundles
with that interpreter):
    python score_bundle.py --bundle <dir> --task bimanual_hanoi_wide --name <name> [--episodes 150] [--workers 4]
        [--first-layout 0] [--gpu GPU-<uuid>] [--config-from <session root>] [--dry-run]
Defaults: all 150 formal layouts, 4 workers (as (b)). Output: <runtime>/auto-research/newstruct-<UTC>_<name>/
(formal-scores.json, published/formal_batch.json, state.json).

Disk: RAX keeps every episode's saved frames, per-call image copies and the supervisor's image-carrying audit
(~250-300 MB per episode even for a trivial program). Unless --keep-media, those of finished episodes are deleted
while the batch runs (what imprint/harness/trim_session_logs.sh deletes for reeval-* roots, plus the operator's last
live frame live.npz): about 2 MB per episode stays (results, goal reports, traces without images
(published/runs/*/mcp.jsonl), controller logs, the episode video, scores, state).
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

RAX = Path(os.environ.get("NEWSTRUCT_RAX") or os.environ.get("DRILL_RAX_DEXJOCO") or (Path.home() / "rax/rax-dexjoco"))  # as newstruct.sim.RAX
RUNTIME = Path(os.environ.get("NEWSTRUCT_RAX_RUNTIME") or (RAX / "runtime"))
HOST_PYTHON = RAX / "runtime/envs/host/bin/python"
IMPRINT = Path(__file__).resolve().parents[2]
# configuration.json of ywang (b) r2 on bimanual_hanoi_wide (session 898dd7e27b, sulab1), the formal setup every
# DexJoCo (b) session shares; root, sim_gpu, task, formal_episodes and formal_workers are replaced per run.
B_CONFIGURATION = {
    "task": "bimanual_hanoi_wide", "exploration_seeds": [0, 1, 2, 3, 4, 5, 6, 7], "formal_seed": 0, "eval_seed": 0,
    "development": {"wall_seconds": 8100, "memory_mb": 8192, "cpus": 4, "pids": 256, "scratch_mb": 1024,
                    "artifact_bytes": 10737418240},
    "formal": {"wall_seconds": 8100, "memory_mb": 8192, "cpus": 4, "pids": 256, "scratch_mb": 1024,
               "artifact_bytes": 10737418240},
    "training": {"wall_seconds": 8100, "memory_mb": 16384, "cpus": 4, "pids": 256, "scratch_mb": 1024,
                 "artifact_bytes": 10737418240},
    "demonstration_context": "terminal_state", "expert_demonstrations": 3, "expert_content": "full",
    "formal_episodes": 150, "formal_eval_seed": 1, "formal_workers": 4, "formal_sim_gpus": [],
    "observation_profile": "rgbd", "exploration_envs": 1, "subagents": 0, "task_rules": "public", "agent_cli": "claude",
    "agent_provider": "claude-login", "external_perception": False, "agent_effort": "xhigh", "agent_formal": False,
    "write_handoff": False, "formal_context": "compact", "transfer_parts": ["memory", "code", "handoff"],
    "transfer_mb": 100, "adaptation_source": None, "adaptation_context": "compact", "benchmark": "dexjoco"}


def reexec_in_rax():
    """Run under the RAX host Python, in the RAX checkout, with the launch environment reeval_bundle.py uses."""
    if Path(sys.prefix).resolve() == HOST_PYTHON.parent.parent.resolve() and Path.cwd().resolve() == RAX.resolve():
        return
    env = dict(os.environ, RAX_RUNTIME_ROOT=str(RUNTIME), PYTHONPATH=str(RAX),
               PATH=f"{HOST_PYTHON.parent}:{Path.home() / '.local/bin'}:{os.environ.get('PATH', '')}")
    os.chdir(RAX)
    os.execve(str(HOST_PYTHON), [str(HOST_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]], env)


def trim(root, *, min_age=120.0, include_root=False):
    """Delete the bulky, rebuildable media of finished episodes; returns bytes freed. A published run is finished when
    its result.json is ``min_age`` old; a formal worker when its simulator's goal report is. The root's own
    native/workspace (the rehearsal's frames; sequential formal episodes) only with ``include_root`` (at the end)."""
    now, freed = time.time(), 0

    def old(path):
        try:
            return now - path.stat().st_mtime >= min_age
        except OSError:
            return False

    def drop(path):
        nonlocal freed
        try:
            if path.is_dir() and not path.is_symlink():
                freed += sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())
                shutil.rmtree(path, ignore_errors=True)
            elif path.is_file():
                freed += path.stat().st_size
                path.unlink()
        except OSError:
            pass

    for run in sorted((root / "published/runs").glob("*")):
        if old(run / "result.json"):
            drop(run / "calls")
            drop(run / "frames")
    for worker in sorted((root / "formal-workers").glob("episode-*")):
        reports = list((worker / "native/results").glob("*/sim/private_goal_report.json"))
        if reports and all(old(r) for r in reports):
            drop(worker / "native/workspace")
            drop(worker / "mcp.jsonl")
            for live in (worker / "native/results").glob("*/sim/*/live.npz"):
                drop(live)
    if include_root:
        drop(root / "native/workspace")
        for live in (root / "native/results").glob("*/sim/*/live.npz"):
            drop(live)
    return freed


def first_gpu():
    out = subprocess.run(["nvidia-smi", "--query-gpu=uuid", "--format=csv,noheader"], capture_output=True, text=True,
                         check=True).stdout.split()
    return out[0]


def tree_digest(path):
    digest = hashlib.sha256()
    for p in sorted(Path(path).rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            digest.update(p.relative_to(path).as_posix().encode() + b"\0" + p.read_bytes())
    return digest.hexdigest()


def git_head():
    try:
        return subprocess.run(["git", "-C", str(IMPRINT), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:  # noqa: BLE001 - provenance only
        return None


def main():
    reexec_in_rax()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bundle", required=True, type=Path, help="bundle directory (controller.py at its top)")
    ap.add_argument("--task", required=True)
    ap.add_argument("--name", required=True, help="label for the trial root (letters, digits, _ and -)")
    ap.add_argument("--episodes", type=int, default=150,
                    help="formal episodes (layouts first-layout ...); 1 takes RAX's single-episode path (no formal-scores.json)")
    ap.add_argument("--first-layout", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--gpu", help="simulator GPU UUID (default: the first GPU)")
    ap.add_argument("--config-from", type=Path, help="copy configuration.json from this session instead of (b)'s")
    ap.add_argument("--workspace-path", help="default: bundle.json's workspace_path, else code/controller")
    ap.add_argument("--root-parent", type=Path, default=RUNTIME / "auto-research")
    ap.add_argument("--keep-media", action="store_true", help="keep frames, per-call images and image audits")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    from services.controller.backend import make_backend
    from services.controller.frontend import load_configuration
    from services.controller.supervisor import Supervisor

    bundle = args.bundle.resolve()
    if not (bundle / "controller.py").is_file():
        sys.exit(f"{bundle} has no controller.py")
    meta = json.loads((bundle / "bundle.json").read_text()) if (bundle / "bundle.json").is_file() else {}
    workspace_path = args.workspace_path or meta.get("workspace_path") or "code/controller"
    cfg = (json.loads((args.config_from / "configuration.json").read_text()) if args.config_from
           else dict(B_CONFIGURATION))
    root = args.root_parent.resolve() / f"newstruct-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}_{args.name}"
    cfg.update(root=str(root), task=args.task, sim_gpu=args.gpu or first_gpu(), formal_episodes=args.episodes,
               formal_workers=args.workers, formal_seed=args.first_layout)
    print(f"bundle {bundle} ({workspace_path}, sha {tree_digest(bundle)[:12]})")
    print(f"new root {root}: task {cfg['task']} formal layouts {cfg['formal_seed']}..{cfg['formal_seed'] + args.episodes - 1}"
          f" of collection {cfg['formal_eval_seed']}, workers {cfg['formal_workers']}, gpu {cfg['sim_gpu']}")
    if args.dry_run:
        return
    root.mkdir(mode=0o700)
    (root / "configuration.json").write_text(json.dumps(cfg, indent=2))
    (root / "score_bundle.json").write_text(json.dumps({
        "bundle": str(bundle), "bundle_sha256": tree_digest(bundle), "bundle_meta": meta,
        "workspace_path": workspace_path, "config_from": str(args.config_from) if args.config_from else "(b) 898dd7e27b",
        "imprint_commit": git_head(), "started": time.time()}, indent=2))
    (root / "agent-workspace").mkdir()
    config = load_configuration(root / "configuration.json")
    sup = Supervisor(config, lambda: make_backend(config), None)
    stop = threading.Event()

    def trimmer():
        while not stop.wait(60):
            trim(root)

    if not args.keep_media:
        threading.Thread(target=trimmer, daemon=True).start()
    try:
        ident, manifest = sup.register(bundle, workspace_path=workspace_path)
        rehearsal = sup.run(ident, formal=False)
        print("rehearsal:", json.dumps({k: rehearsal.get(k) for k in ("task_complete", "reason", "returncode",
                                                                     "error", "evaluation_failure")}), flush=True)
        if not sup._has_qualifying_rehearsal(ident, manifest):
            sys.exit("the bundle did not rehearse cleanly (RAX's admission rule); no formal run")
        sup.state["submission"] = {"bundle": ident, "sha256": manifest["sha256"], "at": time.time()}
        sup.state["formal_reserved"] = True
        sup._save()
        sup.run_submission()
    finally:
        sup.close()
        stop.set()
        if not args.keep_media:
            print(f"trimmed {trim(root, min_age=0, include_root=True) / 1e6:.0f} MB of media", flush=True)
    scores = root / "formal-scores.json"
    if args.episodes == 1:
        # RAX's single-episode formal (run_submission -> _run_episode) writes no batch or formal-scores.json; the
        # episode's record is in state.json, judged by RAX's formal_outcome rule.
        from services.controller.supervisor import formal_outcome
        state = json.loads((root / "state.json").read_text())
        for r in (r for r in state["results"] if r.get("mode") == "formal"):
            print(json.dumps({"root": str(root), "layout": r.get("layout_id"), "formal_outcome": formal_outcome(r),
                              "task_complete": r.get("task_complete"), "reason": r.get("reason"),
                              "step_id": (r.get("evaluation") or {}).get("step_id")}))
        return
    if not scores.exists():
        sys.exit("no formal-scores.json")
    s = json.loads(scores.read_text())
    batch = json.loads((root / "published/formal_batch.json").read_text())
    for e in batch["episodes"]:
        print(f"  layout {cfg['formal_seed'] + e['formal_episode_index'] - 1}: {e['formal_outcome']} "
              f"({e.get('reason')}, returncode {e.get('returncode')})")
    print(json.dumps({"root": str(root), "average_score_percent": s.get("average_score_percent"),
                      "episode_count": s.get("episode_count"), "score_complete": s.get("score_complete")}))


if __name__ == "__main__":
    main()
