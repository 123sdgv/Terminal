"""Command-line operations for installation, release, backup, and restore."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from private_ai_terminal.distribution.service import DistributionError, DistributionService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="private-ai-ops")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("doctor")
    subparsers.add_parser("first-run")

    backup = subparsers.add_parser("backup")
    backup.add_argument("--output-dir", type=Path, default=None)

    validate = subparsers.add_parser("validate-backup")
    validate.add_argument("package", type=Path)

    preflight = subparsers.add_parser("restore-preflight")
    preflight.add_argument("package", type=Path)

    restore = subparsers.add_parser("restore-offline")
    restore.add_argument("package", type=Path)
    restore.add_argument("--confirm-current-database", action="store_true")

    release = subparsers.add_parser("build-release")
    release.add_argument("--output-dir", type=Path, required=True)
    release.add_argument("--without-wheelhouse", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    service = DistributionService(args.project_root)
    try:
        if args.command == "doctor":
            payload = service.inspect()
            exit_code = 0 if payload["status"] == "ready" else 2
        elif args.command == "first-run":
            payload = service.first_run()
            exit_code = 0
        elif args.command == "backup":
            payload = service.backup(args.output_dir)
            exit_code = 0
        elif args.command == "validate-backup":
            payload = service.validate_backup(args.package)
            exit_code = 0
        elif args.command == "restore-preflight":
            payload = service.restore_preflight(args.package)
            exit_code = 0
        elif args.command == "restore-offline":
            payload = service.restore_offline(
                args.package,
                confirm_current_database=args.confirm_current_database,
            )
            exit_code = 0
        else:
            payload = service.build_release(
                args.output_dir,
                include_wheelhouse=not args.without_wheelhouse,
            )
            exit_code = 0
    except DistributionError as exc:
        payload = {"status": "failed", "error": {"code": exc.code, "message": exc.public_message}}
        exit_code = 1
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
