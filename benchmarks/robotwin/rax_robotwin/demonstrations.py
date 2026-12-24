"""RoboTwin demonstrations (made by make_demos.py: an operator-side teacher acting through the learner's rows,
kept only when a blind replay succeeds), installed as runtime/reference-demos/robotwin/<task>/ with the
dexjoco_demos_v1 layout. Same provisioning as services/dexjoco/demonstrations.py: keyframes (goal images) into
runtime/demonstrations, expert episodes read-only at runtime/experts."""
from __future__ import annotations

import json
from pathlib import Path

from services.demonstration_io import DemonstrationError
from services.dexjoco import demonstrations as DD
from .tasks import task_info

PROJECT = Path(__file__).resolve().parents[2]
SCHEMA = "dexjoco_demos_v1"
EXPERTS = 3


def demos_root():
    return PROJECT / "runtime" / "reference-demos" / "robotwin"


def cached_experts(cache_root, task):
    task_info(task)
    directory = (Path(cache_root).expanduser() / task).resolve()
    try:
        manifest = json.loads((directory / "manifest.json").read_text())
    except (OSError, ValueError) as error:
        raise DemonstrationError(f"RoboTwin demonstrations for {task} are not installed (make_demos.py)") from error
    if manifest.get("schema") != SCHEMA or manifest.get("task") != task or len(manifest.get("experts", ())) != EXPERTS:
        raise DemonstrationError(f"Invalid RoboTwin demonstration manifest for {task}")
    experts_dir = directory / "experts"
    demos = []
    for name in manifest["experts"]:
        path = (experts_dir / name).resolve()
        if not path.is_relative_to(experts_dir) or not any((path / "videos").glob("*.mp4")) \
                or not (path / "frames" / "index.json").is_file():
            raise DemonstrationError(f"Incomplete RoboTwin expert episode {name} for {task}")
        demos.append(path)
    return demos


def expert_root(task):
    cached_experts(demos_root(), task)
    return (demos_root() / task / "experts").resolve()


def provision_trial_demonstration(*, cache_root, target, task, context_kind):
    """DexJoCo's provisioning with this backend's expert list (keyframes of the base camera)."""
    original = DD.cached_experts
    DD.cached_experts = cached_experts
    try:
        result = DD.provision_trial_demonstration(cache_root=cache_root, target=target, task=task,
                                                  context_kind=context_kind)
    finally:
        DD.cached_experts = original
    manifest_path = Path(target).expanduser().resolve() / "manifest.json"
    if manifest_path.is_file():  # correct DexJoCo's labels: these are scripted-teacher recordings
        manifest = json.loads(manifest_path.read_text())
        manifest.update(demonstrator="scripted_teacher", source="robotwin_teacher_demos")
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        manifest_path.chmod(0o600)
    return result
