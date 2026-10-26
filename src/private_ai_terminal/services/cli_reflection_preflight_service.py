"""Approved-only Reflection preflight for structured CLI orchestration."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.reflection_service import ReflectionService


class CliReflectionPreflightService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def evaluate(
        self,
        *,
        action: str,
        task_summary: str,
        space_id: str,
        project_id: str | None,
        relative_path: str | None,
        request_id: str | None,
    ) -> dict[str, Any]:
        if not self._settings.cli_reflection_preflight_enabled:
            return self._disabled()
        context: dict[str, Any] = {
            "space_id": space_id,
            "tool_name": "terminal_cli_engine",
        }
        for key, value in (
            ("project_id", project_id),
            ("device_id", self._settings.cli_reflection_device_id),
            ("os_family", self._settings.cli_reflection_os_family),
            ("shell_family", self._settings.cli_reflection_shell_family),
        ):
            if value:
                context[key] = value
        if relative_path:
            context["path"] = relative_path.replace("\\", "/")
        signals: dict[str, Any] = {
            "command": action,
            "content": task_summary,
            "tool": "terminal_cli_engine",
        }
        if relative_path:
            signals["path"] = relative_path.replace("\\", "/")
        result = ReflectionService(self._settings).match(
            context=context,
            signals=signals,
            limit=5,
            request_id=request_id,
        )
        envelope = {
            "contract": "v42-cli-reflection-preflight-v1",
            "matched_lesson_ids": [item["lesson_id"] for item in result["matches"]],
            "matched_count": result["matched_count"],
            "approved_only": True,
            "deterministic": True,
            "permission_grant": False,
            "content_forwarded_to_runtime": False,
        }
        encoded = json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")
        envelope["constraint_sha256"] = hashlib.sha256(encoded).hexdigest()
        return {**envelope, "matches": result["matches"]}

    @staticmethod
    def metadata(preflight: dict[str, Any]) -> dict[str, Any]:
        return {
            key: preflight[key]
            for key in (
                "contract",
                "matched_lesson_ids",
                "matched_count",
                "approved_only",
                "deterministic",
                "permission_grant",
                "content_forwarded_to_runtime",
                "constraint_sha256",
            )
        }

    @staticmethod
    def _disabled() -> dict[str, Any]:
        envelope = {
            "contract": "v42-cli-reflection-preflight-v1",
            "matched_lesson_ids": [],
            "matched_count": 0,
            "approved_only": True,
            "deterministic": True,
            "permission_grant": False,
            "content_forwarded_to_runtime": False,
            "disabled": True,
        }
        encoded = json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return {**envelope, "constraint_sha256": hashlib.sha256(encoded).hexdigest(), "matches": []}
