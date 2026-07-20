"""Runtime repository for filesystem health checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class RuntimeRepository:
    """Reads local runtime facts without creating business data."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def describe_runtime_storage(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "data_dir_configured": str(self._data_dir),
            "migration": "20260625_0002_m03_space_tree_settings_prompts",
        }
