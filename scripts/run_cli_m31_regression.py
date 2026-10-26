"""Run the complete backend regression in isolated pytest processes.

Some third-party TestClient/plugin combinations can leave worker threads alive
when the entire suite shares one interpreter. Running each test module in a fresh
process keeps the release check deterministic and gives every module a timeout.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_ROOT = ROOT / "tests"
PROCESS_TIMEOUT_SECONDS = 180


def _environment() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _terminate_tree(process: subprocess.Popen[object]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return


def _run(args: list[str], *, label: str) -> None:
    print(f"\n[RUN] {label}", flush=True)
    kwargs: dict[str, object] = {
        "cwd": ROOT,
        "env": _environment(),
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    process = subprocess.Popen(args, **kwargs)
    try:
        return_code = process.wait(timeout=PROCESS_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        _terminate_tree(process)
        process.wait(timeout=30)
        print(f"[TIMEOUT] {label} exceeded {PROCESS_TIMEOUT_SECONDS}s.", file=sys.stderr, flush=True)
        raise SystemExit(124)
    if return_code != 0:
        raise SystemExit(return_code)


def main() -> int:
    tests = sorted(TEST_ROOT.glob("test_*.py"))
    if not tests:
        print("No test files were found.", file=sys.stderr)
        return 2

    _run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-W",
            "error",
            "tests/test_cli_phase2_protocol.py",
            "tests/test_cli_m31_runtime.py",
        ],
        label="M31 protocol and runtime tests with warnings treated as errors",
    )

    for index, path in enumerate(tests, start=1):
        relative = str(path.relative_to(ROOT))
        _run(
            [sys.executable, "-m", "pytest", "-q", relative],
            label=f"Regression module {index}/{len(tests)}: {path.name}",
        )

    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=ROOT,
        env=_environment(),
        text=True,
        capture_output=True,
        check=False,
        timeout=PROCESS_TIMEOUT_SECONDS,
    )
    if collected.returncode != 0:
        sys.stdout.write(collected.stdout)
        sys.stderr.write(collected.stderr)
        return collected.returncode
    count_line = next((line for line in reversed(collected.stdout.splitlines()) if "collected" in line), "")
    print("\nCLI_M31_GROUPED_REGRESSION_OK")
    if count_line:
        print(count_line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
