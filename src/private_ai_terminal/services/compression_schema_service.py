"""M16 JSON parsing and schema validation for compression worker outputs."""

from __future__ import annotations

import json
from typing import Any

COMPRESSION_TASK_TYPES = {
    "search_result_compression",
    "chat_short_summary",
    "title_generation",
    "tag_generation",
    "memory_candidate_generation",
}
COMPRESSION_RUNTIME_ROLES = {
    "search_compressor",
    "chat_short_summary",
    "title_generator",
    "tag_generator",
    "memory_candidate_generator",
    "system_organizer",
}
FORBIDDEN_DECISION_KEYS = {
    "risk_level",
    "permission_decision",
    "requires_permission",
    "allowed",
    "decision",
    "requires_confirmation",
}


class CompressionSchemaService:
    """Validates worker output; it does not make permission or risk decisions."""

    def parse_with_single_repair(self, raw_output: str, *, repair_limit: int = 1) -> tuple[dict[str, Any] | None, int, str | None]:
        if "<think" in raw_output.lower() or "</think" in raw_output.lower():
            return None, 0, "think_output_forbidden"
        try:
            parsed = json.loads(raw_output)
            if not isinstance(parsed, dict):
                return None, 0, "schema_reject"
            return parsed, 0, None
        except json.JSONDecodeError:
            if repair_limit < 1:
                return None, 0, "invalid_json"
            repaired = self._repair_json_text(raw_output)
            if repaired is None:
                return None, 1, "json_repair_failed"
            try:
                parsed = json.loads(repaired)
                if not isinstance(parsed, dict):
                    return None, 1, "schema_reject"
                return parsed, 1, None
            except json.JSONDecodeError:
                return None, 1, "json_repair_failed"

    def validate(
        self,
        *,
        task_type: str,
        parsed_output: dict[str, Any],
        source_refs: list[str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        source_refs = [str(ref) for ref in (source_refs or [])]
        report: dict[str, Any] = {
            "task_type": task_type,
            "schema_valid": False,
            "reliable": False,
            "missing_info": [],
            "uncertain_or_conflicting": [],
            "warnings": [],
            "source_refs_expected": source_refs,
            "source_refs_used": [],
            "forced_overrides": {},
            "reject_reason": None,
        }
        forbidden = self._contains_forbidden_decision_keys(parsed_output)
        if forbidden:
            report["reject_reason"] = "permission_or_risk_judgment_forbidden"
            report["warnings"].append(f"Worker output contained forbidden decision key: {forbidden}")
            return {}, report
        if task_type == "search_result_compression":
            return self._validate_search_result(parsed_output, source_refs, report)
        if task_type == "chat_short_summary":
            return self._validate_chat_summary(parsed_output, report)
        if task_type == "title_generation":
            return self._validate_title(parsed_output, report)
        if task_type == "tag_generation":
            return self._validate_tags(parsed_output, report)
        if task_type == "memory_candidate_generation":
            return self._validate_candidate_memory(parsed_output, report)
        report["reject_reason"] = "schema_reject"
        return {}, report

    def _validate_search_result(
        self,
        output: dict[str, Any],
        source_refs: list[str],
        report: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        required = [
            "compressed_context_for_main_model",
            "key_facts",
            "sources_used",
            "duplicate_sources",
            "uncertain_or_conflicting",
            "missing_info",
            "warnings",
        ]
        if any(key not in output for key in required):
            report["reject_reason"] = "schema_reject"
            return {}, report
        sources_used = [str(item) for item in output.get("sources_used") or []]
        report["source_refs_used"] = sources_used
        missing = [ref for ref in source_refs if ref not in sources_used]
        if missing:
            report["reject_reason"] = "source_missing"
            report["warnings"].append("Compression omitted one or more required source refs.")
            report["missing_sources"] = missing
            return {}, report
        sanitized = {
            "compressed_context_for_main_model": str(output.get("compressed_context_for_main_model") or ""),
            "key_facts": list(output.get("key_facts") or []),
            "sources_used": sources_used,
            "duplicate_sources": list(output.get("duplicate_sources") or []),
            "uncertain_or_conflicting": list(output.get("uncertain_or_conflicting") or []),
            "missing_info": list(output.get("missing_info") or []),
            "warnings": list(output.get("warnings") or []),
        }
        report["missing_info"] = sanitized["missing_info"]
        report["uncertain_or_conflicting"] = sanitized["uncertain_or_conflicting"]
        report["schema_valid"] = True
        report["reliable"] = True
        return sanitized, report

    def _validate_chat_summary(self, output: dict[str, Any], report: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        summary = output.get("summary") or output.get("chat_short_summary")
        if not isinstance(summary, str) or not summary.strip():
            report["reject_reason"] = "schema_reject"
            return {}, report
        sanitized = {
            "summary": summary.strip(),
            "message_refs_used": list(output.get("message_refs_used") or []),
            "missing_info": list(output.get("missing_info") or []),
            "uncertain_or_conflicting": list(output.get("uncertain_or_conflicting") or []),
            "warnings": list(output.get("warnings") or []),
        }
        report["schema_valid"] = True
        report["reliable"] = True
        return sanitized, report

    def _validate_title(self, output: dict[str, Any], report: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        title = output.get("title")
        if not isinstance(title, str) or not title.strip():
            report["reject_reason"] = "schema_reject"
            return {}, report
        report["schema_valid"] = True
        report["reliable"] = True
        return {"title": title.strip()[:160], "warnings": list(output.get("warnings") or [])}, report

    def _validate_tags(self, output: dict[str, Any], report: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        tags = output.get("tags")
        if not isinstance(tags, list):
            report["reject_reason"] = "schema_reject"
            return {}, report
        clean = [str(tag).strip() for tag in tags if str(tag).strip()]
        report["schema_valid"] = True
        report["reliable"] = True
        return {"tags": clean[:20], "warnings": list(output.get("warnings") or [])}, report

    def _validate_candidate_memory(self, output: dict[str, Any], report: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        candidate = output.get("candidate_memory")
        if not isinstance(candidate, dict):
            report["reject_reason"] = "schema_reject"
            return {}, report
        if candidate.get("status") == "active":
            report["reject_reason"] = "active_memory_forbidden"
            report["forced_overrides"]["status"] = "candidate"
            return {}, report
        if output.get("must_not_export_raw") is False or candidate.get("must_not_export_raw") is False:
            report["reject_reason"] = "raw_export_flag_forbidden"
            report["forced_overrides"]["must_not_export_raw"] = True
            return {}, report
        title = str(candidate.get("title") or "").strip()
        summary = str(candidate.get("summary") or "").strip()
        if not title or not summary:
            report["reject_reason"] = "schema_reject"
            return {}, report
        sanitized = {
            "candidate_memory": {
                "title": title[:200],
                "summary": summary,
                "status": "candidate",
                "must_not_export_raw": True,
            },
            "must_not_export_raw": True,
        }
        report["forced_overrides"]["status"] = "candidate"
        report["forced_overrides"]["must_not_export_raw"] = True
        report["schema_valid"] = True
        report["reliable"] = True
        return sanitized, report

    def _repair_json_text(self, raw_output: str) -> str | None:
        start = raw_output.find("{")
        end = raw_output.rfind("}")
        if start < 0 or end <= start:
            return None
        return raw_output[start : end + 1]

    def _contains_forbidden_decision_keys(self, value: Any) -> str | None:
        if isinstance(value, dict):
            for key, nested in value.items():
                if str(key) in FORBIDDEN_DECISION_KEYS:
                    return str(key)
                found = self._contains_forbidden_decision_keys(nested)
                if found:
                    return found
        elif isinstance(value, list):
            for item in value:
                found = self._contains_forbidden_decision_keys(item)
                if found:
                    return found
        return None
