"""Command-line entry point for the V42 read-only backend verification gate."""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.verification_gate import DEFAULT_STEPS, STAGE, run_verification, write_report


def _default_report_path() -> Path:
    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    return Path(tempfile.gettempdir()) / f"V42_BE_VERIFY01_R1_REPORT_{timestamp}.json"


def _parse_steps(raw: str) -> tuple[str, ...]:
    steps = tuple(item.strip() for item in raw.split(",") if item.strip())
    if not steps:
        raise argparse.ArgumentTypeError("at least one verification step is required")
    return steps


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the read-only V42 backend verification gate.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Project root to verify.")
    parser.add_argument("--report", type=Path, default=None, help="JSON report path outside the project root.")
    parser.add_argument("--steps", type=_parse_steps, default=DEFAULT_STEPS, help="Comma-separated steps: format,static,compile,pytest.")
    parser.add_argument("--pytest-arg", action="append", default=[], help="Additional pytest argument; may be repeated.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = args.root.resolve()
    report_path = (args.report or _default_report_path()).resolve()
    report = run_verification(root, steps=tuple(args.steps), pytest_args=tuple(args.pytest_arg))
    write_report(report, report_path, root=root)

    print(f"{STAGE}: {report['status'].upper()}")
    for step in report["steps"]:
        print(f"- {step['name']}: {step['status']}")
        stdout = step.get("stdout", "").strip()
        stderr = step.get("stderr", "").strip()
        if stdout:
            print(stdout)
        if stderr:
            print(stderr)
    print(f"Report: {report_path}")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
