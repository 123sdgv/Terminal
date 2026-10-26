"""Product launcher for development and production backend modes."""

from __future__ import annotations

import argparse
import json

import uvicorn

from private_ai_terminal.api.config import load_settings
from private_ai_terminal.services.cli_doctor_service import CliDoctorService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="private-ai-terminal-launcher")
    parser.add_argument("--mode", choices=("development", "production", "doctor"), default="development")
    args = parser.parse_args(argv)
    settings = load_settings()
    report = CliDoctorService(settings).inspect()["cli_doctor"]
    if args.mode == "doctor":
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if report["status"] == "ready" else 2
    if args.mode == "production":
        if not settings.is_production:
            raise SystemExit("PTA-CLI-LAUNCH-1001: PTA_APP_ENV must be production for production mode.")
        if report["status"] != "ready":
            raise SystemExit("PTA-CLI-LAUNCH-1002: CLI doctor is blocked; resolve the reported checks first.")
    uvicorn.run(
        "private_ai_terminal.main:app",
        host=settings.host,
        port=settings.port,
        reload=args.mode == "development",
        log_level=settings.log_level.lower(),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
