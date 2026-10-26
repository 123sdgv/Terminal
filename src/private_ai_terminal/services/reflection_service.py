"""REFLECT-01 scoped, reviewable error-memory contracts.

The first reflection contract deliberately reuses the sealed memory-card,
link, activation, audit, and Pending Change primitives.  It does not add a new
database migration and it never auto-approves a lesson.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import new_id, utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.redaction_service import RedactionService

REFLECTION_CONTRACT = "v42-reflection-v1"
REFLECTION_TAG = "reflection"
LIFECYCLE_TO_CARD_STATUS = {
    "captured": "candidate",
    "candidate": "candidate",
    "approved": "active",
    "retired": "deprecated",
}
CARD_STATUS_TO_LIFECYCLE = {
    "candidate": "candidate",
    "active": "approved",
    "deprecated": "retired",
    "archived": "retired",
}
SOURCE_SIGNALS = {
    "manual",
    "tool_error",
    "validation_failure",
    "user_correction",
    "edit_reversal",
    "review",
}
TRIGGER_KINDS = {"literal", "regex"}
TRIGGER_FIELDS = {"command", "error", "path", "content", "tool", "any"}
SCOPE_SCALAR_FIELDS = {
    "device_id",
    "os_family",
    "shell_family",
    "project_id",
    "space_id",
    "tool_name",
}
MAX_REFLECTION_CARDS = 500
MAX_TRIGGERS = 20
MAX_TRIGGER_LENGTH = 240
MAX_SCOPE_GLOBS = 20
MAX_TEXT_LENGTH = 8000


class ReflectionService:
    """Capture candidates, require approval, and match exact scoped lessons."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._redaction = RedactionService()

    def capture_candidate(
        self,
        *,
        title: str,
        lesson: str,
        symptom: str,
        root_cause: str,
        correction: str,
        prevention: str,
        scope: dict[str, Any],
        triggers: list[dict[str, Any]],
        source_signal: str,
        confidence: float | None,
        weight: int,
        evidence: dict[str, Any] | None,
        actor_type: str,
        actor_id: str | None,
        request_context: RequestContext,
        request_id: str | None,
    ) -> dict[str, Any]:
        normalized_title = self._required_text(title, "title", max_length=300)
        normalized_lesson = self._required_text(lesson, "lesson", max_length=2000)
        normalized_symptom = self._optional_text(symptom, "symptom")
        normalized_root_cause = self._optional_text(root_cause, "root_cause")
        normalized_correction = self._optional_text(correction, "correction")
        normalized_prevention = self._required_text(prevention, "prevention", max_length=3000)
        normalized_scope = self._normalize_scope(scope)
        normalized_triggers = self._normalize_triggers(triggers)
        normalized_source_signal = str(source_signal or "manual").strip().casefold()
        if normalized_source_signal not in SOURCE_SIGNALS:
            raise AppError("PTA-REFLECT-SIGNAL-1001", "Invalid reflection source_signal.", 400)
        if confidence is not None and not 0 <= confidence <= 1:
            raise AppError("PTA-REFLECT-CONFIDENCE-1001", "confidence must be between 0 and 1.", 400)
        if not 1 <= int(weight) <= 10:
            raise AppError("PTA-REFLECT-WEIGHT-1001", "weight must be between 1 and 10.", 400)

        redacted = self._redaction.redact_snapshot(
            {
                "title": normalized_title,
                "lesson": normalized_lesson,
                "symptom": normalized_symptom,
                "root_cause": normalized_root_cause,
                "correction": normalized_correction,
                "prevention": normalized_prevention,
                "scope": normalized_scope,
                "triggers": normalized_triggers,
                "evidence": evidence or {},
            },
            privacy_level="redacted_snapshot",
        )
        fingerprint = self._fingerprint(
            scope=dict(redacted["scope"]),
            triggers=list(redacted["triggers"]),
            lesson=str(redacted["lesson"]),
            prevention=str(redacted["prevention"]),
        )
        now = utc_now()

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            assert uow.alive_memory is not None
            assert uow.audit_logs is not None
            existing = self._find_by_fingerprint(uow, fingerprint)
            evidence_payload = self._evidence_payload(
                symptom=str(redacted["symptom"]),
                root_cause=str(redacted["root_cause"]),
                correction=str(redacted["correction"]),
                prevention=str(redacted["prevention"]),
                source_signal=normalized_source_signal,
                evidence=dict(redacted["evidence"]),
                request_context=request_context,
                request_id=request_id,
            )
            if existing is not None:
                before = self._public_lesson(existing, links=uow.memories.list_links(str(existing["id"])))
                metadata = dict(existing.get("metadata") or {})
                metadata["evidence_count"] = int(metadata.get("evidence_count") or 1) + 1
                metadata["last_evidence_at"] = now
                metadata["last_source_signal"] = normalized_source_signal
                updated = uow.memories.update_card(str(existing["id"]), metadata=metadata)
                link = uow.memories.create_link(
                    memory_card_id=str(existing["id"]),
                    link_type="source",
                    target_type="reflection_evidence",
                    target_id=new_id(),
                    relation=normalized_source_signal,
                    snapshot_title=str(redacted["symptom"])[:240],
                    snapshot_summary=str(redacted["correction"] or redacted["prevention"])[:500],
                    metadata=evidence_payload,
                )
                after = self._public_lesson(updated, links=uow.memories.list_links(str(existing["id"])))
                uow.audit_logs.insert_event(
                    log_type="memory_access_log",
                    action_type="reflection.candidate.evidence_added",
                    event_name="reflection.candidate.evidence_added.v1",
                    actor_type=actor_type,
                    actor_id=actor_id,
                    target_type="memory_cards",
                    target_id=str(existing["id"]),
                    scope_space_id=request_context.active_space_id,
                    risk_level="green",
                    decision="allow",
                    privacy_level="redacted_snapshot",
                    status="success",
                    request_id=request_id,
                    before=before,
                    after=after,
                    metadata={
                        "reflection_contract": REFLECTION_CONTRACT,
                        "auto_approved": False,
                        "permission_grant": False,
                        "deduplicated": True,
                    },
                )
                uow.commit()
                return {"reflection_lesson": after, "deduplicated": True, "auto_approved": False}

            metadata = {
                "reflection_contract": REFLECTION_CONTRACT,
                "lifecycle_status": "candidate",
                "scope": redacted["scope"],
                "triggers": redacted["triggers"],
                "symptom": redacted["symptom"],
                "root_cause": redacted["root_cause"],
                "correction": redacted["correction"],
                "prevention": redacted["prevention"],
                "source_signal": normalized_source_signal,
                "fingerprint": fingerprint,
                "evidence_count": 1,
                "hit_count": 0,
                "weight": int(weight),
                "auto_approved": False,
                "permission_grant": False,
                "created_from_scope": request_context.public_dict(),
                "created_at": now,
            }
            card = uow.memories.create_card(
                owner_scope="public_core",
                owner_space_id=None,
                owner_object_id=None,
                title=str(redacted["title"]),
                summary=str(redacted["lesson"]),
                content=str(redacted["prevention"]),
                status="candidate",
                card_type="rule",
                tags=[REFLECTION_TAG, "reflection_candidate"],
                visibility="core_ai_only",
                priority=int(weight),
                confidence=confidence,
                source_space_id=(
                    request_context.active_space_id if request_context.active_space_id != "space-root" else None
                ),
                created_by_actor_type=actor_type,
                created_by_actor_id=actor_id,
                metadata=metadata,
            )
            uow.alive_memory.update_memory_signal(
                str(card["id"]),
                signal_importance=int(weight),
                memory_life_state="candidate",
                protected_flag=False,
                dont_surface=True,
                why_remembered=str(redacted["prevention"]),
            )
            link = uow.memories.create_link(
                memory_card_id=str(card["id"]),
                link_type="source",
                target_type="reflection_evidence",
                target_id=new_id(),
                relation=normalized_source_signal,
                snapshot_title=str(redacted["symptom"])[:240],
                snapshot_summary=str(redacted["correction"] or redacted["prevention"])[:500],
                metadata=evidence_payload,
            )
            public = self._public_lesson(uow.memories.require_card(str(card["id"])), links=[link])
            uow.audit_logs.insert_event(
                log_type="mutation_log",
                action_type="reflection.candidate.capture",
                event_name="reflection.candidate.captured.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="memory_cards",
                target_id=str(card["id"]),
                scope_space_id=request_context.active_space_id,
                risk_level="green",
                decision="allow",
                privacy_level="redacted_snapshot",
                status="success",
                request_id=request_id,
                after=public,
                metadata={
                    "reflection_contract": REFLECTION_CONTRACT,
                    "auto_approved": False,
                    "permission_grant": False,
                },
            )
            uow.commit()
        return {"reflection_lesson": public, "deduplicated": False, "auto_approved": False}

    def list_lessons(
        self,
        *,
        lifecycle_status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        normalized_status = self._normalize_lifecycle_filter(lifecycle_status)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            cards = self._reflection_cards(uow)
            values = [
                self._public_lesson(card, links=uow.memories.list_links(str(card["id"])))
                for card in cards
                if normalized_status is None or self._lifecycle(card) == normalized_status
            ]
            uow.commit()
        start = max(0, int(offset))
        bounded = max(1, min(int(limit), 500))
        return {
            "reflection_lessons": values[start : start + bounded],
            "total": len(values),
            "contract": REFLECTION_CONTRACT,
        }

    def get_lesson(self, lesson_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            card = self._require_reflection_card(uow, lesson_id)
            value = self._public_lesson(card, links=uow.memories.list_links(lesson_id))
            uow.commit()
        return value

    def propose_approve(
        self,
        *,
        lesson_id: str,
        request_context: RequestContext,
        request_id: str | None,
    ) -> dict[str, Any]:
        lesson = self.get_lesson(lesson_id)
        if lesson["lifecycle_status"] != "candidate":
            raise AppError("PTA-REFLECT-STATE-1001", "Only candidate lessons can be approved.", 409)
        scope_space_id = self._pending_scope(lesson, request_context)
        return PendingChangeService(self._settings).propose_change(
            change_type="reflection_lesson.approve",
            target_type="memory_cards",
            target_id=lesson_id,
            operation="reflection_lesson.approve",
            scope_space_id=scope_space_id,
            actor_type=request_context.actor_type,
            actor_id=request_context.actor_id,
            before=lesson,
            proposed_after={**lesson, "lifecycle_status": "approved", "card_status": "active"},
            apply_payload={"reflection_lesson_id": lesson_id, "to_lifecycle_status": "approved"},
            idempotency_key=f"reflection.approve:{lesson_id}:{lesson['version']}",
            metadata={
                "reflection_contract": REFLECTION_CONTRACT,
                "formal_write_gateway": "perm01",
                "auto_approved": False,
                "permission_grant": False,
            },
            request_id=request_id,
            request_context=request_context,
        )

    def propose_retire(
        self,
        *,
        lesson_id: str,
        reason: str,
        request_context: RequestContext,
        request_id: str | None,
    ) -> dict[str, Any]:
        lesson = self.get_lesson(lesson_id)
        if lesson["lifecycle_status"] == "retired":
            raise AppError("PTA-REFLECT-STATE-1002", "Reflection lesson is already retired.", 409)
        normalized_reason = self._optional_text(reason, "reason", max_length=1000)
        scope_space_id = self._pending_scope(lesson, request_context)
        return PendingChangeService(self._settings).propose_change(
            change_type="reflection_lesson.retire",
            target_type="memory_cards",
            target_id=lesson_id,
            operation="reflection_lesson.retire",
            scope_space_id=scope_space_id,
            actor_type=request_context.actor_type,
            actor_id=request_context.actor_id,
            before=lesson,
            proposed_after={**lesson, "lifecycle_status": "retired", "card_status": "deprecated"},
            apply_payload={
                "reflection_lesson_id": lesson_id,
                "to_lifecycle_status": "retired",
                "reason": normalized_reason,
            },
            idempotency_key=f"reflection.retire:{lesson_id}:{lesson['version']}:{normalized_reason}",
            metadata={
                "reflection_contract": REFLECTION_CONTRACT,
                "formal_write_gateway": "perm01",
                "permission_grant": False,
                "reason": normalized_reason,
            },
            request_id=request_id,
            request_context=request_context,
        )

    def match(
        self,
        *,
        context: dict[str, Any],
        signals: dict[str, Any],
        limit: int = 5,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        normalized_context = self._normalize_match_context(context)
        normalized_signals = self._normalize_signals(signals)
        matched: list[dict[str, Any]] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            assert uow.audit_logs is not None
            for card in self._reflection_cards(uow):
                if self._lifecycle(card) != "approved":
                    continue
                metadata = dict(card.get("metadata") or {})
                scope = dict(metadata.get("scope") or {})
                if not self._scope_matches(scope, normalized_context):
                    continue
                trigger_matches = self._trigger_matches(
                    list(metadata.get("triggers") or []), normalized_signals
                )
                if not trigger_matches:
                    continue
                lesson = self._public_lesson(card, links=[])
                matched.append(
                    {
                        "lesson_id": lesson["id"],
                        "title": lesson["title"],
                        "lesson": lesson["lesson"],
                        "prevention": lesson["prevention"],
                        "weight": lesson["weight"],
                        "confidence": lesson["confidence"],
                        "scope": lesson["scope"],
                        "trigger_matches": trigger_matches,
                        "permission_grant": False,
                    }
                )
            matched.sort(
                key=lambda item: (
                    -int(item.get("weight") or 0),
                    -(float(item.get("confidence") or 0.0)),
                    str(item.get("lesson_id")),
                )
            )
            selected = matched[: max(1, min(int(limit), 20))]
            safe_input = self._redaction.redact_snapshot(
                {"context": normalized_context, "signals": normalized_signals},
                privacy_level="redacted_snapshot",
            )
            uow.audit_logs.insert_event(
                log_type="memory_access_log",
                action_type="reflection.lesson.match",
                event_name="reflection.lesson.match.v1",
                actor_type="system",
                target_type="memory_cards",
                risk_level="green",
                decision="allow",
                privacy_level="redacted_snapshot",
                status="success",
                request_id=request_id,
                input_data=safe_input,
                output_data={"matched_lesson_ids": [item["lesson_id"] for item in selected]},
                metadata={
                    "reflection_contract": REFLECTION_CONTRACT,
                    "deterministic": True,
                    "approved_only": True,
                    "fuzzy_matching": False,
                    "permission_grant": False,
                },
            )
            uow.commit()
        return {
            "matches": selected,
            "matched_count": len(selected),
            "deterministic": True,
            "matching_rule": "all_scope_constraints_and_any_exact_trigger",
            "approved_only": True,
            "auto_approval": False,
            "contract": REFLECTION_CONTRACT,
        }

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        assert uow.memories is not None
        assert uow.alive_memory is not None
        assert uow.audit_logs is not None
        action_type = str(item["action_type"])
        payload = dict(item.get("apply_payload") or {})
        lesson_id = str(payload.get("reflection_lesson_id") or item.get("target_id") or "").strip()
        if not lesson_id:
            raise AppError("PTA-REFLECT-APPLY-1001", "reflection_lesson_id is required.", 400)
        before_card = self._require_reflection_card(uow, lesson_id)
        before = self._public_lesson(before_card, links=uow.memories.list_links(lesson_id))
        metadata = dict(before_card.get("metadata") or {})
        now = utc_now()

        if action_type == "reflection_lesson.approve":
            if self._lifecycle(before_card) != "candidate":
                raise AppError("PTA-REFLECT-APPLY-1002", "Only candidate lessons can be approved.", 409)
            metadata.update(
                {
                    "lifecycle_status": "approved",
                    "approved_at": now,
                    "approved_via_pending_change_id": str(pending["id"]),
                    "auto_approved": False,
                    "permission_grant": False,
                }
            )
            uow.memories.update_card(
                lesson_id,
                metadata=metadata,
                visibility="core_ai_only",
                pending_change_id=str(pending["id"]),
            )
            uow.memories.set_status(
                lesson_id,
                status="active",
                pending_change_id=str(pending["id"]),
                visibility="core_ai_only",
            )
            uow.alive_memory.update_memory_signal(
                lesson_id,
                signal_importance=int(metadata.get("weight") or before_card.get("priority") or 1),
                memory_life_state="active",
                protected_flag=True,
                dont_surface=False,
                why_remembered=str(metadata.get("prevention") or before_card.get("content") or ""),
            )
        elif action_type == "reflection_lesson.retire":
            reason = self._optional_text(payload.get("reason"), "reason", max_length=1000)
            metadata.update(
                {
                    "lifecycle_status": "retired",
                    "retired_at": now,
                    "retired_reason": reason,
                    "retired_via_pending_change_id": str(pending["id"]),
                    "permission_grant": False,
                }
            )
            uow.memories.update_card(
                lesson_id,
                metadata=metadata,
                pending_change_id=str(pending["id"]),
            )
            uow.memories.set_status(
                lesson_id,
                status="deprecated",
                pending_change_id=str(pending["id"]),
                visibility="core_ai_only",
            )
            uow.alive_memory.update_memory_signal(
                lesson_id,
                memory_life_state="deprecated",
                protected_flag=False,
                dont_surface=True,
            )
        else:
            raise AppError("PTA-REFLECT-APPLY-0501", "Unsupported reflection pending action.", 501)

        after_card = uow.memories.require_card(lesson_id)
        after = self._public_lesson(after_card, links=uow.memories.list_links(lesson_id))
        uow.audit_logs.insert_event(
            log_type="mutation_log",
            action_type=action_type,
            event_name=f"{action_type}.applied.v1",
            actor_type=str(pending.get("proposed_by_actor_type") or "system"),
            actor_id=pending.get("proposed_by_actor_id"),
            target_type="memory_cards",
            target_id=lesson_id,
            scope_space_id=pending.get("scope_space_id"),
            risk_level=str(pending.get("risk_level") or "yellow"),
            decision="confirm" if pending.get("risk_level") == "yellow" else "allow",
            privacy_level="redacted_snapshot",
            status="success",
            user_confirmed=True,
            before=before,
            after=after,
            metadata={
                "reflection_contract": REFLECTION_CONTRACT,
                "pending_change_id": str(pending["id"]),
                "pending_action_item_id": str(item["id"]),
                "permission_grant": False,
            },
        )
        return {"reflection_lesson": after}

    def _reflection_cards(self, uow: SQLiteUnitOfWork) -> list[dict[str, Any]]:
        assert uow.memories is not None
        cards = uow.memories.list_cards(
            owner_scope="public_core",
            include_public_core=True,
            limit=MAX_REFLECTION_CARDS,
            offset=0,
        )
        return [
            card
            for card in cards
            if str((card.get("metadata") or {}).get("reflection_contract") or "")
            == REFLECTION_CONTRACT
        ]

    def _find_by_fingerprint(
        self, uow: SQLiteUnitOfWork, fingerprint: str
    ) -> dict[str, Any] | None:
        for card in self._reflection_cards(uow):
            if self._lifecycle(card) == "retired":
                continue
            if str((card.get("metadata") or {}).get("fingerprint") or "") == fingerprint:
                return card
        return None

    def _require_reflection_card(
        self, uow: SQLiteUnitOfWork, lesson_id: str
    ) -> dict[str, Any]:
        assert uow.memories is not None
        card = uow.memories.get_card(lesson_id)
        if card is None or str((card.get("metadata") or {}).get("reflection_contract") or "") != REFLECTION_CONTRACT:
            raise AppError("PTA-REFLECT-0404", "Reflection lesson not found.", 404)
        return card

    def _public_lesson(
        self, card: dict[str, Any], *, links: list[dict[str, Any]]
    ) -> dict[str, Any]:
        metadata = dict(card.get("metadata") or {})
        evidence = [
            {
                "id": link["id"],
                "source_signal": link.get("relation"),
                "symptom": link.get("snapshot_title"),
                "summary": link.get("snapshot_summary"),
                "created_at": link.get("created_at"),
                "metadata": link.get("metadata") or {},
            }
            for link in links
            if link.get("target_type") == "reflection_evidence"
        ]
        return {
            "id": card["id"],
            "version": card["version"],
            "title": card["title"],
            "lesson": card["summary"],
            "prevention": metadata.get("prevention") or card.get("content") or "",
            "symptom": metadata.get("symptom") or "",
            "root_cause": metadata.get("root_cause") or "",
            "correction": metadata.get("correction") or "",
            "scope": metadata.get("scope") or {},
            "triggers": metadata.get("triggers") or [],
            "source_signal": metadata.get("source_signal") or "manual",
            "lifecycle_status": self._lifecycle(card),
            "card_status": card["status"],
            "weight": int(metadata.get("weight") or card.get("priority") or 1),
            "confidence": card.get("confidence"),
            "evidence_count": int(metadata.get("evidence_count") or len(evidence)),
            "hit_count": int(metadata.get("hit_count") or 0),
            "auto_approved": False,
            "permission_grant": False,
            "visibility": card.get("visibility"),
            "created_at": card.get("created_at"),
            "updated_at": card.get("updated_at"),
            "evidence": evidence,
            "metadata": metadata,
        }

    @staticmethod
    def _lifecycle(card: dict[str, Any]) -> str:
        metadata = dict(card.get("metadata") or {})
        explicit = str(metadata.get("lifecycle_status") or "")
        if explicit in LIFECYCLE_TO_CARD_STATUS:
            return explicit
        return CARD_STATUS_TO_LIFECYCLE.get(str(card.get("status") or ""), "candidate")

    @staticmethod
    def _fingerprint(
        *, scope: dict[str, Any], triggers: list[dict[str, Any]], lesson: str, prevention: str
    ) -> str:
        payload = json.dumps(
            {
                "scope": scope,
                "triggers": triggers,
                "lesson": lesson,
                "prevention": prevention,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _evidence_payload(
        self,
        *,
        symptom: str,
        root_cause: str,
        correction: str,
        prevention: str,
        source_signal: str,
        evidence: dict[str, Any],
        request_context: RequestContext,
        request_id: str | None,
    ) -> dict[str, Any]:
        payload = {
            "reflection_contract": REFLECTION_CONTRACT,
            "source_signal": source_signal,
            "symptom": symptom,
            "root_cause": root_cause,
            "correction": correction,
            "prevention": prevention,
            "evidence": evidence,
            "request_context": request_context.public_dict(),
            "request_id": request_id,
            "permission_grant": False,
            "truth_status": "reported_evidence_not_automatic_fact",
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        payload["evidence_hash"] = hashlib.sha256(encoded).hexdigest()
        return payload

    def _normalize_scope(self, value: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise AppError("PTA-REFLECT-SCOPE-1001", "scope must be an object.", 400)
        unknown = sorted(set(value) - (SCOPE_SCALAR_FIELDS | {"path_globs", "global"}))
        if unknown:
            raise AppError(
                "PTA-REFLECT-SCOPE-1002",
                "Reflection scope contains unsupported fields.",
                400,
                details={"fields": unknown},
            )
        normalized: dict[str, Any] = {}
        global_scope = bool(value.get("global", False))
        if global_scope:
            normalized["global"] = True
        for field in sorted(SCOPE_SCALAR_FIELDS):
            raw = value.get(field)
            if raw is None:
                continue
            text = str(raw).strip()
            if text:
                normalized[field] = text
        globs_raw = value.get("path_globs") or []
        if isinstance(globs_raw, str):
            globs_raw = [globs_raw]
        if not isinstance(globs_raw, list) or len(globs_raw) > MAX_SCOPE_GLOBS:
            raise AppError("PTA-REFLECT-SCOPE-1003", "path_globs must be a bounded list.", 400)
        globs: list[str] = []
        for raw in globs_raw:
            text = str(raw).strip().replace("\\", "/")
            if not text or len(text) > 300:
                raise AppError("PTA-REFLECT-SCOPE-1004", "Invalid path_glob.", 400)
            globs.append(text)
        if globs:
            normalized["path_globs"] = sorted(dict.fromkeys(globs))
        if not normalized:
            raise AppError(
                "PTA-REFLECT-SCOPE-1005",
                "Reflection scope must be explicit; use global=true for a global lesson.",
                400,
            )
        if global_scope and len(normalized) != 1:
            raise AppError(
                "PTA-REFLECT-SCOPE-1006",
                "global=true cannot be combined with narrower scope fields.",
                400,
            )
        return normalized

    def _normalize_triggers(self, values: list[dict[str, Any]]) -> list[dict[str, str]]:
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_TRIGGERS:
            raise AppError("PTA-REFLECT-TRIGGER-1001", "triggers must contain 1 to 20 entries.", 400)
        normalized: list[dict[str, str]] = []
        seen: set[tuple[str, str, str]] = set()
        for raw in values:
            if not isinstance(raw, dict) or set(raw) != {"kind", "field", "value"}:
                raise AppError(
                    "PTA-REFLECT-TRIGGER-1002",
                    "Each trigger must contain exactly kind, field, and value.",
                    400,
                )
            kind = str(raw.get("kind") or "").strip().casefold()
            field = str(raw.get("field") or "").strip().casefold()
            value = str(raw.get("value") or "").strip()
            if kind not in TRIGGER_KINDS:
                raise AppError("PTA-REFLECT-TRIGGER-1003", "Invalid trigger kind.", 400)
            if field not in TRIGGER_FIELDS:
                raise AppError("PTA-REFLECT-TRIGGER-1004", "Invalid trigger field.", 400)
            if not value or len(value) > MAX_TRIGGER_LENGTH:
                raise AppError("PTA-REFLECT-TRIGGER-1005", "Invalid trigger value length.", 400)
            if kind == "regex":
                try:
                    re.compile(value, re.IGNORECASE)
                except re.error as exc:
                    raise AppError(
                        "PTA-REFLECT-TRIGGER-1006", "Invalid trigger regular expression.", 400
                    ) from exc
            key = (kind, field, value)
            if key not in seen:
                normalized.append({"kind": kind, "field": field, "value": value})
                seen.add(key)
        return normalized

    def _normalize_match_context(self, value: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise AppError("PTA-REFLECT-MATCH-1001", "context must be an object.", 400)
        unknown = sorted(set(value) - (SCOPE_SCALAR_FIELDS | {"path"}))
        if unknown:
            raise AppError(
                "PTA-REFLECT-MATCH-1005",
                "context contains unsupported fields.",
                400,
                details={"fields": unknown},
            )
        normalized: dict[str, Any] = {}
        for field in SCOPE_SCALAR_FIELDS:
            raw = value.get(field)
            if raw is not None and str(raw).strip():
                normalized[field] = str(raw).strip()
        path = value.get("path")
        if path is not None and str(path).strip():
            normalized["path"] = str(path).strip().replace("\\", "/")
        return normalized

    def _normalize_signals(self, value: dict[str, Any]) -> dict[str, str]:
        if not isinstance(value, dict):
            raise AppError("PTA-REFLECT-MATCH-1002", "signals must be an object.", 400)
        unknown = sorted(set(value) - {"command", "error", "path", "content", "tool"})
        if unknown:
            raise AppError(
                "PTA-REFLECT-MATCH-1003",
                "signals contains unsupported fields.",
                400,
                details={"fields": unknown},
            )
        normalized = {
            field: self._optional_text(value.get(field), field, max_length=MAX_TEXT_LENGTH)
            for field in ("command", "error", "path", "content", "tool")
        }
        if not any(normalized.values()):
            raise AppError("PTA-REFLECT-MATCH-1004", "At least one signal is required.", 400)
        return normalized

    @staticmethod
    def _scope_matches(scope: dict[str, Any], context: dict[str, Any]) -> bool:
        if bool(scope.get("global")):
            return True
        for field in SCOPE_SCALAR_FIELDS:
            expected = scope.get(field)
            if expected is None:
                continue
            actual = context.get(field)
            if actual is None or str(actual).casefold() != str(expected).casefold():
                return False
        globs = list(scope.get("path_globs") or [])
        if globs:
            path = str(context.get("path") or "").replace("\\", "/").casefold()
            if not path:
                return False
            if not any(fnmatch.fnmatchcase(path, str(pattern).casefold()) for pattern in globs):
                return False
        return True

    @staticmethod
    def _trigger_matches(
        triggers: list[dict[str, Any]], signals: dict[str, str]
    ) -> list[dict[str, str]]:
        matches: list[dict[str, str]] = []
        for trigger in triggers:
            kind = str(trigger.get("kind") or "")
            field = str(trigger.get("field") or "")
            value = str(trigger.get("value") or "")
            candidate_fields = list(signals) if field == "any" else [field]
            for candidate_field in candidate_fields:
                haystack = str(signals.get(candidate_field) or "")
                if not haystack:
                    continue
                matched = (
                    value.casefold() in haystack.casefold()
                    if kind == "literal"
                    else re.search(value, haystack, re.IGNORECASE) is not None
                )
                if matched:
                    matches.append(
                        {
                            "kind": kind,
                            "field": candidate_field,
                            "value": value,
                        }
                    )
                    break
        return matches

    @staticmethod
    def _normalize_lifecycle_filter(value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        normalized = str(value).strip().casefold()
        if normalized not in LIFECYCLE_TO_CARD_STATUS:
            raise AppError("PTA-REFLECT-STATE-1003", "Invalid lifecycle_status filter.", 400)
        if normalized == "captured":
            return "candidate"
        return normalized

    @staticmethod
    def _pending_scope(lesson: dict[str, Any], request_context: RequestContext) -> str | None:
        scope = dict(lesson.get("scope") or {})
        scoped_space = str(scope.get("space_id") or "").strip()
        if scoped_space:
            return scoped_space
        if request_context.is_root_scope:
            return None
        return request_context.active_space_id

    @staticmethod
    def _required_text(value: Any, field: str, *, max_length: int = MAX_TEXT_LENGTH) -> str:
        text = str(value or "").strip()
        if not text:
            raise AppError("PTA-REFLECT-TEXT-1001", f"{field} is required.", 400)
        if len(text) > max_length:
            raise AppError("PTA-REFLECT-TEXT-1002", f"{field} is too long.", 400)
        return text

    @staticmethod
    def _optional_text(value: Any, field: str, *, max_length: int = MAX_TEXT_LENGTH) -> str:
        text = str(value or "").strip()
        if len(text) > max_length:
            raise AppError("PTA-REFLECT-TEXT-1002", f"{field} is too long.", 400)
        return text
