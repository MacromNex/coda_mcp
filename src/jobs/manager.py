"""Job management for long-running CODA tasks."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import uuid
import csv
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from loguru import logger


JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{8}$")
TERMINAL_STATUSES = {
    "completed",
    "failed",
    "cancelled",
    "timeout",
}


class JobStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobManager:
    """Persist job metadata and execute each job in a child process."""

    def __init__(
        self,
        jobs_dir: Optional[Path] = None,
        interpreter: Optional[str] = None,
    ):
        self.jobs_dir = Path(jobs_dir or self._default_jobs_dir())
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        project_root = Path(__file__).resolve().parents[2]
        project_python = project_root / "env_py3.7" / "bin" / "python"
        audited_python = Path(
            os.environ.get(
                "CODA_AUDITED_BODA_PYTHON",
                "/data1024/macromnex/runtime/coda_mcp/env_py3.7/bin/python",
            )
        )
        configured = interpreter or os.environ.get("CODA_SCRIPT_PYTHON")
        candidates = (
            [Path(configured)]
            if configured
            else [project_python, audited_python]
        )
        selected = next(
            (candidate for candidate in candidates if candidate.is_file()),
            None,
        )
        if selected is None:
            raise FileNotFoundError(
                "No audited BODA interpreter found; set CODA_SCRIPT_PYTHON"
            )
        self.interpreter = str(selected)
        self.allowed_root = Path(
            os.environ.get("CODA_ALLOWED_ROOT", "/data1024/macromnex")
        )
        self.scheduler = os.environ.get(
            "CODA_GPU_SCHEDULER",
            "/data1024/macromnex/runtime/gpu/with_gpu.py",
        )
        self.scheduler_python = os.environ.get(
            "CODA_SCHEDULER_PYTHON", sys.executable
        )
        self._running_jobs: Dict[str, subprocess.Popen] = {}
        self._submitted_jobs: set[str] = set()
        self._state_lock = threading.RLock()
        self._reconcile_orphaned_jobs()

    @staticmethod
    def _default_jobs_dir() -> Path:
        configured = os.environ.get("CODA_JOBS_DIR")
        if configured:
            return Path(configured)
        runtime_root = os.environ.get("CODA_RUNTIME_ROOT")
        if runtime_root:
            return Path(runtime_root) / "jobs"
        state_root = os.environ.get("XDG_STATE_HOME")
        if state_root:
            return Path(state_root) / "coda_mcp" / "jobs"
        data_root = Path("/data1024/macromnex")
        if data_root.is_dir():
            return data_root / "tmp" / "coda_mcp" / "jobs"
        return Path.home() / ".local" / "state" / "coda_mcp" / "jobs"

    def _reconcile_orphaned_jobs(self) -> None:
        """Fail persisted running jobs that cannot belong to this process."""
        interrupted = "Interrupted by server restart before job completion"
        with self._state_lock:
            for job_dir in self.jobs_dir.iterdir():
                if (
                    job_dir.is_symlink()
                    or not job_dir.is_dir()
                    or not JOB_ID_PATTERN.fullmatch(job_dir.name)
                ):
                    continue
                metadata = self._load_metadata(job_dir.name)
                if not metadata or metadata.get("status") not in {
                    JobStatus.PENDING.value,
                    JobStatus.RUNNING.value,
                }:
                    continue
                metadata["status"] = JobStatus.FAILED.value
                metadata["error"] = interrupted
                metadata["completed_at"] = datetime.now().isoformat()
                self._save_metadata(job_dir.name, metadata)

    def submit_job(
        self,
        script_path: str,
        args: Dict[str, Any],
        job_name: Optional[str] = None,
        expected_outputs: Optional[Iterable[str]] = None,
        interpreter: Optional[str] = None,
        gpu: bool = False,
        timeout_seconds: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        job_id = uuid.uuid4().hex[:8]
        job_dir = self.jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=False)
        with self._state_lock:
            self._submitted_jobs.add(job_id)

        metadata = {
            "job_id": job_id,
            "job_name": job_name or f"job_{job_id}",
            "script": script_path,
            "args": args,
            "status": JobStatus.PENDING.value,
            "submitted_at": datetime.now().isoformat(),
            "started_at": None,
            "completed_at": None,
            "error": None,
            "expected_outputs": [str(path) for path in (expected_outputs or [])],
            "interpreter": interpreter or self.interpreter,
            "gpu": gpu,
            "timeout_seconds": timeout_seconds,
            "request": metadata or {},
        }
        self._save_metadata(job_id, metadata)
        self._start_job(job_id, script_path, args, job_dir, metadata)
        return {
            "status": "submitted",
            "job_id": job_id,
            "message": f"Job submitted. Use get_job_status('{job_id}') to check progress.",
        }

    def _build_command(
        self,
        script_path: str,
        args: Dict[str, Any],
        gpu: bool = False,
        interpreter: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> list[str]:
        executable = interpreter or self.interpreter
        command = [executable, str(script_path)]
        for key, value in args.items():
            if value is None:
                continue
            flag = f"--{key.replace('_', '-')}"
            if isinstance(value, bool):
                if value:
                    command.append(flag)
                continue
            command.extend([flag, str(value)])

        if not gpu:
            return command
        if not Path(self.scheduler).is_file():
            raise FileNotFoundError(f"GPU scheduler not found: {self.scheduler}")
        return [
            self.scheduler_python,
            self.scheduler,
            "run",
            "--project",
            "coda_mcp",
            "--profile",
            "coda_mcp",
            "--priority",
            "P0",
            "--timeout",
            str(timeout_seconds or 2700),
            "--",
            *command,
        ]

    def _start_job(
        self,
        job_id: str,
        script_path: str,
        args: Dict[str, Any],
        job_dir: Path,
        metadata: Dict[str, Any],
    ) -> None:
        def run_job() -> None:
            with self._state_lock:
                current = self._load_metadata(job_id)
                if not current or current.get("status") in TERMINAL_STATUSES:
                    return
                if job_id not in self._submitted_jobs:
                    return
                current["status"] = JobStatus.RUNNING.value
                current["started_at"] = datetime.now().isoformat()
                self._save_metadata(job_id, current)
                metadata = current

            log_file = job_dir / "job.log"
            try:
                command = self._build_command(
                    script_path=script_path,
                    args=args,
                    gpu=bool(metadata.get("gpu")),
                    interpreter=metadata.get("interpreter"),
                    timeout_seconds=metadata.get("timeout_seconds"),
                )
                env = self._job_environment(gpu=bool(metadata.get("gpu")))
                with log_file.open("w") as log:
                    process = subprocess.Popen(
                        command,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        cwd=str(Path(script_path).parent.parent),
                        env=env,
                        start_new_session=True,
                    )
                    with self._state_lock:
                        self._running_jobs[job_id] = process
                    try:
                        process.wait(timeout=metadata.get("timeout_seconds"))
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGTERM)
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            os.killpg(process.pid, signal.SIGKILL)
                        self._finish_job(
                            job_id,
                            "timeout",
                            "Job exceeded timeout",
                        )
                        return

                if process.returncode != 0:
                    self._finish_job(
                        job_id,
                        JobStatus.FAILED.value,
                        f"Process exited with code {process.returncode}",
                    )
                    return

                artifact_errors = self._artifact_errors(metadata)
                if artifact_errors:
                    self._finish_job(
                        job_id,
                        JobStatus.FAILED.value,
                        "Invalid artifacts: " + "; ".join(artifact_errors),
                    )
                    return
                self._finish_job(job_id, JobStatus.COMPLETED.value)
            except Exception as exc:
                self._finish_job(job_id, JobStatus.FAILED.value, str(exc))
                logger.error(f"Job {job_id} failed: {exc}")
            finally:
                with self._state_lock:
                    current = self._load_metadata(job_id)
                    if (
                        current
                        and current.get("status") in TERMINAL_STATUSES
                        and not current.get("completed_at")
                    ):
                        current["completed_at"] = datetime.now().isoformat()
                        self._save_metadata(job_id, current)
                    self._running_jobs.pop(job_id, None)
                    self._submitted_jobs.discard(job_id)

        thread = threading.Thread(target=run_job, daemon=True)
        thread.start()

    @staticmethod
    def _job_environment(gpu: bool) -> Dict[str, str]:
        env = os.environ.copy()
        env.setdefault("TMPDIR", "/data1024/macromnex/tmp/coda_mcp")
        if gpu:
            env["CODA_USE_GPU"] = "1"
            env["CODA_GPU_SCHEDULER_ACTIVE"] = "1"
        return env

    def _missing_outputs(self, metadata: Dict[str, Any]) -> list[str]:
        expected = metadata.get("expected_outputs") or []
        if not expected:
            return ["no expected artifacts declared"]
        missing = []
        for value in expected:
            path = Path(value)
            if not path.is_file() or path.stat().st_size == 0:
                missing.append(str(path))
        return missing

    def _artifact_errors(self, metadata: Dict[str, Any]) -> list[str]:
        missing = self._missing_outputs(metadata)
        if missing:
            return ["missing or empty artifact: " + path for path in missing]

        errors = []
        for value in metadata.get("expected_outputs") or []:
            try:
                path = self._contained_path(value, self.allowed_root)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            if path.suffix.lower() == ".csv":
                try:
                    with path.open(newline="") as handle:
                        reader = csv.reader(handle)
                        header = next(reader, [])
                        if "sequence" not in header:
                            errors.append(
                                f"CSV artifact lacks sequence column: {path}"
                            )
                            continue
                        if next(reader, None) is None:
                            errors.append(f"CSV artifact has no data rows: {path}")
                except (OSError, UnicodeError, csv.Error) as exc:
                    errors.append(f"unreadable CSV artifact {path}: {exc}")
        return errors

    def get_job_status(self, job_id: str) -> Dict[str, Any]:
        metadata = self._load_metadata(job_id)
        if not metadata:
            return self._invalid_or_missing(job_id)
        if (
            metadata.get("status") in {
                JobStatus.PENDING.value,
                JobStatus.RUNNING.value,
            }
            and job_id not in self._submitted_jobs
        ):
            self._finish_job(
                job_id,
                JobStatus.FAILED.value,
                "Interrupted by server restart before job completion",
            )
            metadata = self._load_metadata(job_id)
            if not metadata:
                return self._invalid_or_missing(job_id)
        result = {
            "job_id": job_id,
            "job_name": metadata.get("job_name"),
            "status": metadata["status"],
            "submitted_at": metadata.get("submitted_at"),
            "started_at": metadata.get("started_at"),
            "completed_at": metadata.get("completed_at"),
        }
        if metadata.get("error"):
            result["error"] = metadata["error"]
        return result

    def get_job_result(self, job_id: str) -> Dict[str, Any]:
        metadata = self._load_metadata(job_id)
        if not metadata:
            return self._invalid_or_missing(job_id)
        if metadata["status"] != JobStatus.COMPLETED.value:
            result = {
                "status": "error",
                "error": f"Job not completed. Current status: {metadata['status']}",
            }
            if metadata.get("error"):
                result["error"] = f"{result['error']}: {metadata['error']}"
            return result

        missing = self._missing_outputs(metadata)
        if missing:
            return {
                "status": "error",
                "error": "Missing or empty artifacts: " + ", ".join(missing),
            }
        artifact_errors = self._artifact_errors(metadata)
        if artifact_errors:
            return {
                "status": "error",
                "error": "Invalid artifacts: " + "; ".join(artifact_errors),
            }

        output_files = {}
        parsed_result = None
        for value in metadata["expected_outputs"]:
            path = Path(value)
            if path.suffix == ".json":
                try:
                    parsed_result = json.loads(path.read_text())
                except (OSError, json.JSONDecodeError) as exc:
                    return {
                        "status": "error",
                        "error": f"Invalid JSON artifact {path}: {exc}",
                    }
                if isinstance(parsed_result, dict):
                    if parsed_result.get("status") not in (None, "success"):
                        return {
                            "status": "error",
                            "error": (
                                "JSON artifact reports failure: "
                                f"{parsed_result.get('status')}"
                            ),
                        }
            output_files[path.name] = {
                "path": str(path),
                "size": path.stat().st_size,
            }

        result = {
            "status": "success",
            "job_id": job_id,
            "output_files": output_files,
            "result": parsed_result,
            "job_dir": str(self.jobs_dir / job_id),
        }
        if isinstance(parsed_result, dict):
            for key in ("training_mode", "artifact_kind"):
                if key in parsed_result:
                    result[key] = parsed_result[key]
        return result

    def get_job_log(self, job_id: str, tail: int = 50) -> Dict[str, Any]:
        if not JOB_ID_PATTERN.fullmatch(job_id):
            return {"status": "error", "error": f"Invalid job id: {job_id}"}
        job_dir = self._safe_job_dir(job_id)
        if job_dir is None:
            return {"status": "error", "error": f"Unsafe job id: {job_id}"}
        log_file = job_dir / "job.log"
        if log_file.is_symlink():
            return {"status": "error", "error": f"Unsafe job log: {job_id}"}
        if not log_file.is_file():
            return {"status": "error", "error": f"Log not found for job {job_id}"}
        if tail < 0:
            return {"status": "error", "error": "tail must be nonnegative"}
        try:
            lines = log_file.read_text(errors="replace").splitlines(keepends=True)
        except OSError as exc:
            return {"status": "error", "error": f"Failed to read log: {exc}"}
        return {
            "status": "success",
            "job_id": job_id,
            "log_lines": lines[-tail:] if tail else lines,
            "total_lines": len(lines),
        }

    def cancel_job(self, job_id: str) -> Dict[str, Any]:
        if not JOB_ID_PATTERN.fullmatch(job_id):
            return {"status": "error", "error": f"Invalid job id: {job_id}"}
        with self._state_lock:
            process = self._running_jobs.get(job_id)
            if process is None:
                metadata = self._load_metadata(job_id)
                if not metadata:
                    return self._invalid_or_missing(job_id)
                if metadata.get("status") in TERMINAL_STATUSES:
                    return {
                        "status": "success",
                        "message": f"Job {job_id} is already {metadata['status']}",
                    }
                if metadata.get("status") in {
                    JobStatus.PENDING.value,
                    JobStatus.RUNNING.value,
                }:
                    metadata["status"] = JobStatus.CANCELLED.value
                    metadata["completed_at"] = datetime.now().isoformat()
                    metadata["error"] = "Cancelled by request"
                    self._save_metadata(job_id, metadata)
                    self._submitted_jobs.discard(job_id)
                    return {
                        "status": "success",
                        "message": f"Job {job_id} cancelled",
                    }
                return {"status": "error", "error": f"Job {job_id} not running"}
            metadata = self._load_metadata(job_id)
            if metadata and metadata.get("status") not in TERMINAL_STATUSES:
                metadata["status"] = JobStatus.CANCELLED.value
                metadata["completed_at"] = datetime.now().isoformat()
                metadata["error"] = "Cancelled by request"
                self._save_metadata(job_id, metadata)

        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

        return {"status": "success", "message": f"Job {job_id} cancelled"}

    def list_jobs(self, status: Optional[str] = None) -> Dict[str, Any]:
        jobs = []
        for job_dir in self.jobs_dir.iterdir():
            if (
                job_dir.is_symlink()
                or not job_dir.is_dir()
                or not JOB_ID_PATTERN.fullmatch(job_dir.name)
            ):
                continue
            metadata = self._load_metadata(job_dir.name)
            if metadata and (status is None or metadata["status"] == status):
                jobs.append(
                    {
                        "job_id": metadata["job_id"],
                        "job_name": metadata.get("job_name"),
                        "status": metadata["status"],
                        "submitted_at": metadata.get("submitted_at"),
                        "script": Path(metadata.get("script", "")).name,
                    }
                )
        jobs.sort(key=lambda item: item.get("submitted_at", ""), reverse=True)
        return {"status": "success", "jobs": jobs, "total": len(jobs)}

    def _save_metadata(self, job_id: str, metadata: Dict) -> None:
        if not JOB_ID_PATTERN.fullmatch(job_id):
            raise ValueError(f"Invalid job id: {job_id}")
        job_dir = self._safe_job_dir(job_id)
        if job_dir is None:
            raise ValueError(f"Unsafe job directory: {job_id}")
        path = job_dir / "metadata.json"
        if path.is_symlink():
            raise ValueError(f"Unsafe metadata path: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        if temp.is_symlink():
            raise ValueError(f"Unsafe metadata temp path: {temp}")
        temp.write_text(json.dumps(metadata, indent=2) + "\n")
        temp.replace(path)

    def _load_metadata(self, job_id: str) -> Optional[Dict]:
        if not JOB_ID_PATTERN.fullmatch(job_id):
            return None
        job_dir = self._safe_job_dir(job_id)
        if job_dir is None:
            return None
        path = job_dir / "metadata.json"
        if path.is_symlink():
            logger.error(f"Refusing symlinked metadata path for job {job_id}")
            return None
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            logger.error(f"Failed to load metadata for job {job_id}: {exc}")
            return None

    def _safe_job_dir(self, job_id: str) -> Optional[Path]:
        if not JOB_ID_PATTERN.fullmatch(job_id):
            return None
        job_dir = self.jobs_dir / job_id
        if job_dir.is_symlink():
            return None
        try:
            root = self.jobs_dir.resolve(strict=True)
            resolved = job_dir.resolve(strict=False)
        except OSError:
            return None
        if resolved != root and root not in resolved.parents:
            return None
        return job_dir

    @staticmethod
    def _contained_path(path_value: str, root_value: Path) -> Path:
        root = Path(root_value).resolve()
        candidate = Path(path_value).expanduser()
        absolute = candidate if candidate.is_absolute() else Path.cwd() / candidate
        if absolute.is_symlink():
            raise ValueError(f"artifact path uses a symlink: {absolute}")
        resolved = absolute.resolve(strict=False)
        if resolved != root and root not in resolved.parents:
            raise ValueError(f"artifact path escapes allowed root: {absolute}")
        current = absolute
        while current != root and root in current.parents:
            if current.is_symlink():
                raise ValueError(f"artifact path uses a symlink: {current}")
            current = current.parent
        return resolved

    def _finish_job(
        self,
        job_id: str,
        status: str,
        error: Optional[str] = None,
    ) -> None:
        with self._state_lock:
            current = self._load_metadata(job_id)
            if not current or current.get("status") in TERMINAL_STATUSES:
                return
            current["status"] = status
            current["error"] = error
            current["completed_at"] = datetime.now().isoformat()
            self._save_metadata(job_id, current)

    @staticmethod
    def _invalid_or_missing(job_id: str) -> Dict[str, Any]:
        if not JOB_ID_PATTERN.fullmatch(job_id):
            return {"status": "error", "error": f"Invalid job id: {job_id}"}
        return {"status": "error", "error": f"Job {job_id} not found"}


job_manager = JobManager()
