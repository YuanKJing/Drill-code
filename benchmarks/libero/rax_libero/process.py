"""Host-side owner of one LIBERO simulator subprocess (``python -m services.libero.server`` in LIBERO-PRO's venv);
same protocol and lifecycle as services/dexjoco/process.py, whose class it extends (MuJoCo, EGL on the sim GPU)."""
from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from services.dexjoco import process as DP
from services.libero import tasks as T
from services.simulator.io import exit_report, log_size

DEFAULT_STARTUP_SECONDS = 300


def simulator_environment(sim_gpu, base=None) -> dict[str, str]:
    """DexJoCo's EGL environment (MUJOCO_EGL_DEVICE_ID = the sim GPU's physical index) plus LIBERO's paths."""
    env = DP.simulator_environment(sim_gpu, base)
    env.pop("DEXJOCO_SOURCE", None)
    env.update({"PYTHONPATH": f"{DP.project_root()}:{T.ROOT}", "LIBERO_CONFIG_PATH": T.CONFIG,
                "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"})
    return env


class LiberoProcess(DP.DexjocoProcess):
    def __init__(self, *, output_root: Path, python: str | None = None):
        super().__init__(output_root=output_root, python=python or T.PYTHON)

    def start(self, *, task: str, collection: int, layout_id: int, run_id: str, sim_gpu,
              startup_timeout: float = DEFAULT_STARTUP_SECONDS, include_depth: bool = True,
              episode_timeout_seconds: int = 0, real_mode: bool = False) -> dict[str, Any]:
        if self.active:
            raise RuntimeError("An episode is already active; finish it before starting another")
        T.task_info(task)
        T.check_collection(int(collection), int(layout_id))
        if not DP.RUN_ID.fullmatch(run_id):
            raise ValueError("run_id must contain only letters, numbers, dots, underscores and hyphens")
        self.output_root.mkdir(parents=True, exist_ok=True)
        self.output_dir = (self.output_root / run_id).resolve()
        if self.output_dir.exists():
            raise ValueError(f"Artifact identifier already exists: {run_id}")
        self.output_dir.mkdir(parents=True)
        (self.output_dir / "sim").mkdir()
        (self.output_dir / "native_runtime").mkdir()
        self.run_id, self.log_path = run_id, self.output_dir / "sim.log"
        env = simulator_environment(sim_gpu)
        Path(env["XDG_RUNTIME_DIR"]).mkdir(mode=0o700, parents=True, exist_ok=True)
        command = [self.python, "-m", "services.libero.server", "--task", task,
                   "--output", str(self.output_dir / "sim"), "--port", "0", "--collection", str(int(collection)),
                   "--episode-timeout-seconds", str(int(episode_timeout_seconds)),
                   "--depth" if include_depth else "--no-depth", *(["--real-mode"] if real_mode else [])]
        started = time.monotonic()
        log_handle = self.log_path.open("w", encoding="utf-8")
        try:
            self.process = subprocess.Popen(command, cwd=self.output_dir / "native_runtime", env=env,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, bufsize=1, start_new_session=True)
        except Exception:
            log_handle.close()
            raise
        self.ready.clear()
        threading.Thread(target=self._read_log, args=(self.process.stdout, log_handle),
                         name="libero-sim-log", daemon=True).start()
        deadline = started + startup_timeout
        try:
            while not self.ready.wait(timeout=min(1.0, max(0.0, deadline - time.monotonic()))):
                if self.process.poll() is not None:
                    time.sleep(1)
                    raise RuntimeError(f"Simulator exited during startup: {exit_report(self.process, self.log_path)}")
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Simulator did not become ready within {startup_timeout:g}s")
            from services.simulator.protocol import RPCClient
            self.rpc = RPCClient("127.0.0.1", self.bound_port, timeout=max(900.0, startup_timeout))
            self.metadata = self.rpc.request("metadata")
            if self.metadata.get("task") != task:
                raise RuntimeError(f"Simulator task mismatch: expected {task!r}, got {self.metadata.get('task')!r}")
            reset = self.rpc.request("reset", layout_id=int(layout_id), source="agent", policy_version="libero-mcp")
            self.episode_id, self.step_id = reset["episode_id"], int(reset["step_id"])
            self.task, self.finished = task, False
            self.log_mark = log_size(self.log_path)
            self.startup_seconds = time.monotonic() - started
            return reset
        except Exception:
            self.stop()
            raise
