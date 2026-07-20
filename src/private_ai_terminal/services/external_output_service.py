"""M15 external model output quarantine and summary export suggestions."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError


class ExternalOutputService:
    """Records raw external output and exports only third-person summary candidates."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def record_output(
        self,
        *,
        model_instance_id: str,
        external_api_config_id: str | None = None,
        provider_invocation_record_id: str | None = None,
        conversation_id: str | None = None,
        branch_id: str | None = None,
        message_id: str | None = None,
        output_kind: str = "assistant_raw",
        raw_output_snapshot: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            assert uow.external_model_outputs is not None
            assert uow.audit_logs is not None
            model = uow.model_instances.get(model_instance_id)
            if model is None:
                raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
            if str(model["system_identity_type"]) not in {"room_external_model", "tool_model"}:
                raise AppError("PTA-M15-OUTPUT-1001", "Only external or tool model outputs use this quarantine.", 400)
            output = uow.external_model_outputs.create(
                model_instance_id=model_instance_id,
                external_api_config_id=external_api_config_id,
                provider_invocation_record_id=provider_invocation_record_id,
                conversation_id=conversation_id,
                branch_id=branch_id,
                message_id=message_id,
                output_kind=output_kind,
                raw_output_snapshot=raw_output_snapshot or {},
                metadata={"raw_output_is_quarantined": True},
            )
            uow.audit_logs.insert_event(
                log_type="external_model_output_log",
                action_type="external_model_output_record",
                event_name="external_model.output.recorded.v1",
                actor_type="system",
                target_type="external_model_outputs",
                target_id=str(output["id"]),
                conversation_id=conversation_id,
                branch_id=branch_id,
                message_id=message_id,
                risk_level="green",
                status="success",
                request_id=request_id,
                output_data={
                    "external_model_output_id": output["id"],
                    "must_not_export_raw": output["must_not_export_raw"],
                    "raw_output_hash": output["raw_output_hash"],
                },
            )
            uow.commit()
        return output

    def suggest_export_to_core(
        self,
        *,
        external_model_output_id: str,
        summary_text: str,
        source_core_ai_type: str | None = None,
        target_core_ai_type: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not summary_text.strip():
            raise AppError("PTA-M15-OUTPUT-1002", "Third-person summary text is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.external_model_outputs is not None
            assert uow.third_person_summary_slots is not None
            assert uow.audit_logs is not None
            output = uow.external_model_outputs.require(external_model_output_id)
            if not output["must_not_export_raw"]:
                raise AppError("PTA-M15-OUTPUT-1003", "Raw external output cannot be exported.", 409)
            slot = uow.third_person_summary_slots.create(
                source_core_ai_type=source_core_ai_type,
                target_core_ai_type=target_core_ai_type,
                source_conversation_id=output.get("conversation_id"),
                source_message_range={"external_model_output_id": external_model_output_id},
                summary_text=summary_text.strip(),
                status="candidate",
                confirmed_by_user=False,
                metadata={
                    "source_kind": "external_model_output",
                    "must_not_export_raw": True,
                    "raw_output_hash": output["raw_output_hash"],
                },
            )
            updated = uow.external_model_outputs.mark_suggested(external_model_output_id, str(slot["id"]))
            uow.audit_logs.insert_event(
                log_type="external_model_output_log",
                action_type="external_output_export_suggest",
                event_name="external_model.output.export_suggested.v1",
                actor_type="system",
                target_type="third_person_summary_slots",
                target_id=str(slot["id"]),
                conversation_id=output.get("conversation_id"),
                branch_id=output.get("branch_id"),
                message_id=output.get("message_id"),
                risk_level="yellow",
                decision="confirm",
                status="pending",
                request_id=request_id,
                output_data={
                    "third_person_summary_slot_id": slot["id"],
                    "external_model_output_id": external_model_output_id,
                    "raw_exported": False,
                },
            )
            uow.commit()
        return {"external_model_output": updated, "third_person_summary_slot": slot, "raw_exported": False}
