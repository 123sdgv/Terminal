"""Deterministic portable-release manifests for Private AI Terminal."""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable

IGNORED_PARTS = frozenset(
    {
        ".git",
        ".venv",
        ".venv-linux",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "private_ai_terminal.egg-info",
        "wheelhouse",
        "release_output",
    }
)
RUNTIME_FILENAMES = frozenset({".env"})
RUNTIME_SUFFIXES = (".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".sqlite3-journal")
MANIFEST_FORMAT = "V42_DIST_RELEASE_MANIFEST_V1"
RELEASE_INFO_FORMAT = "V42_DIST_RELEASE_INFO_V1"


@dataclass(frozen=True)
class FileDigest:
    path: str
    bytes: int
    sha256: str


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_runtime_file(relative: Path) -> bool:
    if relative.as_posix() in RUNTIME_FILENAMES:
        return True
    if relative.parts and relative.parts[0] == "data":
        return relative.as_posix() != "data/.gitkeep"
    lowered = relative.name.lower()
    return lowered.endswith(RUNTIME_SUFFIXES)


def iter_portable_source_files(root: Path) -> Iterable[Path]:
    """Yield release-safe source files in deterministic order."""

    root = root.resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part in IGNORED_PARTS for part in relative.parts):
            continue
        if _is_runtime_file(relative):
            continue
        if relative.name.endswith(".log") and relative.parent == Path("."):
            continue
        yield path


def build_file_manifest(root: Path, *, prefix: str = "") -> list[FileDigest]:
    rows: list[FileDigest] = []
    for path in iter_portable_source_files(root):
        relative = path.relative_to(root).as_posix()
        archive_path = f"{prefix.rstrip('/')}/{relative}" if prefix else relative
        rows.append(FileDigest(path=archive_path, bytes=path.stat().st_size, sha256=sha256_file(path)))
    return rows


def manifest_digest(rows: Iterable[FileDigest]) -> str:
    digest = hashlib.sha256()
    for row in sorted(rows, key=lambda item: item.path):
        digest.update(row.path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(row.bytes).encode("ascii"))
        digest.update(b"\0")
        digest.update(row.sha256.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def validate_release_directory(root: Path) -> dict[str, object]:
    """Validate every release file against RELEASE_MANIFEST.json."""

    root = root.resolve()
    manifest_path = root / "RELEASE_MANIFEST.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    failures: list[dict[str, object]] = []
    listed_paths: set[str] = set()
    for item in payload.get("files", []):
        relative = Path(str(item["path"]))
        listed_paths.add(relative.as_posix())
        if relative.is_absolute() or ".." in relative.parts:
            failures.append({"path": str(relative), "error": "unsafe_path"})
            continue
        path = root / relative
        if not path.is_file():
            failures.append({"path": relative.as_posix(), "error": "missing"})
            continue
        actual_size = path.stat().st_size
        actual_sha = sha256_file(path)
        if actual_size != int(item["bytes"]):
            failures.append({"path": relative.as_posix(), "error": "size", "actual": actual_size})
        elif actual_sha != str(item["sha256"]):
            failures.append({"path": relative.as_posix(), "error": "sha256", "actual": actual_sha})
    actual_paths = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path != manifest_path
    }
    for extra in sorted(actual_paths - listed_paths):
        failures.append({"path": extra, "error": "unlisted_extra"})
    return {
        "status": "passed" if not failures else "failed",
        "file_count": len(payload.get("files", [])),
        "failures": failures,
        "manifest_sha256": sha256_file(manifest_path),
    }


def write_deterministic_zip(source_root: Path, output_path: Path) -> None:
    """Write a stable ZIP without absolute paths or current timestamps."""

    source_root = source_root.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(item for item in source_root.rglob("*") if item.is_file()):
            relative = path.relative_to(source_root).as_posix()
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o644 & 0xFFFF) << 16
            archive.writestr(info, path.read_bytes())
