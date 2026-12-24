#!/usr/bin/env python3
"""Session-local evidence-linked lessons; no model calls or implicit cross-session writes."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import uuid

DOCS = {"demo": "USE_DEMOS.md", "failure": "LEARN_FROM_FAILURE.md"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def archived_evidence(state):
    files = {}
    for row in [*state["events"], *state.get("applications", [])]:
        for item in row["evidence"]:
            name = item.get("snapshot_path")
            if name is not None:
                if not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) or name != "evidence/" + item["sha256"]:
                    raise ValueError("invalid archived evidence path")
                files[name] = item["sha256"]
    return files


def validate_snapshot(seed):
    files = json.loads((seed / "snapshot.json").read_text())["files"]
    required = {*DOCS.values(), "state.json"}
    if not required.issubset(files) or any(
            name not in required and not re.fullmatch(r"evidence/[0-9a-f]{64}", name) for name in files):
        raise ValueError("snapshot must include documents, revision history and only referenced evidence")
    for name, expected in files.items():
        path = seed / name
        if path.is_symlink() or not path.resolve().is_relative_to(seed.resolve()):
            raise ValueError("invalid snapshot evidence path")
        if digest(path.read_bytes()) != expected:
            raise ValueError("experience snapshot hash mismatch")
    state = json.loads((seed / "state.json").read_text())
    archived = archived_evidence(state)
    if {name: value for name, value in files.items() if name not in required} != archived:
        raise ValueError("snapshot evidence manifest does not match revision history")
    return files, state


def evidence_text(item):
    text = item["path"] + " (" + item["sha256"][:12] + ")"
    if item.get("snapshot_path"):
        text += " [saved evidence](" + item["snapshot_path"] + ")"
    return text


def write_json(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(data)
    tmp.replace(path)


@contextmanager
def locked(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def render(root, state):
    for topic, filename in DOCS.items():
        text = state["base"][topic].rstrip() + "\n\n## Session lessons\n"
        latest = {e["id"]: e for e in state["events"] if e["topic"] == topic}
        for row in latest.values():
            text += f"\n### {row['id']} ({row['status']})\n"
            for key in ("lesson", "scope_kind", "scope", "context", "observation", "hypothesis", "test", "outcome", "counterexamples"):
                text += f"\n**{key}:** {row[key]}\n"
            text += "\nEvidence: " + ", ".join(map(evidence_text, row["evidence"])) + "\n"
            applications = [a for a in state.get("applications", []) if a["lesson_id"] == row["id"]]
            if applications:
                text += "\nRecent application reports (agent supplied; no automatic status promotion):\n"
            for a in applications[-5:]:
                text += (f"\n- Lesson revision {a['lesson_revision']}, trial {a['trial_id']}, "
                         f"code {a['code_sha256'][:12]}, session {a['session_id'][:12]}: "
                         f"{a['mechanism']}; exposure={a['exposure']}, "
                         f"local={a['local_outcome']}, whole={a['whole_outcome']}. "
                         f"Current context: {a['context']}. Prediction: {a['prediction']}. "
                         f"Observation: {a['observation']}.\n")
                text += "  Evidence: " + ", ".join(map(evidence_text, a["evidence"])) + "\n"
        tmp = root / (filename + ".tmp")
        tmp.write_text(text)
        tmp.replace(root / filename)


def initialise(root, seed):
    with locked(root):
        if (root / "state.json").exists():
            state = json.loads((root / "state.json").read_text())
        else:
            manifest = seed / "snapshot.json"
            inherited = None
            if manifest.exists():
                _, inherited = validate_snapshot(seed)
                for name in archived_evidence(inherited):
                    target = root / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.is_symlink() or not target.resolve().is_relative_to(root.resolve()):
                        raise ValueError("invalid destination evidence path")
                    shutil.copyfile(seed / name, target)
            raw = {t: (seed / f).read_bytes() for t, f in DOCS.items()}
            state = {"schema": 1, "session_id": uuid.uuid4().hex,
                     "base": inherited["base"] if inherited else {t: b.decode() for t, b in raw.items()},
                     "seed_sha256": {DOCS[t]: digest(b) for t, b in raw.items()},
                     "events": inherited["events"] if inherited else [],
                     "applications": inherited.get("applications", []) if inherited else []}
            write_json(root / "state.json", state)
        render(root, state)
        return state


def evidence_files(workspace, names, archive=None):
    workspace = workspace.resolve()
    if not isinstance(names, list) or not names:
        raise ValueError("evidence must name at least one development file")
    evidence = []
    for name in names:
        if not isinstance(name, str):
            raise ValueError("evidence paths must be strings")
        path = (workspace / name).resolve()
        rel = path.relative_to(workspace)
        if not rel.parts or rel.parts[0] not in ("memory", "output", "code") or not path.is_file():
            raise ValueError("evidence must be a workspace memory/output/code file")
        data = path.read_bytes()
        item = {"path": rel.as_posix(), "sha256": digest(data)}
        if archive is not None:
            name = "evidence/" + item["sha256"]
            target = archive / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_symlink() or not target.resolve().is_relative_to(archive.resolve()):
                raise ValueError("invalid destination evidence path")
            if target.exists():
                if digest(target.read_bytes()) != item["sha256"]:
                    raise ValueError("archived evidence hash mismatch")
            else:
                target.write_bytes(data)
            item["snapshot_path"] = name
        evidence.append(item)
    return evidence


def update(root, workspace, row):
    if row.get("topic") not in DOCS or row.get("status") not in ("tentative", "supported", "retracted"):
        raise ValueError("topic must be demo/failure; status tentative/supported/retracted")
    if row.get("scope_kind") not in ("general", "hardware", "task"):
        raise ValueError("scope_kind must be general/hardware/task")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", row.get("id", "")):
        raise ValueError("id must be a short stable lowercase identifier")
    fields = ("lesson", "scope", "context", "observation", "hypothesis", "test", "outcome", "counterexamples")
    if any(not isinstance(row.get(k), str) or not row[k].strip() or len(row[k]) > 4000 for k in fields):
        raise ValueError("each lesson field needs nonempty text of at most 4000 characters")
    entry = {k: row[k] for k in ("id", "topic", "status", "scope_kind", *fields)}
    with locked(root):
        state = json.loads((root / "state.json").read_text())
        if any(e["id"] == row["id"] and e["topic"] != row["topic"] for e in state["events"]):
            raise ValueError("a lesson id cannot change topic")
        entry["evidence"] = evidence_files(workspace, row.get("evidence"), archive=root)
        entry["revision"] = len(state["events"]) + 1
        entry["session_id"] = state["session_id"]
        state["events"].append(entry)
        write_json(root / "state.json", state)
        render(root, state)
    return entry


def record_application(root, workspace, row):
    """Record exposure separately from outcomes; never infer support from a whole run."""
    fields = ("lesson_id", "trial_id", "mechanism", "context", "prediction", "observation")
    if any(not isinstance(row.get(k), str) or not row[k].strip() or len(row[k]) > 4000 for k in fields):
        raise ValueError("application text fields must be nonempty and at most 4000 characters")
    if type(row.get("lesson_revision")) is not int or row["lesson_revision"] < 1:
        raise ValueError("lesson_revision must identify an existing positive revision")
    if not isinstance(row.get("code_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", row["code_sha256"]):
        raise ValueError("code_sha256 must be a lowercase SHA256")
    exposure = row.get("exposure")
    local = row.get("local_outcome")
    allowed = {"executed": {"success", "failure", "unknown"},
               "not_exercised": {"not_exercised"}, "unknown": {"unknown"}}
    if not isinstance(exposure, str) or exposure not in allowed or not isinstance(local, str) or local not in allowed[exposure]:
        raise ValueError("local_outcome must agree with mechanism exposure")
    if row.get("whole_outcome") not in ("success", "failure", "unknown"):
        raise ValueError("whole_outcome must be success/failure/unknown")
    entry = {k: row[k] for k in (*fields, "lesson_revision", "code_sha256", "exposure", "local_outcome", "whole_outcome")}
    with locked(root):
        state = json.loads((root / "state.json").read_text())
        if not any(e["id"] == row["lesson_id"] and e["revision"] == row["lesson_revision"] for e in state["events"]):
            raise ValueError("lesson id/revision does not exist in this history")
        entry["evidence"] = evidence_files(workspace, row.get("evidence"), archive=root)
        entry["session_id"] = state["session_id"]
        applications = state.setdefault("applications", [])
        key = ("session_id", "trial_id", "lesson_id", "lesson_revision", "mechanism")
        for previous in applications:
            if all(previous[k] == entry[k] for k in key):
                if {k: v for k, v in previous.items() if k != "application_id"} == entry:
                    return previous
                raise ValueError("conflicting application for this trial/lesson/mechanism; retain the original and use an explicit correction trial id")
        entry["application_id"] = len(applications) + 1
        applications.append(entry)
        write_json(root / "state.json", state)
        render(root, state)
    return entry


def snapshot(root, out):
    if out.exists():
        raise ValueError("snapshot destination already exists; choose a new version")
    out.parent.mkdir(parents=True, exist_ok=True)
    with locked(root):
        state = json.loads((root / "state.json").read_text())
        render(root, state)
        staging = Path(tempfile.mkdtemp(prefix=".experience-", dir=out.parent))
        try:
            names = [*DOCS.values(), "state.json", *archived_evidence(state)]
            for filename in names:
                (staging / filename).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / filename, staging / filename)
            files = {f: digest((staging / f).read_bytes()) for f in names}
            write_json(staging / "snapshot.json", {"schema": 1, "revision": len(state["events"]), "files": files})
            validate_snapshot(staging)
            staging.rename(out)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "update", "application", "snapshot"))
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--seed", type=Path)
    parser.add_argument("--entry", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    root = workspace / "memory" / "experience"
    if args.command == "init":
        seed = args.seed or Path(__file__).resolve().parent.parent / "experience"
        if args.seed is None and not (seed / DOCS["demo"]).exists():
            seed = Path(__file__).resolve().parent
        result = initialise(root, seed)
        print(json.dumps({"root": str(root), "seed_sha256": result["seed_sha256"]}))
    elif args.command in ("update", "application"):
        if not args.entry:
            parser.error(f"{args.command} needs --entry <development JSON>")
        action = update if args.command == "update" else record_application
        print(json.dumps(action(root, workspace, json.loads(args.entry.read_text()))))
    else:
        if not args.out:
            parser.error("snapshot needs --out <new snapshot directory>")
        print(json.dumps(snapshot(root, args.out.resolve())))


if __name__ == "__main__":
    main()
