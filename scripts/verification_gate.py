"""Read-only, machine-readable verification gate for the backend repository."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterable

STAGE = "V42-BE-VERIFY-01-R1"
REPORT_FORMAT = "V42_VERIFICATION_REPORT_V1"
DEFAULT_STEPS = ("format", "static", "compile", "pytest")
VALID_STEPS = frozenset(DEFAULT_STEPS)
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
    }
)


@dataclass(frozen=True)
class FileState:
    size: int
    sha256: str


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def iter_managed_files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part in IGNORED_PARTS for part in relative.parts):
            continue
        yield path


def repository_fingerprint(root: Path) -> dict[str, FileState]:
    return {
        path.relative_to(root).as_posix(): FileState(size=path.stat().st_size, sha256=sha256_file(path))
        for path in iter_managed_files(root)
    }


def compare_fingerprints(before: dict[str, FileState], after: dict[str, FileState]) -> dict[str, list[str]]:
    before_paths = set(before)
    after_paths = set(after)
    changed = sorted(path for path in before_paths & after_paths if before[path] != after[path])
    return {
        "added": sorted(after_paths - before_paths),
        "removed": sorted(before_paths - after_paths),
        "changed": changed,
    }


def fingerprint_digest(fingerprint: dict[str, FileState]) -> str:
    digest = hashlib.sha256()
    for path, state in sorted(fingerprint.items()):
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(state.size).encode("ascii"))
        digest.update(b"\0")
        digest.update(state.sha256.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _base_step(name: str, started_at: str, started: float) -> dict[str, Any]:
    return {
        "name": name,
        "started_at": started_at,
        "finished_at": utc_now(),
        "duration_seconds": round(time.monotonic() - started, 6),
    }


def run_command_step(
    name: str,
    command: list[str],
    *,
    root: Path,
    environment: dict[str, str],
) -> dict[str, Any]:
    started_at = utc_now()
    started = time.monotonic()
    stdout_fd, stdout_name = tempfile.mkstemp(prefix="v42-verify-stdout-", suffix=".log")
    stderr_fd, stderr_name = tempfile.mkstemp(prefix="v42-verify-stderr-", suffix=".log")
    os.close(stdout_fd)
    os.close(stderr_fd)
    stdout_path = Path(stdout_name)
    stderr_path = Path(stderr_name)
    try:
        with stdout_path.open("wb") as stdout_handle, stderr_path.open("wb") as stderr_handle:
            completed = subprocess.run(
                command,
                cwd=root,
                env=environment,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=stdout_handle,
                stderr=stderr_handle,
            )
        stdout = stdout_path.read_text(encoding="utf-8", errors="replace")
        stderr = stderr_path.read_text(encoding="utf-8", errors="replace")
    finally:
        for temporary in (stdout_path, stderr_path):
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
    result = _base_step(name, started_at, started)
    result.update(
        {
            "status": "passed" if completed.returncode == 0 else "failed",
            "exit_code": completed.returncode,
            "command": command,
            "stdout": stdout,
            "stderr": stderr,
        }
    )
    return result


def run_compile_step(root: Path) -> dict[str, Any]:
    started_at = utc_now()
    started = time.monotonic()
    failures: list[dict[str, str]] = []
    compiled = 0
    for base in (root / "src", root / "tests", root / "scripts"):
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            if any(part in IGNORED_PARTS for part in path.relative_to(root).parts):
                continue
            try:
                source = path.read_text(encoding="utf-8-sig")
                compile(source, str(path), "exec", dont_inherit=True)
                compiled += 1
            except (OSError, SyntaxError, UnicodeError) as exc:
                failures.append({"path": path.relative_to(root).as_posix(), "error": str(exc)})
    result = _base_step("compile", started_at, started)
    result.update(
        {
            "status": "passed" if not failures else "failed",
            "exit_code": 0 if not failures else 1,
            "compiled_files": compiled,
            "failures": failures,
            "stdout": f"Compiled {compiled} Python files in memory.\n" if not failures else "",
            "stderr": "\n".join(f"{item['path']}: {item['error']}" for item in failures),
        }
    )
    return result


def ensure_report_outside_root(report_path: Path, root: Path) -> None:
    root_resolved = root.resolve()
    report_resolved = report_path.resolve()
    if report_resolved == root_resolved or report_resolved.is_relative_to(root_resolved):
        raise ValueError("verification report must be written outside the project root")


def run_verification(
    root: Path,
    *,
    steps: tuple[str, ...] = DEFAULT_STEPS,
    pytest_args: tuple[str, ...] = (),
    command_runner: Callable[..., dict[str, Any]] = run_command_step,
) -> dict[str, Any]:
    root = root.resolve()
    unknown = sorted(set(steps) - VALID_STEPS)
    if unknown:
        raise ValueError(f"unknown verification steps: {', '.join(unknown)}")
    if len(set(steps)) != len(steps):
        raise ValueError("verification steps must not contain duplicates")

    started_at = utc_now()
    started = time.monotonic()
    before = repository_fingerprint(root)
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"

    results: list[dict[str, Any]] = []
    for name in steps:
        if name == "format":
            results.append(command_runner(name, [sys.executable, "scripts/check_format.py"], root=root, environment=environment))
        elif name == "static":
            results.append(command_runner(name, [sys.executable, "scripts/static_check.py"], root=root, environment=environment))
        elif name == "compile":
            results.append(run_compile_step(root))
        elif name == "pytest":
            command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *pytest_args]
            results.append(command_runner(name, command, root=root, environment=environment))

    after = repository_fingerprint(root)
    before_digest = fingerprint_digest(before)
    after_digest = fingerprint_digest(after)
    mutations = compare_fingerprints(before, after)
    mutation_passed = not any(mutations.values())
    results.append(
        {
            "name": "read_only_guard",
            "status": "passed" if mutation_passed else "failed",
            "exit_code": 0 if mutation_passed else 1,
            "added": mutations["added"],
            "removed": mutations["removed"],
            "changed": mutations["changed"],
            "before_tree_sha256": before_digest,
            "after_tree_sha256": after_digest,
        }
    )
    passed = all(item["status"] == "passed" for item in results)
    return {
        "format": REPORT_FORMAT,
        "stage": STAGE,
        "status": "passed" if passed else "failed",
        "started_at": started_at,
        "finished_at": utc_now(),
        "duration_seconds": round(time.monotonic() - started, 6),
        "project_root": str(root),
        "python": {
            "executable": sys.executable,
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "requested_steps": list(steps),
        "pytest_args": list(pytest_args),
        "managed_file_count": len(before),
        "managed_tree_sha256": before_digest,
        "steps": results,
    }


def write_report(report: dict[str, Any], path: Path, *, root: Path) -> None:
    ensure_report_outside_root(path, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
