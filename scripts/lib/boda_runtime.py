"""BODA environment, model loading, padding and device helpers."""

from __future__ import annotations

import os
import pickle
import sys
import tarfile
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Optional, Union

from scripts.lib.path_utils import validate_model_archive


_MODEL_LOAD_LOCK = threading.Lock()
_SAFE_GLOBALS = {
    ("argparse", "Namespace"),
    ("collections", "OrderedDict"),
    ("builtins", "set"),
    ("builtins", "frozenset"),
    ("torch", "Size"),
    ("torch", "Tensor"),
    ("torch._utils", "_rebuild_tensor_v2"),
    ("torch._utils", "_rebuild_parameter"),
    ("torch.nn.parameter", "Parameter"),
}


class _RestrictedUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) not in _SAFE_GLOBALS:
            raise ValueError(f"unsafe model checkpoint global: {module}.{name}")
        return super().find_class(module, name)


class _RestrictedPickleModule:
    Unpickler = _RestrictedUnpickler

    @staticmethod
    def load(handle, **_kwargs):
        return _RestrictedUnpickler(handle).load()


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def ensure_gpu_scheduler_context() -> None:
    """Refuse implicit CUDA use outside the exclusive scheduler."""
    try:
        import torch
    except ImportError:
        return
    if (
        torch.cuda.is_available()
        and os.environ.get("CODA_GPU_SCHEDULER_ACTIVE") != "1"
    ):
        raise RuntimeError(
            "CUDA is visible but CODA_GPU_SCHEDULER_ACTIVE is unset; "
            "run this task through with_gpu.py"
        )


def configure_boda_paths() -> None:
    project = _project_root()
    env_path = Path(
        os.environ.get(
            "CODA_BODA_ENV",
            project / "env_py3.7" / "lib" / "python3.7" / "site-packages",
        )
    )
    repo_path = Path(
        os.environ.get("CODA_BODA_REPO", project / "repo" / "boda2")
    )
    for path in (repo_path, env_path):
        if path.exists() and str(path) not in sys.path:
            sys.path.insert(0, str(path))


def setup_boda_environment(include_generators: bool = False) -> Dict[str, Any]:
    configure_boda_paths()
    try:
        import boda
        from boda.common import constants, utils

        result: Dict[str, Any] = {
            "boda": boda,
            "constants": constants,
            "utils": utils,
            "available": True,
        }
        if include_generators:
            from boda.generator import (
                BasicParameters,
                FastSeqProp,
                MinGapEnergy,
                SimulatedAnnealing,
                StraightThroughParameters,
            )

            result.update(
                {
                    "BasicParameters": BasicParameters,
                    "FastSeqProp": FastSeqProp,
                    "MinGapEnergy": MinGapEnergy,
                    "SimulatedAnnealing": SimulatedAnnealing,
                    "StraightThroughParameters": StraightThroughParameters,
                    "generators_available": True,
                }
            )
        return result
    except ImportError as exc:
        return {
            "available": False,
            "generators_available": False,
            "error": str(exc),
        }


def load_model_safely(env: Dict[str, Any], artifact_path: Union[str, Path]):
    ensure_gpu_scheduler_context()
    archive = validate_model_archive(artifact_path)
    temp_root = Path(
        os.environ.get("CODA_MODEL_TMP_ROOT", "/data1024/macromnex/tmp/coda_mcp")
    )
    temp_root.mkdir(parents=True, exist_ok=True)
    with _MODEL_LOAD_LOCK:
        with tempfile.TemporaryDirectory(
            prefix="model-load-", dir=str(temp_root)
        ) as directory:
            destination = Path(directory)
            with tarfile.open(archive, "r:*") as handle:
                members = handle.getmembers()
                _validate_members(members)
                for member in members:
                    target = destination / member.name
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif member.isfile():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        source = handle.extractfile(member)
                        if source is None:
                            raise ValueError(
                                f"unsafe archive member: {member.name}"
                            )
                        with source, target.open("wb") as output:
                            while True:
                                block = source.read(1024 * 1024)
                                if not block:
                                    break
                                output.write(block)

            checkpoint_path = destination / "artifacts" / "torch_checkpoint.pt"
            if not checkpoint_path.is_file():
                raise ValueError("model archive is missing artifacts/torch_checkpoint.pt")
            import torch

            try:
                checkpoint = torch.load(
                    checkpoint_path,
                    map_location="cpu",
                    pickle_module=_RestrictedPickleModule,
                )
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError(f"unsafe model checkpoint: {exc}") from exc

            if not isinstance(checkpoint, dict):
                raise ValueError("model checkpoint must be a mapping")
            module_name = checkpoint.get("model_module")
            if not isinstance(module_name, str):
                raise ValueError("model checkpoint has no model_module")
            hparams = checkpoint.get("model_hparams")
            if hasattr(hparams, "__dict__"):
                kwargs = vars(hparams)
            elif isinstance(hparams, dict):
                kwargs = hparams
            else:
                raise ValueError("model checkpoint has invalid model_hparams")

            from boda import model as boda_model

            model_class = getattr(boda_model, module_name, None)
            if model_class is None:
                raise ValueError(f"unsupported model module: {module_name}")
            model = model_class(**kwargs)
            state = checkpoint.get("model_state_dict")
            if not isinstance(state, dict):
                raise ValueError("model checkpoint has no model_state_dict")
            model.load_state_dict(state)
            model.eval()
            if (
                torch.cuda.is_available()
                and os.environ.get("CODA_GPU_SCHEDULER_ACTIVE") == "1"
            ):
                model.cuda()
            return model


def _validate_members(members) -> None:
    for member in members:
        name = member.name.replace("\\", "/")
        parts = Path(name).parts
        if name.startswith("/") or ".." in parts:
            raise ValueError(f"unsafe archive member: {member.name}")
        if member.issym() or member.islnk():
            raise ValueError(f"unsafe archive link member: {member.name}")


def model_device(model) -> Any:
    try:
        return next(model.parameters()).device
    except (StopIteration, AttributeError):
        return "cpu"


def pad_sequence(
    sequence: str,
    target_length: int,
    env: Optional[Dict[str, Any]] = None,
) -> str:
    sequence = sequence.upper().strip()
    if len(sequence) > target_length:
        raise ValueError(
            f"sequence length {len(sequence)} exceeds target {target_length}"
        )
    if len(sequence) == target_length:
        return sequence

    if env and env.get("constants"):
        upstream = env["constants"].MPRA_UPSTREAM
        downstream = env["constants"].MPRA_DOWNSTREAM
    else:
        upstream = "A" * 1000
        downstream = "T" * 1000

    padding = target_length - len(sequence)
    up_start = -padding // 2 + padding % 2
    left = upstream[up_start:] if up_start < 0 else ""
    right = downstream[: padding // 2 + padding % 2]
    padded = left + sequence + right
    if len(padded) != target_length:
        raise ValueError(
            f"padding produced {len(padded)} bases instead of {target_length}"
        )
    return padded


def reverse_complement(batch, env: Dict[str, Any]):
    return env["utils"].reverse_complement_onehot(batch)
