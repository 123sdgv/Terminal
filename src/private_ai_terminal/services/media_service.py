"""M28 image and voice entry service.

This milestone records image/audio assets and provider-task results. It does not
call real OCR, image generation, STT, or TTS providers; provider execution remains
a future integration behind explicit confirmation and logs.
"""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.repositories.media_repository import MEDIA_ASSET_KINDS, MEDIA_TASK_KINDS

MEDIA_TOOL_DEFAULTS = {
    "image_understanding": "Image Understanding",
    "ocr": "OCR",
    "image_generation": "Image Generation",
    "speech_to_text": "Speech To Text",
    "text_to_speech": "Text To Speech",
}


class MediaService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tool_configs is not None
            assert uow.media_assets is not None
            assert uow.media_tasks is not None
            configs = uow.media_tool_configs.list(limit=200)
            assets = uow.media_assets.list(limit=200)
            tasks = uow.media_tasks.list(limit=200)
            uow.commit()
        return {
            "media_tool_configs": configs,
            "media_assets": assets,
            "media_tasks": tasks,
            "m28_boundaries": {
                "provider_execution": "manual_result_registry_only",
                "requires_user_confirmation": True,
                "raw_binary_stored_in_database": False,
                "canvas_executes_media_code": False,
                "context_source": "media_assets_confirmed_or_context_enabled",
            },
        }

    def create_config(
        self,
        *,
        project_id: str | None,
        tool_kind: str,
        name: str,
        provider_name: str = "manual",
        api_base_url: str = "",
        api_key_ref: str | None = None,
        enabled: bool = True,
        requires_confirmation: bool = True,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if tool_kind not in MEDIA_TASK_KINDS:
            raise AppError("PTA-M28-CONFIG-1000", "Invalid media tool kind.", 400)
        if not name.strip():
            raise AppError("PTA-M28-CONFIG-1001", "Media config name is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tool_configs is not None
            assert uow.logs is not None
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(project_id) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            config = uow.media_tool_configs.create(
                project_id=project_id,
                tool_kind=tool_kind,
                name=name,
                provider_name=provider_name,
                api_base_url=api_base_url,
                api_key_ref=api_key_ref,
                enabled=enabled,
                requires_confirmation=requires_confirmation,
                metadata={**(metadata or {}), "secret_values_stored": False, "real_provider_call": False},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="media.config.create",
                actor_type="user",
                target_type="media_tool_configs",
                target_id=str(config["id"]),
                risk_level="green",
                after=config,
                request_id=request_id,
                metadata={"secret_values_stored": False},
            )
            uow.commit()
        return {"media_tool_config": config}

    def list_configs(
        self,
        *,
        project_id: str | None = None,
        tool_kind: str | None = None,
        enabled: bool | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tool_configs is not None
            configs = uow.media_tool_configs.list(project_id=project_id, tool_kind=tool_kind, enabled=enabled)
            uow.commit()
        return configs

    def set_config_enabled(self, *, config_id: str, enabled: bool, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tool_configs is not None
            assert uow.logs is not None
            before = uow.media_tool_configs.get(config_id)
            if before is None:
                raise AppError("PTA-M28-CONFIG-0404", "Media config not found.", 404)
            after = uow.media_tool_configs.set_enabled(config_id, enabled=enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="media.config.enable" if enabled else "media.config.disable",
                actor_type="user",
                target_type="media_tool_configs",
                target_id=config_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"media_tool_config": after}

    def register_asset(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        asset_kind: str,
        display_name: str,
        original_filename: str = "",
        mime_type: str = "",
        size_bytes: int = 0,
        checksum_sha256: str = "",
        storage_ref: str = "",
        storage_status: str = "registered",
        content_summary: str = "",
        text_excerpt: str = "",
        context_enabled: bool = False,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if asset_kind not in MEDIA_ASSET_KINDS:
            raise AppError("PTA-M28-ASSET-1000", "Invalid media asset kind.", 400)
        if not display_name.strip():
            raise AppError("PTA-M28-ASSET-1001", "display_name is required.", 400)
        if project_id is None and conversation_id is None:
            raise AppError("PTA-M28-ASSET-1002", "A media asset must belong to a project or conversation.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_assets is not None
            assert uow.logs is not None
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(project_id) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            if conversation_id is not None:
                assert uow.conversations is not None
                if uow.conversations.get_conversation(conversation_id) is None:
                    raise AppError("PTA-M25-CHAT-0404", "Conversation not found.", 404)
            asset = uow.media_assets.create(
                project_id=project_id,
                conversation_id=conversation_id,
                asset_kind=asset_kind,
                display_name=display_name,
                original_filename=original_filename,
                mime_type=mime_type,
                size_bytes=size_bytes,
                checksum_sha256=checksum_sha256,
                storage_ref=storage_ref,
                storage_status=storage_status,
                content_summary=content_summary,
                text_excerpt=text_excerpt,
                context_enabled=context_enabled,
                metadata={**(metadata or {}), "raw_binary_stored_in_db": False},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="media.asset.register",
                actor_type="user",
                target_type="media_assets",
                target_id=str(asset["id"]),
                risk_level="yellow" if context_enabled else "green",
                after=asset,
                request_id=request_id,
                metadata={"raw_binary_stored_in_db": False, "context_enabled": context_enabled},
            )
            uow.commit()
        return {"media_asset": asset}

    def list_assets(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        asset_kind: str | None = None,
        context_enabled: bool | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_assets is not None
            assets = uow.media_assets.list(
                project_id=project_id,
                conversation_id=conversation_id,
                asset_kind=asset_kind,
                context_enabled=context_enabled,
            )
            uow.commit()
        return assets

    def set_asset_context_enabled(self, *, asset_id: str, context_enabled: bool, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_assets is not None
            assert uow.logs is not None
            before = uow.media_assets.get(asset_id)
            if before is None:
                raise AppError("PTA-M28-ASSET-0404", "Media asset not found.", 404)
            after = uow.media_assets.set_context_enabled(asset_id, context_enabled=context_enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="media.asset.context.enable" if context_enabled else "media.asset.context.disable",
                actor_type="user",
                target_type="media_assets",
                target_id=asset_id,
                risk_level="yellow" if context_enabled else "green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"media_asset": after}

    def create_task(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        task_kind: str,
        provider_config_id: str | None = None,
        input_asset_id: str | None = None,
        prompt_text: str = "",
        result_text: str = "",
        result: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if task_kind not in MEDIA_TASK_KINDS:
            raise AppError("PTA-M28-TASK-1000", "Invalid media task kind.", 400)
        if project_id is None and conversation_id is None:
            raise AppError("PTA-M28-TASK-1001", "A media task must belong to a project or conversation.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tasks is not None
            assert uow.media_assets is not None
            assert uow.logs is not None
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(project_id) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            if conversation_id is not None:
                assert uow.conversations is not None
                if uow.conversations.get_conversation(conversation_id) is None:
                    raise AppError("PTA-M25-CHAT-0404", "Conversation not found.", 404)
            if provider_config_id is not None:
                assert uow.media_tool_configs is not None
                provider = uow.media_tool_configs.get(provider_config_id)
                if provider is None:
                    raise AppError("PTA-M28-CONFIG-0404", "Media config not found.", 404)
                if str(provider.get("tool_kind")) != task_kind:
                    raise AppError("PTA-M28-TASK-1002", "Provider config kind does not match task kind.", 400)
            if input_asset_id is not None and uow.media_assets.get(input_asset_id) is None:
                raise AppError("PTA-M28-ASSET-0404", "Media asset not found.", 404)
            task = uow.media_tasks.create(
                project_id=project_id,
                conversation_id=conversation_id,
                task_kind=task_kind,
                provider_config_id=provider_config_id,
                input_asset_id=input_asset_id,
                prompt_text=prompt_text,
                result_text=result_text,
                result={**(result or {}), "final_answer_generated_by_media_layer": False},
                requires_confirmation=True,
                metadata={**(metadata or {}), "real_provider_call": False},
            )
            uow.logs.insert(
                log_type="media_log",
                action_type="media.task.create",
                actor_type="user",
                target_type="media_tasks",
                target_id=str(task["id"]),
                risk_level="yellow",
                after=task,
                request_id=request_id,
                metadata={"requires_confirmation": True, "real_provider_call": False},
            )
            uow.commit()
        return {"media_task": task}

    def list_tasks(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        task_kind: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tasks is not None
            tasks = uow.media_tasks.list(project_id=project_id, conversation_id=conversation_id, task_kind=task_kind, status=status)
            uow.commit()
        return tasks

    def get_task(self, *, task_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tasks is not None
            assert uow.media_assets is not None
            task = uow.media_tasks.get(task_id)
            if task is None:
                raise AppError("PTA-M28-TASK-0404", "Media task not found.", 404)
            input_asset = uow.media_assets.get(str(task["input_asset_id"])) if task.get("input_asset_id") else None
            output_asset = uow.media_assets.get(str(task["output_asset_id"])) if task.get("output_asset_id") else None
            uow.commit()
        return {"media_task": task, "input_asset": input_asset, "output_asset": output_asset}

    def confirm_task(self, *, task_id: str, create_output_asset: bool = True, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tasks is not None
            assert uow.media_assets is not None
            assert uow.canvas_states is not None
            assert uow.canvas_tabs is not None
            assert uow.logs is not None
            before = uow.media_tasks.get(task_id)
            if before is None:
                raise AppError("PTA-M28-TASK-0404", "Media task not found.", 404)
            if before["status"] != "pending_confirmation":
                raise AppError("PTA-M28-TASK-1003", "Only pending media tasks can be confirmed.", 400)
            output_asset = None
            if create_output_asset and str(before["task_kind"]) in {"ocr", "speech_to_text", "image_understanding", "image_generation", "text_to_speech"}:
                asset_kind = self._output_asset_kind(str(before["task_kind"]))
                output_asset = uow.media_assets.create(
                    project_id=before.get("project_id"),
                    conversation_id=before.get("conversation_id"),
                    asset_kind=asset_kind,
                    display_name=f"{MEDIA_TOOL_DEFAULTS[str(before['task_kind'])]} result",
                    mime_type="text/plain" if asset_kind in {"ocr_text", "transcript"} else "application/octet-stream",
                    storage_status="generated",
                    content_summary=str(before.get("result_text") or before.get("prompt_text") or "Media task result")[:500],
                    text_excerpt=str(before.get("result_text") or "")[:1200],
                    context_enabled=True,
                    metadata={"generated_by_media_task_id": task_id, "raw_binary_stored_in_db": False},
                )
                before = uow.media_tasks.attach_output(task_id, output_asset_id=str(output_asset["id"]))
            after = uow.media_tasks.confirm(task_id, status="succeeded")
            owner_type, owner_id = self._canvas_owner(after)
            canvas = uow.canvas_states.ensure(owner_type=owner_type, owner_id=owner_id, metadata={"created_by": "m28_media_confirm"})
            tab = uow.canvas_tabs.upsert(
                canvas_state_id=str(canvas["id"]),
                tab_key=f"media-{after['id']}",
                title=f"Media {after['task_kind']}",
                tab_kind="other",
                source_type="media_task",
                source_id=str(after["id"]),
                content_snapshot=self._task_canvas_text(after, output_asset),
                sort_order=70,
                is_pinned=False,
                metadata={"created_by": "m28_media_confirm", "context_source": "media_assets"},
            )
            canvas = uow.canvas_states.set_active_tab(str(canvas["id"]), active_tab_key=str(tab["tab_key"]))
            uow.logs.insert(
                log_type="media_log",
                action_type="media.task.confirm",
                actor_type="user",
                target_type="media_tasks",
                target_id=task_id,
                risk_level="yellow",
                before=before,
                after={"media_task": after, "output_asset": output_asset, "canvas_tab": tab},
                request_id=request_id,
                metadata={"confirmed_by_user": True, "context_source": "media_assets"},
            )
            uow.commit()
        return {"media_task": after, "output_asset": output_asset, "canvas_state": canvas, "canvas_tab": tab}

    def reject_task(self, *, task_id: str, reason: str = "Rejected by user.", request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tasks is not None
            assert uow.logs is not None
            before = uow.media_tasks.get(task_id)
            if before is None:
                raise AppError("PTA-M28-TASK-0404", "Media task not found.", 404)
            if before["status"] != "pending_confirmation":
                raise AppError("PTA-M28-TASK-1004", "Only pending media tasks can be rejected.", 400)
            after = uow.media_tasks.reject(task_id, reason=reason)
            uow.logs.insert(
                log_type="media_log",
                action_type="media.task.reject",
                actor_type="user",
                target_type="media_tasks",
                target_id=task_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"media_task": after}

    def _output_asset_kind(self, task_kind: str) -> str:
        return {
            "image_understanding": "ocr_text",
            "ocr": "ocr_text",
            "speech_to_text": "transcript",
            "image_generation": "generated_image",
            "text_to_speech": "generated_audio",
        }[task_kind]

    def _canvas_owner(self, task: dict[str, Any]) -> tuple[str, str]:
        if task.get("project_id"):
            return "project", str(task["project_id"])
        return "conversation", str(task["conversation_id"])

    def _task_canvas_text(self, task: dict[str, Any], output_asset: dict[str, Any] | None) -> str:
        lines = [
            f"Media task: {task['task_kind']}",
            f"Status: {task['status']}",
            "Boundary: M28 records confirmed media results only; it does not call real providers or generate final answers.",
            f"Prompt: {task.get('prompt_text') or 'none'}",
            f"Result: {task.get('result_text') or 'empty'}",
        ]
        if output_asset is not None:
            lines.append(f"Output asset: {output_asset['display_name']} ({output_asset['asset_kind']})")
        return "\n".join(lines)
