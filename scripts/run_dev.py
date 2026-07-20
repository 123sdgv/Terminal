"""Start the local development server."""

from __future__ import annotations

import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from private_ai_terminal.api.config import load_settings


if __name__ == "__main__":
    settings = load_settings()
    uvicorn.run(
        "private_ai_terminal.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.app_env == "development",
        log_level=settings.log_level.lower(),
    )
