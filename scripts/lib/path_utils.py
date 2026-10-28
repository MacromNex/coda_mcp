"""Path and archive validation for CODA runtime inputs and outputs."""

from __future__ import annotations

import os
import tarfile
from pathlib import Path
from typing import Iterable, Union


DEFAULT_ALLOWED_ROOT = Path(
    os.environ.get("CODA_ALLOWED_ROOT", "/data1024/macromnex")
).resolve()


def _resolve_within(
    path: Union[str, Path],
    allowed_root: Union[str, Path] = DEFAULT_ALLOWED_ROOT,
) -> Path:
    root = Path(allowed_root).expanduser().resolve()
    candidate = Path(path).expanduser()
    absolute = candidate if candidate.is_absolute() else Path.cwd() / candidate
    current = absolute
    while True:
        if current.is_symlink():
            raise ValueError(f"path uses a symlink: {current}")
        if current == current.parent:
            break
        current = current.parent
    resolved = candidate.resolve(strict=False)
    if resolved != root and root not in resolved.parents:
        raise ValueError(f"path escapes allowed root {root}: {candidate}")

    current = resolved
    while current != root and root in current.parents:
        if current.is_symlink():
            raise ValueError(f"path uses a symlink: {current}")
        current = current.parent
    if resolved.is_symlink():
        raise ValueError(f"path uses a symlink: {resolved}")
    return resolved


def validate_input_file(
    path: Union[str, Path],
    allowed_root: Union[str, Path] = DEFAULT_ALLOWED_ROOT,
) -> Path:
    resolved = _resolve_within(path, allowed_root)
    if not resolved.is_file():
        raise ValueError(f"input file does not exist: {resolved}")
    return resolved


def validate_output_file(
    path: Union[str, Path],
    allowed_root: Union[str, Path] = DEFAULT_ALLOWED_ROOT,
) -> Path:
    return _resolve_within(path, allowed_root)


def validate_output_directory(
    path: Union[str, Path],
    allowed_root: Union[str, Path] = DEFAULT_ALLOWED_ROOT,
) -> Path:
    resolved = _resolve_within(path, allowed_root)
    if resolved.exists() and not resolved.is_dir():
        raise ValueError(f"output directory is not a directory: {resolved}")
    return resolved


def validate_model_archive(
    path: Union[str, Path],
    allowed_root: Union[str, Path] = DEFAULT_ALLOWED_ROOT,
) -> Path:
    archive = validate_input_file(path, allowed_root)
    if not tarfile.is_tarfile(archive):
        raise ValueError(f"model artifact is not a tar archive: {archive}")
    with tarfile.open(archive, "r:*") as handle:
        _validate_members(handle.getmembers())
    return archive


def _validate_members(members: Iterable[tarfile.TarInfo]) -> None:
    for member in members:
        name = member.name.replace("\\", "/")
        parts = Path(name).parts
        if name.startswith("/") or ".." in parts:
            raise ValueError(f"unsafe archive member: {member.name}")
        if member.issym() or member.islnk():
            raise ValueError(f"unsafe archive link member: {member.name}")
