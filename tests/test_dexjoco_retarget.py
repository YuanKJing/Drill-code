"""Offline regression tests for DexJoCo retarget, stage-arrange patches, and public RAX bootstrap."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_IMPRINT = REPO_ROOT / "harness-src/imprint"


def _non_git_tempdir():
    """Return a temporary directory whose ancestors do not contain `.git` (required by DexJoCo scripts)."""
    for candidate in ("/var/tmp", tempfile.gettempdir()):
        p = Path(candidate)
        if p.is_dir() and not any((d / ".git").exists() for d in [p, *p.parents]):
            return tempfile.TemporaryDirectory(dir=candidate)
    return tempfile.TemporaryDirectory()


def test_dexjoco11_retarget_dual_and_single_arm():
    retarget = REPO_ROOT / "imprint/harness/dexjoco11/retarget.py"
    with _non_git_tempdir() as td:
        tmp = Path(td)
        for arms in (2, 1):
            dest = tmp / f"d11-arms{arms}"
            res = subprocess.run(
                [sys.executable, "-B", str(retarget), "--source", str(SRC_IMPRINT), "--dest", str(dest), "--arms", str(arms)],
                capture_output=True,
                text=True,
                check=True,
            )
            summary = json.loads(res.stdout.strip().splitlines()[-1])
            assert summary["arms"] == arms
            assert (dest / "imprint/RETARGETED.json").is_file()
            assert (dest / "imprint/ARRANGE_V3_PATCHED.txt").is_file()


def test_long_horizon_retargets_and_stage_arrange_patches():
    arrange_dir = REPO_ROOT / "imprint/harness/stage_arrange"
    with _non_git_tempdir() as td:
        tmp = Path(td)
        cases = [
            ("cook_pack", "imprint/harness/cook_pack/retarget_newstruct.py", None),
            ("microwave_serve", "imprint/harness/microwave_serve/retarget_newstruct.py", "imprint/harness/dexjoco_long/serve_launch_path.py"),
            ("block_stack_tall", "imprint/harness/block_stack_tall/retarget_newstruct.py", "imprint/harness/dexjoco_long/stack9_launch_path.py"),
            ("cook_deliver", "imprint/harness/dexjoco_long/cook_deliver/retarget_newstruct.py", None),
        ]
        for name, script_rel, launch_rel in cases:
            dest = tmp / f"rt-{name}"
            cmd = [sys.executable, "-B", str(REPO_ROOT / script_rel), "--source", str(SRC_IMPRINT), "--dest", str(dest)]
            if name == "block_stack_tall":
                fake_ck = tmp / "fake-stack-ck"
                (fake_ck / "services/dexjoco").mkdir(parents=True)
                shutil.copy2(REPO_ROOT / "imprint/harness/block_stack_tall/task.py", fake_ck / "services/dexjoco/block_stack_tall_config.py")
                cmd += ["--checkout", str(fake_ck)]
            subprocess.run(cmd, capture_output=True, text=True, check=True)
            imp = dest / "imprint"
            if launch_rel:
                subprocess.run(
                    [sys.executable, "-B", str(REPO_ROOT / launch_rel), "--dest", str(imp)],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                (imp / "RETARGETED.json").write_text(json.dumps({"task": name}) + "\n")
            for patch_name in ("patch_arrange.py", "patch_arrange_v2.py", "patch_arrange_v3.py"):
                subprocess.run(
                    [sys.executable, "-B", str(arrange_dir / patch_name), "--dest", str(imp)],
                    capture_output=True,
                    text=True,
                    check=True,
                )
            assert (imp / "ARRANGE_V3_PATCHED.txt").is_file()


def test_host_paths_defaults_to_repo_harness():
    res = subprocess.run(
        [sys.executable, "-B", str(REPO_ROOT / "imprint/harness/dexjoco_long/host_paths.py"), "show"],
        env={"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")},
        capture_output=True,
        text=True,
        check=True,
    )
    assert f"LONG_HARNESS_SRC={SRC_IMPRINT}" in res.stdout


@pytest.mark.skipif(not os.environ.get("DRILL_TEST_RAX_DEXJOCO"), reason="set DRILL_TEST_RAX_DEXJOCO to test against public RAX")
def test_bootstrap_and_prepare_root_against_public_rax():
    rax_src = Path(os.environ["DRILL_TEST_RAX_DEXJOCO"]).resolve()
    with _non_git_tempdir() as td:
        tmp = Path(td)
        ck = tmp / "rax-dexjoco"
        shutil.copytree(rax_src, ck, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        (ck / "DexJoCo/configs/rand_obj").mkdir(parents=True, exist_ok=True)
        for task in ("bimanual_hanoi", "click_mouse"):
            (ck / f"DexJoCo/configs/rand_obj/{task}.yaml").write_text("test: true\n")

        # Bootstrap twice to verify idempotency
        for _ in range(2):
            subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "scripts/bootstrap_rax_dexjoco.py"), str(ck)],
                capture_output=True,
                text=True,
                check=True,
            )

        envs = tmp / "envs"
        demos = tmp / "demos"
        envs.mkdir()
        demos.mkdir()
        for task, expected_arms in (("bimanual_hanoi", 2), ("click_mouse", 1)):
            root = tmp / f"root-{task}"
            out = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(REPO_ROOT / "imprint/harness/dexjoco11/prepare_root.py"),
                    str(root),
                    "--task",
                    task,
                    "--source",
                    str(ck),
                    "--demos",
                    str(demos),
                    "--no-demos",
                ],
                env={**os.environ, "D11_ENVS": str(envs)},
                capture_output=True,
                text=True,
                check=True,
            )
            rec = json.loads(out.stdout)
            assert rec["arms"] == expected_arms
            assert (root / "PREPARED.json").is_file()
