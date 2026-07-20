"""M16 downgrade policy helpers for compression worker failures."""

from __future__ import annotations

from typing import Any

DOWNGRADE_REASONS = {
    "timeout",
    "invalid_json",
    "json_repair_failed",
    "schema_reject",
    "active_memory_forbidden",
    "raw_export_flag_forbidden",
    "think_output_forbidden",
    "permission_or_risk_judgment_forbidden",
    "fabricated_or_missing_sources",
    "source_missing",
}
FALLBACK_STRATEGIES = {
    "use_raw_results",
    "switch_cheap_model",
    "core_model_raw_compression_failed",
    "skip_compression",
}


class CompressionDowngradeService:
    """Centralizes safe downgrade decisions without letting the worker decide risk."""

    def choose(
        self,
        *,
        reason: str,
        configured_strategy: str = "skip_compression",
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        fallback = configured_strategy if configured_strategy in FALLBACK_STRATEGIES else "skip_compression"
        safe_reason = reason if reason in DOWNGRADE_REASONS else "schema_reject"
        return {
            "downgraded": True,
            "downgrade_reason": safe_reason,
            "fallback_strategy": fallback,
            "details": details or {},
        }
