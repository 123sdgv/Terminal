"""Image and voice service with trusted server-owned Media Provider execution.

Legacy client-supplied result registration remains available only as an explicitly
untrusted compatibility path. Trusted OCR, image understanding, generation, STT,
and TTS results are executed by a server-owned adapter, frozen by hashes, linked
to capability receipts, and require an explicit context grant.
"""

from __future__ import annotations

from typing import Any
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import shutil


from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.media.contracts import MediaProviderRequest
from private_ai_terminal.media.registry import MediaProviderRegistry
from private_ai_terminal.providers.contracts import ProviderError
from private_ai_terminal.services.api_key_service import ApiKeyService
from private_ai_terminal.services.capability_result_service import CapabilityResultService
from private_ai_terminal.services.capability_runtime_bridge_service import CapabilityRuntimeBridgeService
from private_ai_terminal.services.request_scope_service import RequestScopeService
from private_ai_terminal.repositories.media_repository import MEDIA_ASSET_KINDS, MEDIA_TASK_KINDS

MEDIA_TOOL_DEFAULTS = {
    "image_understanding": "Image Understanding",
    "ocr": "OCR",
    "image_generation": "Image Generation",
    "speech_to_text": "Speech To Text",
    "text_to_speech": "Text To Speech",
}


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class MediaService:
    def __init__(self, settings: Settings, *, provider_registry: MediaProviderRegistry | None = None) -> None:
        self._settings = settings
        self._providers = provider_registry or MediaProviderRegistry()
        self._scope = RequestScopeService(settings)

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
                "provider_execution": "media01_server_owned_adapter",
                "requires_user_confirmation": True,
                "raw_binary_stored_in_database": False,
                "canvas_executes_media_code": False,
                "context_source": "media_assets_explicit_selection_and_frozen_receipts",
                "trusted_provider_names": list(self._providers.supported_names()),
                "client_result_body_trusted": False,
                "trusted_result_auto_granted": False,
                "trusted_context_requires_same_space_turn_model": True,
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
        provider_name, api_base_url = self._validate_config_provider(
            provider_name=provider_name, api_base_url=api_base_url, api_key_ref_id=api_key_ref
        )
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
                metadata={**(metadata or {}), "secret_values_stored": False, "real_provider_call": provider_name != "manual"},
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

    def preflight_config_create(
        self,
        *,
        project_id: str | None,
        tool_kind: str,
        name: str,
        provider_name: str = "manual",
        api_base_url: str = "",
        api_key_ref_id: str | None = None,
        enabled: bool = True,
        requires_confirmation: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if tool_kind not in MEDIA_TASK_KINDS:
            raise AppError("PTA-M28-CONFIG-1000", "Invalid media tool kind.", 400)
        clean_name = name.strip()
        if not clean_name:
            raise AppError("PTA-M28-CONFIG-1001", "Media config name is required.", 400)
        provider_name, api_base_url = self._validate_config_provider(
            provider_name=provider_name, api_base_url=api_base_url, api_key_ref_id=api_key_ref_id
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(project_id) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            if api_key_ref_id is not None:
                assert uow.api_key_refs is not None
                if uow.api_key_refs.get(api_key_ref_id) is None:
                    raise AppError("PTA-KEY-0404", "API key reference not found.", 404)
            uow.commit()
        return {
            "project_id": project_id,
            "tool_kind": tool_kind,
            "name": clean_name,
            "provider_name": provider_name,
            "api_base_url": api_base_url,
            "api_key_ref_id": api_key_ref_id,
            "enabled": bool(enabled),
            "requires_confirmation": bool(requires_confirmation),
            "metadata": {**(metadata or {}), "secret_values_stored": False, "real_provider_call": provider_name != "manual"},
        }

    def preflight_config_mutation(self, config_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tool_configs is not None
            config = uow.media_tool_configs.get(config_id)
            uow.commit()
        if config is None:
            raise AppError("PTA-M28-CONFIG-0404", "Media config not found.", 404)
        return config

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        action_type = str(item.get("action_type") or "")
        payload = dict(item.get("apply_payload") or {})
        actor_type = str(pending.get("proposed_by_actor_type") or "system")
        actor_id = pending.get("proposed_by_actor_id")
        assert uow.media_tool_configs is not None
        assert uow.logs is not None
        if action_type == "media_config.create":
            name = str(payload.get("name") or "").strip()
            tool_kind = str(payload.get("tool_kind") or "")
            if tool_kind not in MEDIA_TASK_KINDS:
                raise AppError("PTA-M28-CONFIG-1000", "Invalid media tool kind.", 400)
            if not name:
                raise AppError("PTA-M28-CONFIG-1001", "Media config name is required.", 400)
            project_id = payload.get("project_id")
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(str(project_id)) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            api_key_ref_id = payload.get("api_key_ref_id")
            if api_key_ref_id is not None:
                assert uow.api_key_refs is not None
                if uow.api_key_refs.get(str(api_key_ref_id)) is None:
                    raise AppError("PTA-KEY-0404", "API key reference not found.", 404)
            provider_name, api_base_url = self._validate_config_provider(
                provider_name=str(payload.get("provider_name") or "manual"),
                api_base_url=str(payload.get("api_base_url") or ""),
                api_key_ref_id=str(api_key_ref_id) if api_key_ref_id is not None else None,
            )
            config = uow.media_tool_configs.create(
                project_id=str(project_id) if project_id is not None else None,
                tool_kind=tool_kind,
                name=name,
                provider_name=provider_name,
                api_base_url=api_base_url,
                api_key_ref=str(api_key_ref_id) if api_key_ref_id is not None else None,
                enabled=bool(payload.get("enabled", True)),
                requires_confirmation=bool(payload.get("requires_confirmation", True)),
                metadata=dict(payload.get("metadata") or {}),
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="media.config.create",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="media_tool_configs",
                target_id=str(config["id"]),
                risk_level="yellow",
                after=config,
                request_id=pending.get("request_id"),
                metadata={"pending_change_id": pending["id"], "secret_values_stored": False},
            )
            return {"applied": True, "framework": action_type, "media_tool_config": config}
        if action_type in {"media_config.enable", "media_config.disable"}:
            config_id = str(payload.get("config_id") or item.get("target_id") or "")
            before = uow.media_tool_configs.get(config_id)
            if before is None:
                raise AppError("PTA-M28-CONFIG-0404", "Media config not found.", 404)
            expected_hash = str(payload.get("expected_before_hash") or "")
            if expected_hash:
                from private_ai_terminal.services.pending_change_service import _canonical_hash

                if _canonical_hash(before) != expected_hash:
                    raise AppError("PTA-PENDING-STALE-1000", "Media config changed after proposal.", 409)
            enabled = action_type == "media_config.enable"
            after = uow.media_tool_configs.set_enabled(config_id, enabled=enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="media.config.enable" if enabled else "media.config.disable",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="media_tool_configs",
                target_id=config_id,
                risk_level="yellow",
                before=before,
                after=after,
                request_id=pending.get("request_id"),
                metadata={"pending_change_id": pending["id"]},
            )
            return {"applied": True, "framework": action_type, "media_tool_config": after}
        raise AppError("PTA-PENDING-APPLIER-1000", f"Unsupported media pending action: {action_type}", 400)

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

    def upload_asset_content(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        asset_kind: str,
        display_name: str,
        original_filename: str,
        mime_type: str,
        content: bytes,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if asset_kind not in {"image", "audio"}:
            raise AppError("PTA-MEDIA01-ASSET-1000", "Trusted media uploads must be image or audio assets.", 400)
        if not content:
            raise AppError("PTA-MEDIA01-ASSET-1001", "Uploaded media content is empty.", 400)
        if len(content) > self._settings.media_max_input_bytes:
            raise AppError("PTA-MEDIA01-ASSET-1002", "Uploaded media exceeds the configured size limit.", 413)
        result = self.register_asset(
            project_id=project_id,
            conversation_id=conversation_id,
            asset_kind=asset_kind,
            display_name=display_name,
            original_filename=original_filename,
            mime_type=mime_type,
            size_bytes=0,
            checksum_sha256="",
            storage_ref="",
            storage_status="registered",
            content_summary="Server-owned media upload registered for trusted provider execution.",
            text_excerpt="",
            context_enabled=False,
            metadata={
                **dict(metadata or {}),
                "media01_server_owned_upload": True,
                "raw_binary_stored_in_db": False,
            },
            request_id=request_id,
        )
        asset = result["media_asset"]
        try:
            storage_ref, checksum = self._write_asset_bytes(
                asset_id=str(asset["id"]),
                filename=original_filename or display_name,
                content=content,
            )
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.media_assets is not None
                assert uow.logs is not None
                updated = uow.media_assets.update_storage(
                    str(asset["id"]),
                    mime_type=mime_type,
                    size_bytes=len(content),
                    checksum_sha256=checksum,
                    storage_ref=storage_ref,
                    storage_status="available",
                    metadata={"media01_hash_verified_on_write": True},
                )
                uow.logs.insert(
                    log_type="media_log",
                    action_type="media.asset.binary.store",
                    actor_type="user",
                    target_type="media_assets",
                    target_id=str(asset["id"]),
                    risk_level="yellow",
                    after={"media_asset": updated},
                    request_id=request_id,
                    metadata={"raw_binary_stored_in_db": False, "size_bytes": len(content)},
                )
                uow.commit()
        except Exception:
            self._delete_asset_storage(str(asset["id"]))
            raise
        return {"media_asset": updated}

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
                metadata={**(metadata or {}), "real_provider_call": False, "client_result_body_trusted": False},
                execution_mode="legacy_untrusted",
                provider_name="manual",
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

    def execute_trusted_task(
        self,
        *,
        space_id: str,
        turn_id: str,
        model_instance_id: str,
        project_id: str | None,
        conversation_id: str | None,
        task_kind: str,
        provider_config_id: str,
        input_asset_id: str | None,
        prompt_text: str,
        request_context: RequestContext,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not space_id.strip() or not turn_id.strip() or not model_instance_id.strip():
            raise AppError("PTA-MEDIA01-1000", "space_id, turn_id, and model_instance_id are required.", 400)
        if task_kind not in MEDIA_TASK_KINDS:
            raise AppError("PTA-M28-TASK-1000", "Invalid media task kind.", 400)
        if project_id is None and conversation_id is None:
            raise AppError("PTA-M28-TASK-1001", "A media task must belong to a project or conversation.", 400)
        if len(prompt_text) > 20_000:
            raise AppError("PTA-MEDIA01-1001", "Media task prompt is too long.", 400)
        self._scope.assert_space_access(request_context, space_id, mutation=True)
        config, input_asset = self._validate_trusted_owner_and_config(
            space_id=space_id,
            project_id=project_id,
            conversation_id=conversation_id,
            task_kind=task_kind,
            provider_config_id=provider_config_id,
            input_asset_id=input_asset_id,
        )
        requires_input = task_kind in {"image_understanding", "ocr", "speech_to_text"}
        if requires_input and input_asset is None:
            raise AppError("PTA-MEDIA01-ASSET-1003", "This media task requires an input asset.", 400)
        input_bytes = None
        input_mime_type = ""
        input_filename = ""
        if input_asset is not None:
            input_bytes = self._read_asset_bytes(input_asset)
            input_mime_type = str(input_asset.get("mime_type") or "")
            input_filename = str(input_asset.get("original_filename") or input_asset.get("display_name") or "input.bin")
        provider_name = str(config.get("provider_name") or "").strip().lower()
        key_ref_id = str(config.get("api_key_ref") or "").strip()
        if not key_ref_id:
            raise AppError("PTA-MEDIA01-KEY-1000", "Trusted Media Provider config requires an API key reference.", 400)
        _, api_key = ApiKeyService(self._settings).resolve_secret(key_ref_id)
        provider = self._providers.build(
            provider_name,
            endpoint=str(config.get("api_base_url") or ""),
            allow_insecure_local_http=self._settings.media_allow_insecure_local_http,
        )
        provider_request = MediaProviderRequest(
            task_kind=task_kind,
            prompt_text=prompt_text,
            input_bytes=input_bytes,
            input_mime_type=input_mime_type,
            input_filename=input_filename,
            timeout_seconds=self._settings.media_provider_timeout_seconds,
            max_output_bytes=self._settings.media_max_output_bytes,
            request_id=request_id,
        )
        request_shape = {
            "task_kind": task_kind,
            "prompt_text": prompt_text,
            "provider_name": provider_name,
            "provider_config_id": provider_config_id,
            "input_asset_id": input_asset_id,
            "input_sha256": hashlib.sha256(input_bytes).hexdigest() if input_bytes is not None else None,
            "input_mime_type": input_mime_type,
        }
        started_at = _utc_now()
        bridge = CapabilityRuntimeBridgeService(self._settings)
        invocation = bridge.start(
            capability_key="media_assets",
            space_id=space_id,
            turn_id=turn_id,
            model_instance_id=model_instance_id,
            actor_type=request_context.actor_type,
            actor_id=request_context.actor_id,
            input_data={**request_shape, "operation": "media_provider_execute"},
            metadata={"stage": "V42-BE-MEDIA-01-R1", "provider_config_id": provider_config_id},
        )
        try:
            provider_response = provider.execute(provider_request, api_key=api_key)
        except ProviderError as exc:
            bridge.finish(
                invocation_id=str(invocation["id"]),
                status="failed",
                output_data={"status": "failed", "provider": provider_name, "task_kind": task_kind},
                error_code=exc.code,
                error_message=exc.public_message,
            )
            raise AppError(exc.code, exc.public_message, exc.status_code, details={"retryable": exc.retryable}) from exc
        except Exception as exc:
            public_message = "Media Provider execution failed unexpectedly."
            bridge.finish(
                invocation_id=str(invocation["id"]),
                status="failed",
                output_data={"status": "failed", "provider": provider_name, "task_kind": task_kind},
                error_code="PTA-MEDIA-PROVIDER-UNEXPECTED",
                error_message=public_message,
            )
            raise AppError("PTA-MEDIA-PROVIDER-UNEXPECTED", public_message, 502) from exc
        if str(provider_response.provider_name).strip().lower() != provider_name:
            public_message = "Media Provider response identity did not match the configured adapter."
            bridge.finish(
                invocation_id=str(invocation["id"]), status="failed",
                output_data={"status": "failed", "provider": provider_name, "task_kind": task_kind},
                error_code="PTA-MEDIA-PROVIDER-IDENTITY", error_message=public_message,
            )
            raise AppError("PTA-MEDIA-PROVIDER-IDENTITY", public_message, 502)
        finished_at = _utc_now()
        output_hash = hashlib.sha256(provider_response.output_bytes).hexdigest() if provider_response.output_bytes is not None else None
        response_shape = {
            "provider_name": provider_response.provider_name,
            "result_text": provider_response.result_text,
            "result": provider_response.result,
            "output_sha256": output_hash,
            "output_mime_type": provider_response.output_mime_type,
            "request_metadata": provider_response.request_metadata,
            "response_metadata": provider_response.response_metadata,
        }
        output_asset = None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tasks is not None
            assert uow.media_assets is not None
            assert uow.logs is not None
            if provider_response.output_bytes is not None:
                output_asset = uow.media_assets.create(
                    project_id=project_id,
                    conversation_id=conversation_id,
                    asset_kind=self._output_asset_kind(task_kind),
                    display_name=provider_response.output_filename or f"{MEDIA_TOOL_DEFAULTS[task_kind]} result",
                    original_filename=provider_response.output_filename,
                    mime_type=provider_response.output_mime_type or "application/octet-stream",
                    storage_status="registered",
                    content_summary=(provider_response.result_text or f"Trusted {task_kind} binary result")[:500],
                    text_excerpt=provider_response.result_text[:1200],
                    context_enabled=False,
                    metadata={"media01_trusted_provider_output": True, "raw_binary_stored_in_db": False},
                )
                storage_ref, checksum = self._write_asset_bytes(
                    asset_id=str(output_asset["id"]),
                    filename=provider_response.output_filename or f"{task_kind}.bin",
                    content=provider_response.output_bytes,
                )
                output_asset = uow.media_assets.update_storage(
                    str(output_asset["id"]),
                    mime_type=provider_response.output_mime_type or "application/octet-stream",
                    size_bytes=len(provider_response.output_bytes),
                    checksum_sha256=checksum,
                    storage_ref=storage_ref,
                    storage_status="generated",
                    metadata={"media01_hash_verified_on_write": True},
                )
            elif provider_response.result_text:
                output_asset = uow.media_assets.create(
                    project_id=project_id,
                    conversation_id=conversation_id,
                    asset_kind=self._output_asset_kind(task_kind),
                    display_name=f"{MEDIA_TOOL_DEFAULTS[task_kind]} result",
                    mime_type="text/plain",
                    storage_status="generated",
                    content_summary=provider_response.result_text[:500],
                    text_excerpt=provider_response.result_text[:1200],
                    context_enabled=False,
                    metadata={"media01_trusted_provider_output": True, "raw_binary_stored_in_db": False},
                )
            task = uow.media_tasks.create(
                project_id=project_id,
                conversation_id=conversation_id,
                task_kind=task_kind,
                provider_config_id=provider_config_id,
                input_asset_id=input_asset_id,
                output_asset_id=str(output_asset["id"]) if output_asset is not None else None,
                prompt_text=prompt_text,
                result_text=provider_response.result_text,
                result={
                    **dict(provider_response.result),
                    "provider_request_metadata": provider_response.request_metadata,
                    "provider_response_metadata": provider_response.response_metadata,
                    "final_answer_generated_by_media_layer": False,
                },
                requires_confirmation=True,
                metadata={
                    "source": "media01_trusted_provider_adapter",
                    "execution_trust": "trusted_internal_adapter",
                    "client_result_body_trusted": False,
                    "raw_provider_response_stored": False,
                    "raw_binary_stored_in_db": False,
                },
                execution_mode="trusted_provider",
                provider_name=provider_name,
                space_id=space_id,
                turn_id=turn_id,
                model_instance_id=model_instance_id,
                capability_invocation_id=str(invocation["id"]),
                provider_request_hash=_canonical_hash(request_shape),
                provider_response_hash=_canonical_hash(response_shape),
                provider_started_at=started_at,
                provider_finished_at=finished_at,
            )
            uow.logs.insert(
                log_type="media_log",
                action_type="media.provider.execute",
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                target_type="media_tasks",
                target_id=str(task["id"]),
                risk_level="yellow",
                after={"media_task": task, "output_asset": output_asset},
                request_id=request_id,
                metadata={"trusted_internal_adapter": True, "raw_body_logged": False, "provider": provider_name},
            )
            uow.commit()
        context_text = self._build_trusted_context_text(task=task, output_asset=output_asset)
        bundle = bridge.finish(
            invocation_id=str(invocation["id"]),
            status="succeeded",
            output_data={
                "status": "ok",
                "provider": provider_name,
                "task_kind": task_kind,
                "output_asset_id": output_asset.get("id") if output_asset else None,
            },
            source_type="media_task",
            source_id=str(task["id"]),
            source_version_id=str(task.get("provider_response_hash") or finished_at),
            context_text=context_text,
            context={
                "media_task_id": task["id"],
                "task_kind": task_kind,
                "provider_name": provider_name,
                "output_asset_id": output_asset.get("id") if output_asset else None,
                "raw_binary_sent_to_main_model": False,
            },
            metadata={"stage": "V42-BE-MEDIA-01-R1", "trusted_result_auto_granted": False},
        )
        frozen = bundle["capability_context_result"]
        if frozen is None:
            raise AppError("PTA-MEDIA01-0501", "Trusted media task did not produce a frozen capability result.", 500)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tasks is not None
            task = uow.media_tasks.attach_capability_result(str(task["id"]), result_id=str(frozen["id"]))
            uow.commit()
        return {
            "media_task": task,
            "input_asset": input_asset,
            "output_asset": output_asset,
            "capability_invocation": bundle["capability_invocation"],
            "capability_context_result": frozen,
            "receipt_mode": "unified",
        }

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

    def confirm_task(
        self,
        *,
        task_id: str,
        create_output_asset: bool = True,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tasks is not None
            assert uow.media_assets is not None
            assert uow.canvas_states is not None
            assert uow.canvas_tabs is not None
            assert uow.logs is not None
            before = uow.media_tasks.get(task_id)
            if before is None:
                raise AppError("PTA-M28-TASK-0404", "Media task not found.", 404)
            trusted = before.get("execution_mode") == "trusted_provider"
            if before["status"] == "pending_confirmation":
                output_asset = (
                    uow.media_assets.get(str(before["output_asset_id"]))
                    if before.get("output_asset_id")
                    else None
                )
                if output_asset is None and create_output_asset:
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
                        context_enabled=False if trusted else True,
                        metadata={
                            "generated_by_media_task_id": task_id,
                            "raw_binary_stored_in_db": False,
                            "execution_mode": before.get("execution_mode") or "legacy_untrusted",
                        },
                    )
                    before = uow.media_tasks.attach_output(task_id, output_asset_id=str(output_asset["id"]))
                after = uow.media_tasks.confirm(task_id, status="succeeded")
                if trusted and output_asset is not None and not output_asset.get("context_enabled"):
                    output_asset = uow.media_assets.set_context_enabled(str(output_asset["id"]), context_enabled=True)
                owner_type, owner_id = self._canvas_owner(after)
                canvas = uow.canvas_states.ensure(
                    owner_type=owner_type,
                    owner_id=owner_id,
                    metadata={"created_by": "media01_confirm" if trusted else "m28_media_confirm"},
                )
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
                    metadata={
                        "created_by": "media01_confirm" if trusted else "m28_media_confirm",
                        "context_source": "media_assets",
                        "execution_mode": after.get("execution_mode") or "legacy_untrusted",
                    },
                )
                canvas = uow.canvas_states.set_active_tab(str(canvas["id"]), active_tab_key=str(tab["tab_key"]))
                uow.logs.insert(
                    log_type="media_log",
                    action_type="media.task.confirm",
                    actor_type=request_context.actor_type if request_context else "user",
                    actor_id=request_context.actor_id if request_context else None,
                    target_type="media_tasks",
                    target_id=task_id,
                    risk_level="yellow",
                    before=before,
                    after={"media_task": after, "output_asset": output_asset, "canvas_tab": tab},
                    request_id=request_id,
                    metadata={
                        "confirmed_by_user": True,
                        "context_source": "media_assets",
                        "trusted_provider": trusted,
                        "context_grant_is_not_permission_grant": True,
                    },
                )
                uow.commit()
            elif trusted and before["status"] == "succeeded":
                after = before
                output_asset = (
                    uow.media_assets.get(str(before["output_asset_id"]))
                    if before.get("output_asset_id")
                    else None
                )
                canvas = None
                tab = None
                uow.commit()
            else:
                raise AppError("PTA-M28-TASK-1003", "Only pending media tasks can be confirmed.", 400)
        frozen = None
        if trusted and after["status"] == "succeeded":
            if request_context is None:
                raise AppError("PTA-AUTH-0401", "A trusted local session is required.", 401)
            result_id = str(after.get("capability_context_result_id") or "")
            if not result_id:
                raise AppError("PTA-MEDIA01-0502", "Trusted media task is missing its frozen capability result.", 500)
            frozen = CapabilityResultService(self._settings).grant_context(result_id, request_context=request_context)
        return {
            "media_task": after,
            "output_asset": output_asset,
            "canvas_state": canvas,
            "canvas_tab": tab,
            "capability_context_result": frozen,
        }

    def reject_task(
        self,
        *,
        task_id: str,
        reason: str = "Rejected by user.",
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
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
                actor_type=request_context.actor_type if request_context else "user",
                actor_id=request_context.actor_id if request_context else None,
                target_type="media_tasks",
                target_id=task_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        frozen = None
        if before.get("execution_mode") == "trusted_provider" and before.get("capability_context_result_id"):
            if request_context is None:
                raise AppError("PTA-AUTH-0401", "A trusted local session is required.", 401)
            frozen = CapabilityResultService(self._settings).revoke_context(
                str(before["capability_context_result_id"]), request_context=request_context
            )
        return {"media_task": after, "capability_context_result": frozen}

    def _validate_config_provider(
        self,
        *,
        provider_name: str,
        api_base_url: str,
        api_key_ref_id: str | None,
    ) -> tuple[str, str]:
        normalized = provider_name.strip().lower() or "manual"
        endpoint = api_base_url.strip()
        if normalized == "manual":
            return normalized, endpoint
        if not api_key_ref_id:
            raise AppError("PTA-MEDIA01-KEY-1000", "Trusted Media Provider config requires an API key reference.", 400)
        self._providers.build(
            normalized,
            endpoint=endpoint,
            allow_insecure_local_http=self._settings.media_allow_insecure_local_http,
        )
        return normalized, endpoint.rstrip("/")

    def _validate_trusted_owner_and_config(
        self,
        *,
        space_id: str,
        project_id: str | None,
        conversation_id: str | None,
        task_kind: str,
        provider_config_id: str,
        input_asset_id: str | None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_tool_configs is not None
            assert uow.media_assets is not None
            config = uow.media_tool_configs.get(provider_config_id)
            if config is None:
                raise AppError("PTA-M28-CONFIG-0404", "Media config not found.", 404)
            if not config.get("enabled"):
                raise AppError("PTA-MEDIA01-CONFIG-0409", "Media config is disabled.", 409)
            if str(config.get("tool_kind") or "") != task_kind:
                raise AppError("PTA-M28-TASK-1002", "Provider config kind does not match task kind.", 400)
            if conversation_id is not None:
                assert uow.conversations is not None
                conversation = uow.conversations.get_conversation(conversation_id)
                if conversation is None:
                    raise AppError("PTA-M06-CONVERSATION-0404", "Conversation not found.", 404)
                if str(conversation.get("space_id") or "") != space_id:
                    raise AppError("PTA-MEDIA01-SCOPE-0403", "Conversation does not belong to the requested Space.", 403)
            if project_id is not None:
                assert uow.projects is not None
                project = uow.projects.get(project_id)
                if project is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
                if str(project.get("default_space_id") or "") != space_id:
                    raise AppError("PTA-MEDIA01-SCOPE-0403", "Project does not belong to the requested Space.", 403)
            config_project = config.get("project_id")
            if config_project is not None and str(config_project) != str(project_id or ""):
                raise AppError("PTA-MEDIA01-SCOPE-0403", "Project-scoped Media config cannot be used outside its Project.", 403)
            input_asset = uow.media_assets.get(input_asset_id) if input_asset_id else None
            if input_asset_id and input_asset is None:
                raise AppError("PTA-M28-ASSET-0404", "Media asset not found.", 404)
            if input_asset is not None:
                owns_conversation = conversation_id is not None and str(input_asset.get("conversation_id") or "") == conversation_id
                owns_project = project_id is not None and str(input_asset.get("project_id") or "") == project_id
                if not (owns_conversation or owns_project):
                    raise AppError("PTA-MEDIA01-SCOPE-0403", "Input media asset is outside the requested owner scope.", 403)
                kind = str(input_asset.get("asset_kind") or "")
                if task_kind in {"image_understanding", "ocr"} and kind not in {"image", "generated_image"}:
                    raise AppError("PTA-MEDIA01-ASSET-0409", "Image task requires an image asset.", 409)
                if task_kind == "speech_to_text" and kind not in {"audio", "generated_audio"}:
                    raise AppError("PTA-MEDIA01-ASSET-0409", "Speech-to-text requires an audio asset.", 409)
            uow.commit()
        if str(config.get("provider_name") or "").strip().lower() == "manual":
            raise AppError("PTA-MEDIA01-PROVIDER-0409", "Manual ingestion configs cannot execute as trusted providers.", 409)
        self._validate_config_provider(
            provider_name=str(config.get("provider_name") or ""),
            api_base_url=str(config.get("api_base_url") or ""),
            api_key_ref_id=str(config.get("api_key_ref") or "") or None,
        )
        return config, input_asset

    def _safe_filename(self, value: str) -> str:
        raw = Path(value or "asset.bin").name
        cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._")
        return (cleaned or "asset.bin")[:180]

    def _write_asset_bytes(self, *, asset_id: str, filename: str, content: bytes) -> tuple[str, str]:
        root = self._settings.media_storage_path.resolve()
        root.mkdir(parents=True, exist_ok=True)
        asset_dir = (root / asset_id).resolve()
        if root != asset_dir.parent:
            raise AppError("PTA-MEDIA01-STORAGE-0403", "Unsafe media asset storage path.", 403)
        asset_dir.mkdir(parents=True, exist_ok=True)
        safe_name = self._safe_filename(filename)
        target = (asset_dir / safe_name).resolve()
        if asset_dir not in target.parents:
            raise AppError("PTA-MEDIA01-STORAGE-0403", "Unsafe media asset filename.", 403)
        temp = asset_dir / f".{safe_name}.{os.getpid()}.tmp"
        with temp.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
        checksum = hashlib.sha256(content).hexdigest()
        return f"media://{asset_id}/{safe_name}", checksum

    def _delete_asset_storage(self, asset_id: str) -> None:
        root = self._settings.media_storage_path.resolve()
        target = (root / asset_id).resolve()
        if target.parent == root and target.exists():
            shutil.rmtree(target, ignore_errors=True)

    def _read_asset_bytes(self, asset: dict[str, Any]) -> bytes:
        storage_ref = str(asset.get("storage_ref") or "")
        prefix = f"media://{asset['id']}/"
        if not storage_ref.startswith(prefix):
            raise AppError("PTA-MEDIA01-STORAGE-0409", "Trusted media execution requires a server-owned media:// asset.", 409)
        relative_name = storage_ref[len(prefix):]
        if not relative_name or "/" in relative_name or "\\" in relative_name:
            raise AppError("PTA-MEDIA01-STORAGE-0403", "Unsafe media storage reference.", 403)
        root = self._settings.media_storage_path.resolve()
        target = (root / str(asset["id"]) / relative_name).resolve()
        if root not in target.parents or not target.is_file():
            raise AppError("PTA-MEDIA01-STORAGE-0404", "Media asset binary is unavailable.", 404)
        size = target.stat().st_size
        if size > self._settings.media_max_input_bytes:
            raise AppError("PTA-MEDIA01-ASSET-1002", "Input media exceeds the configured size limit.", 413)
        content = target.read_bytes()
        checksum = hashlib.sha256(content).hexdigest()
        expected = str(asset.get("checksum_sha256") or "")
        if expected and checksum != expected:
            raise AppError("PTA-MEDIA01-STORAGE-0500", "Media asset checksum mismatch.", 500)
        if int(asset.get("size_bytes") or 0) not in {0, len(content)}:
            raise AppError("PTA-MEDIA01-STORAGE-0500", "Media asset size mismatch.", 500)
        return content

    def _build_trusted_context_text(
        self,
        *,
        task: dict[str, Any],
        output_asset: dict[str, Any] | None,
    ) -> str:
        return (
            f"Trusted media result: {task['task_kind']}\n"
            f"Provider: {task.get('provider_name') or 'unknown'}\n"
            "Boundary: this server-owned Provider output is a frozen tool result only. Raw image/audio binary is not sent to the main model, "
            "and this result grants no file, network, memory, Notebook, Room, Project, shell, or operating-system permissions.\n"
            f"Prompt: {task.get('prompt_text') or 'none'}\n"
            f"Result text: {task.get('result_text') or 'no textual result'}\n"
            f"Output asset: {output_asset.get('display_name') if output_asset else 'none'}"
        )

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
            ("Boundary: MEDIA-01 server-owned Provider output is frozen and separately authorized for context; "
             "it grants no new permissions and does not generate the final answer."
             if task.get("execution_mode") == "trusted_provider"
             else "Boundary: this result came from the legacy client-ingestion shell and is not a trusted Provider receipt."),
            f"Prompt: {task.get('prompt_text') or 'none'}",
            f"Result: {task.get('result_text') or 'empty'}",
        ]
        if output_asset is not None:
            lines.append(f"Output asset: {output_asset['display_name']} ({output_asset['asset_kind']})")
        return "\n".join(lines)
