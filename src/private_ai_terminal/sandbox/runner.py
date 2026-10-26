"""Standard-library-only constrained Python runner used by SANDBOX01.

This is a policy-enforcement subprocess, not a container or VM.  It combines an
isolated interpreter, a minimal environment, a Python audit hook, path checks,
and POSIX resource limits when available.  Windows honestly reports the absence
of Job Object hard CPU/memory limits through the execution plan.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except (OSError, ValueError):
        return False


def _install_limits(cpu_seconds: int, memory_bytes: int, output_bytes: int) -> bool:
    try:
        import resource
    except ImportError:
        return False
    limits = [
        (resource.RLIMIT_CPU, (max(1, cpu_seconds), max(1, cpu_seconds) + 1)),
        (resource.RLIMIT_FSIZE, (output_bytes, output_bytes)),
        (resource.RLIMIT_NOFILE, (64, 64)),
    ]
    if hasattr(resource, "RLIMIT_AS"):
        limits.append((resource.RLIMIT_AS, (memory_bytes, memory_bytes)))
    if hasattr(resource, "RLIMIT_NPROC"):
        limits.append((resource.RLIMIT_NPROC, (1, 1)))
    for key, value in limits:
        try:
            resource.setrlimit(key, value)
        except (OSError, ValueError):
            pass
    return True


def main() -> int:
    if len(sys.argv) != 6:
        print("SANDBOX01 runner argument error", file=sys.stderr)
        return 125
    script_path = Path(sys.argv[1]).resolve()
    run_root = Path(sys.argv[2]).resolve()
    cpu_seconds = int(sys.argv[3])
    memory_bytes = int(sys.argv[4])
    output_bytes = int(sys.argv[5])
    input_root = (run_root / "inputs").resolve()
    allowed_read_roots = [run_root, Path(sys.base_prefix).resolve(), Path(sys.prefix).resolve()]
    blocked_events = {
        "subprocess.Popen", "os.system", "os.posix_spawn", "os.spawn", "pty.spawn",
        "socket.__new__", "socket.connect", "socket.bind", "socket.getaddrinfo",
        "ctypes.dlopen", "ctypes.dlsym", "ctypes.call_function", "winreg.OpenKey",
    }

    def audit(event: str, args: tuple[object, ...]) -> None:
        if event in blocked_events or event.startswith("socket.") or event.startswith("subprocess."):
            raise PermissionError(f"SANDBOX01 denied audit event: {event}")
        if event in {"os.chdir", "os.fchdir"}:
            target = Path(args[0]) if args and isinstance(args[0], (str, bytes, os.PathLike)) else run_root
            if not _inside(target, run_root):
                raise PermissionError("SANDBOX01 denied directory change outside run root")
        if event == "open" and args:
            raw = args[0]
            if isinstance(raw, int):
                return
            if not isinstance(raw, (str, bytes, os.PathLike)):
                raise PermissionError("SANDBOX01 denied unknown file target")
            path = Path(raw)
            if not path.is_absolute():
                path = (Path.cwd() / path)
            mode = str(args[1]) if len(args) > 1 else "r"
            writing = any(flag in mode for flag in ("w", "a", "x", "+"))
            if writing:
                if not _inside(path, run_root) or _inside(path, input_root):
                    raise PermissionError("SANDBOX01 denied write outside output root or into read-only inputs")
            elif not any(_inside(path, root) for root in allowed_read_roots):
                raise PermissionError("SANDBOX01 denied read outside run root and interpreter libraries")

    sys.addaudithook(audit)
    hard_limits = _install_limits(cpu_seconds, memory_bytes, output_bytes)
    os.chdir(run_root)
    source = script_path.read_text(encoding="utf-8")
    namespace = {
        "__name__": "__main__",
        "__file__": str(script_path),
        "__package__": None,
        "SANDBOX01_RUNTIME": {"policy_version": "v42-sandbox01-v1", "hard_resource_limits": hard_limits},
    }
    try:
        exec(compile(source, str(script_path), "exec"), namespace, namespace)
    except SystemExit as exc:
        return int(exc.code or 0) if isinstance(exc.code, int) else 1
    except BaseException as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
