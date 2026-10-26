"""M27 search configuration and evidence-pack service."""

from __future__ import annotations

from typing import Any
from datetime import datetime, timezone
import hashlib
import json

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.providers.contracts import ProviderError
from private_ai_terminal.search.brave import BRAVE_WEB_SEARCH_ENDPOINT
from private_ai_terminal.search.contracts import SearchProviderRequest
from private_ai_terminal.search.registry import SearchProviderRegistry
from private_ai_terminal.services.api_key_service import ApiKeyService
from private_ai_terminal.services.capability_result_service import CapabilityResultService
from private_ai_terminal.services.capability_runtime_bridge_service import CapabilityRuntimeBridgeService
from private_ai_terminal.services.request_scope_service import RequestScopeService

MAX_RAW_RESULTS = 20
MAX_SNIPPET_CHARS = 700
MAX_SUMMARY_CHARS = 8_000


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class SearchService:
    def __init__(self, settings: Settings, *, provider_registry: SearchProviderRegistry | None = None) -> None:
        self._settings = settings
        self._providers = provider_registry or SearchProviderRegistry()
        self._scope = RequestScopeService(settings)

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            configs = uow.search_tool_configs.list(limit=100)
            runs = uow.search_runs.list(limit=100)
            evidence_count = sum(len(uow.search_evidence_items.list_by_run(str(run["id"]))) for run in runs[:50])
            uow.commit()
        return {
            "search_tool_configs": configs,
            "search_runs": runs,
            "search_evidence_item_count": evidence_count,
            "m27_boundaries": {
                "first_search_requires_confirmation": True,
                "raw_search_results_are_logged": True,
                "evidence_pack_enters_context_only_after_confirmation": True,
                "small_model_final_answer": False,
                "small_model_permission_judgment": False,
                "trusted_provider_adapter": "search01_server_owned",
                "trusted_provider_names": list(self._providers.supported_names()),
                "client_raw_results_trusted": False,
                "trusted_result_auto_granted": False,
                "trusted_context_requires_same_space_turn_model": True,
            },
        }

    def create_config(
        self,
        *,
        project_id: str | None,
        name: str,
        provider_name: str = "manual",
        api_base_url: str = "",
        api_key_ref: str | None = None,
        enabled: bool = True,
        auto_allow_in_project: bool = False,
        default_result_limit: int = 5,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not name.strip():
            raise AppError("PTA-M27-CONFIG-1001", "Search config name is required.", 400)
        provider_name, api_base_url = self._validate_config_provider(
            provider_name=provider_name,
            api_base_url=api_base_url,
            api_key_ref_id=api_key_ref,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            assert uow.logs is not None
            config = uow.search_tool_configs.create(
                project_id=project_id,
                name=name,
                provider_name=provider_name,
                api_base_url=api_base_url,
                api_key_ref=api_key_ref,
                enabled=enabled,
                auto_allow_in_project=auto_allow_in_project,
                default_result_limit=max(1, min(default_result_limit, 20)),
                metadata={"secret_values_stored": False, **(metadata or {})},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="search.config.create",
                actor_type="user",
                target_type="search_tool_configs",
                target_id=str(config["id"]),
                risk_level="green",
                after=config,
                request_id=request_id,
            )
            uow.commit()
        return {"search_tool_config": config}

    def list_configs(self, *, project_id: str | None = None, enabled: bool | None = None) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            configs = uow.search_tool_configs.list(project_id=project_id, enabled=enabled)
            uow.commit()
        return configs

    def set_config_enabled(self, *, config_id: str, enabled: bool, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            assert uow.logs is not None
            before = uow.search_tool_configs.get(config_id)
            if before is None:
                raise AppError("PTA-M27-CONFIG-0404", "Search config not found.", 404)
            after = uow.search_tool_configs.set_enabled(config_id, enabled=enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="search.config.enabled.update",
                actor_type="user",
                target_type="search_tool_configs",
                target_id=config_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"search_tool_config": after}

    def preflight_config_create(
        self,
        *,
        project_id: str | None,
        name: str,
        provider_name: str = "manual",
        api_base_url: str = "",
        api_key_ref_id: str | None = None,
        enabled: bool = True,
        auto_allow_in_project: bool = False,
        default_result_limit: int = 5,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not name.strip():
            raise AppError("PTA-M27-CONFIG-1001", "Search config name is required.", 400)
        provider_name, api_base_url = self._validate_config_provider(
            provider_name=provider_name,
            api_base_url=api_base_url,
            api_key_ref_id=api_key_ref_id,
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
            "name": name.strip(),
            "provider_name": provider_name.strip() or "manual",
            "api_base_url": api_base_url,
            "api_key_ref_id": api_key_ref_id,
            "enabled": bool(enabled),
            "auto_allow_in_project": bool(auto_allow_in_project),
            "default_result_limit": max(1, min(default_result_limit, 20)),
            "metadata": {"secret_values_stored": False, **(metadata or {})},
        }

    def preflight_config_mutation(self, config_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            row = uow.search_tool_configs.get(config_id)
            uow.commit()
        if row is None:
            raise AppError("PTA-M27-CONFIG-0404", "Search config not found.", 404)
        return row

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
        assert uow.search_tool_configs is not None
        assert uow.logs is not None
        if action_type == "search_config.create":
            name = str(payload.get("name") or "").strip()
            if not name:
                raise AppError("PTA-M27-CONFIG-1001", "Search config name is required.", 400)
            project_id = payload.get("project_id")
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(str(project_id)) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            api_key_ref_id = payload.get("api_key_ref_id")
            provider_name, api_base_url = self._validate_config_provider(
                provider_name=str(payload.get("provider_name") or "manual"),
                api_base_url=str(payload.get("api_base_url") or ""),
                api_key_ref_id=str(api_key_ref_id) if api_key_ref_id is not None else None,
            )
            if api_key_ref_id is not None:
                assert uow.api_key_refs is not None
                if uow.api_key_refs.get(str(api_key_ref_id)) is None:
                    raise AppError("PTA-KEY-0404", "API key reference not found.", 404)
            config = uow.search_tool_configs.create(
                project_id=str(project_id) if project_id is not None else None,
                name=name,
                provider_name=provider_name,
                api_base_url=api_base_url,
                api_key_ref=str(api_key_ref_id) if api_key_ref_id is not None else None,
                enabled=bool(payload.get("enabled", True)),
                auto_allow_in_project=bool(payload.get("auto_allow_in_project", False)),
                default_result_limit=max(1, min(int(payload.get("default_result_limit") or 5), 20)),
                metadata=dict(payload.get("metadata") or {}),
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="search.config.create",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="search_tool_configs",
                target_id=str(config["id"]),
                risk_level="yellow",
                after=config,
                request_id=pending.get("request_id"),
                metadata={"pending_change_id": pending["id"], "secret_values_stored": False},
            )
            return {"applied": True, "framework": action_type, "search_tool_config": config}
        if action_type in {"search_config.enable", "search_config.disable"}:
            config_id = str(payload.get("config_id") or item.get("target_id") or "")
            before = uow.search_tool_configs.get(config_id)
            if before is None:
                raise AppError("PTA-M27-CONFIG-0404", "Search config not found.", 404)
            if dict(item.get("before") or {}) != before:
                raise AppError("PTA-PENDING-STALE-0409", "Search configuration changed after proposal.", 409)
            after = uow.search_tool_configs.set_enabled(config_id, enabled=action_type == "search_config.enable")
            uow.logs.insert(
                log_type="mutation_log",
                action_type="search.config.enabled.update",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="search_tool_configs",
                target_id=config_id,
                risk_level="yellow",
                before=before,
                after=after,
                request_id=pending.get("request_id"),
                metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"},
            )
            return {"applied": True, "framework": action_type, "search_tool_config": after}
        raise AppError("PTA-PENDING-1004", "No search configuration applier exists for this change type.", 501)

    def create_run(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        query_text: str,
        provider_config_id: str | None = None,
        raw_results: list[dict[str, Any]] | None = None,
        conflicts: list[str] | None = None,
        missing_info: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not query_text.strip():
            raise AppError("PTA-M27-RUN-1001", "Search query is required.", 400)
        if len(query_text.strip()) > 2_000:
            raise AppError("PTA-SEARCH01-1002", "Search query is too long.", 400)
        if project_id is None and conversation_id is None:
            raise AppError("PTA-M27-RUN-1002", "Search run requires project_id or conversation_id.", 400)
        normalized_results = self._normalize_raw_results(raw_results or [])
        generated_missing = list(missing_info or [])
        if not normalized_results:
            generated_missing.append("No raw search results were supplied to the M27 minimal search ingestion path.")
        evidence_pack = self._build_evidence_pack(
            query_text=query_text,
            raw_results=normalized_results,
            conflicts=conflicts or [],
            missing_info=generated_missing,
        )
        summary_text = str(evidence_pack.get("compressed_context_for_main_model") or "")[:MAX_SUMMARY_CHARS]
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            assert uow.logs is not None
            if provider_config_id is not None:
                assert uow.search_tool_configs is not None
                if uow.search_tool_configs.get(provider_config_id) is None:
                    raise AppError("PTA-M27-CONFIG-0404", "Search config not found.", 404)
            run = uow.search_runs.create(
                project_id=project_id,
                conversation_id=conversation_id,
                provider_config_id=provider_config_id,
                query_text=query_text,
                raw_results=normalized_results,
                evidence_pack=evidence_pack,
                summary_text=summary_text,
                conflicts=conflicts or [],
                missing_info=generated_missing,
                requires_confirmation=True,
                metadata={
                    "source": "m27_client_result_ingestion",
                    "execution_trust": "legacy_untrusted",
                    "client_raw_results_trusted": False,
                    "final_answer_generated_by_search_layer": False,
                    **(metadata or {}),
                },
            )
            items = self._insert_evidence_items(uow, run_id=str(run["id"]), raw_results=normalized_results)
            uow.logs.insert(
                log_type="search_log",
                action_type="search.run.create",
                actor_type="user",
                target_type="search_runs",
                target_id=str(run["id"]),
                risk_level="yellow",
                after={"search_run": run, "evidence_items": items},
                request_id=request_id,
                metadata={"requires_confirmation": True, "source_count": len(items)},
            )
            uow.commit()
        return {"search_run": run, "search_evidence_items": items, "evidence_pack": evidence_pack}

    def execute_trusted_run(
        self,
        *,
        space_id: str,
        turn_id: str,
        model_instance_id: str,
        project_id: str | None,
        conversation_id: str | None,
        provider_config_id: str,
        query_text: str,
        result_limit: int | None,
        country: str | None,
        search_lang: str | None,
        ui_lang: str | None,
        freshness: str | None,
        safesearch: str,
        extra_snippets: bool,
        request_context: RequestContext,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not space_id.strip() or not turn_id.strip() or not model_instance_id.strip():
            raise AppError("PTA-SEARCH01-1000", "space_id, turn_id, and model_instance_id are required.", 400)
        if not query_text.strip():
            raise AppError("PTA-M27-RUN-1001", "Search query is required.", 400)
        if len(query_text.strip()) > 2_000:
            raise AppError("PTA-SEARCH01-1002", "Search query is too long.", 400)
        if project_id is None and conversation_id is None:
            raise AppError("PTA-M27-RUN-1002", "Search run requires project_id or conversation_id.", 400)
        self._scope.assert_space_access(request_context, space_id, mutation=True)
        config = self._validate_trusted_owner_and_config(
            space_id=space_id,
            project_id=project_id,
            conversation_id=conversation_id,
            provider_config_id=provider_config_id,
        )
        provider_name = str(config.get("provider_name") or "").strip().lower()
        provider = self._providers.get(provider_name)
        key_ref_id = str(config.get("api_key_ref") or "").strip()
        if not key_ref_id:
            raise AppError("PTA-SEARCH01-KEY-1000", "Trusted Search Provider config requires an API key reference.", 400)
        key_record, api_key = ApiKeyService(self._settings).resolve_secret(key_ref_id)
        if "brave" not in str(key_record.get("provider_name") or "").lower() and provider_name == "brave_web":
            raise AppError("PTA-SEARCH01-KEY-0409", "Search credential provider does not match the configured adapter.", 409)
        limit = max(1, min(int(result_limit or config.get("default_result_limit") or 5), 20))
        if safesearch not in {"off", "moderate", "strict"}:
            raise AppError("PTA-SEARCH01-1001", "safesearch must be off, moderate, or strict.", 400)
        provider_request = SearchProviderRequest(
            query_text=query_text.strip(), result_limit=limit, country=country, search_lang=search_lang,
            ui_lang=ui_lang, freshness=freshness, safesearch=safesearch,
            extra_snippets=bool(extra_snippets), timeout_seconds=20.0, request_id=request_id,
        )
        request_shape = {
            "query_text": provider_request.query_text,
            "result_limit": provider_request.result_limit,
            "country": provider_request.country,
            "search_lang": provider_request.search_lang,
            "ui_lang": provider_request.ui_lang,
            "freshness": provider_request.freshness,
            "safesearch": provider_request.safesearch,
            "extra_snippets": provider_request.extra_snippets,
            "provider_name": provider_name,
            "provider_config_id": provider_config_id,
        }
        started_at = _utc_now()
        bridge = CapabilityRuntimeBridgeService(self._settings)
        invocation = bridge.start(
            capability_key="web_search", space_id=space_id, turn_id=turn_id,
            model_instance_id=model_instance_id, actor_type=request_context.actor_type,
            actor_id=request_context.actor_id, input_data={**request_shape, "operation": "search"},
            metadata={"stage": "V42-BE-SEARCH-01-R1", "provider_config_id": provider_config_id},
        )
        try:
            provider_response = provider.search(provider_request, api_key=api_key)
        except ProviderError as exc:
            bridge.finish(
                invocation_id=str(invocation["id"]), status="failed",
                output_data={"status": "failed", "provider": provider_name, "result_count": 0},
                error_code=exc.code, error_message=exc.public_message,
            )
            raise AppError(exc.code, exc.public_message, exc.status_code, details={"retryable": exc.retryable}) from exc
        except Exception as exc:
            public_message = "Search Provider execution failed unexpectedly."
            bridge.finish(
                invocation_id=str(invocation["id"]), status="failed",
                output_data={"status": "failed", "provider": provider_name, "result_count": 0},
                error_code="PTA-SEARCH-PROVIDER-UNEXPECTED", error_message=public_message,
            )
            raise AppError("PTA-SEARCH-PROVIDER-UNEXPECTED", public_message, 502, details={"retryable": False}) from exc
        if str(provider_response.provider_name).strip().lower() != provider_name:
            public_message = "Search Provider response identity did not match the configured adapter."
            bridge.finish(
                invocation_id=str(invocation["id"]), status="failed",
                output_data={"status": "failed", "provider": provider_name, "result_count": 0},
                error_code="PTA-SEARCH-PROVIDER-IDENTITY", error_message=public_message,
            )
            raise AppError("PTA-SEARCH-PROVIDER-IDENTITY", public_message, 502)
        normalized_results = self._normalize_raw_results(list(provider_response.results))
        finished_at = _utc_now()
        response_shape = {
            "provider_name": provider_response.provider_name,
            "results": normalized_results,
            "request_metadata": provider_response.request_metadata,
            "response_metadata": provider_response.response_metadata,
        }
        generated_missing: list[str] = []
        if not normalized_results:
            generated_missing.append("The trusted Search Provider returned no usable web results.")
        evidence_pack = self._build_evidence_pack(
            query_text=query_text, raw_results=normalized_results, conflicts=[], missing_info=generated_missing,
        )
        summary_text = str(evidence_pack.get("compressed_context_for_main_model") or "")[:MAX_SUMMARY_CHARS]
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            assert uow.logs is not None
            run = uow.search_runs.create(
                project_id=project_id, conversation_id=conversation_id, provider_config_id=provider_config_id,
                query_text=query_text, raw_results=normalized_results, evidence_pack=evidence_pack,
                summary_text=summary_text, conflicts=[], missing_info=generated_missing,
                requires_confirmation=True, requested_by=request_context.actor_type,
                metadata={
                    "source": "search01_trusted_provider_adapter",
                    "execution_trust": "trusted_internal_adapter",
                    "client_raw_results_trusted": False,
                    "provider_request_metadata": provider_response.request_metadata,
                    "provider_response_metadata": provider_response.response_metadata,
                    "raw_provider_response_stored": False,
                    "final_answer_generated_by_search_layer": False,
                },
                execution_mode="trusted_provider", provider_name=provider_name,
                capability_invocation_id=str(invocation["id"]),
                provider_request_hash=_canonical_hash(request_shape),
                provider_response_hash=_canonical_hash(response_shape),
                provider_started_at=started_at, provider_finished_at=finished_at,
            )
            items = self._insert_evidence_items(uow, run_id=str(run["id"]), raw_results=normalized_results)
            uow.logs.insert(
                log_type="search_log", action_type="search.provider.execute", actor_type=request_context.actor_type,
                actor_id=request_context.actor_id, target_type="search_runs", target_id=str(run["id"]),
                risk_level="yellow", after={"search_run": run, "evidence_item_count": len(items)},
                request_id=request_id,
                metadata={"trusted_internal_adapter": True, "provider": provider_name, "raw_body_logged": False},
            )
            uow.commit()
        context_text = self._build_trusted_context_text(run=run, items=items)
        bundle = bridge.finish(
            invocation_id=str(invocation["id"]), status="succeeded",
            output_data={"status": "ok", "provider": provider_name, "result_count": len(items), "source_count": len(items)},
            source_type="search_run", source_id=str(run["id"]),
            source_version_id=str(run.get("provider_response_hash") or finished_at),
            context_text=context_text,
            context={
                "search_run_id": run["id"], "query_text": run["query_text"], "provider_name": provider_name,
                "source_count": len(items), "provider_request_hash": run.get("provider_request_hash"),
                "provider_response_hash": run.get("provider_response_hash"),
            },
            metadata={"search01_trusted_provider": True, "context_requires_user_confirmation": True},
        )
        frozen = bundle.get("capability_context_result")
        if frozen is None:
            raise AppError("PTA-SEARCH01-0500", "Trusted Search Provider result was not frozen.", 500)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            run = uow.search_runs.set_receipt_links(
                str(run["id"]), capability_invocation_id=str(invocation["id"]),
                capability_context_result_id=str(frozen["id"]),
            )
            uow.commit()
        return {
            "search_run": run, "search_evidence_items": items, "evidence_pack": evidence_pack,
            "capability_invocation": bundle["capability_invocation"],
            "capability_context_result": frozen, "receipt_mode": "unified",
        }

    def list_runs(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            runs = uow.search_runs.list(project_id=project_id, conversation_id=conversation_id, status=status)
            uow.commit()
        return runs

    def get_run(self, *, run_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            run = uow.search_runs.get(run_id)
            if run is None:
                raise AppError("PTA-M27-RUN-0404", "Search run not found.", 404)
            items = uow.search_evidence_items.list_by_run(run_id)
            uow.commit()
        return {"search_run": run, "search_evidence_items": items}

    def confirm_run(
        self,
        *,
        run_id: str,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            assert uow.canvas_states is not None
            assert uow.canvas_tabs is not None
            assert uow.logs is not None
            before = uow.search_runs.get(run_id)
            if before is None:
                raise AppError("PTA-M27-RUN-0404", "Search run not found.", 404)
            trusted = before.get("execution_mode") == "trusted_provider"
            if before["status"] == "pending_confirmation":
                final_status = (
                    "succeeded"
                    if trusted or int(before.get("source_count") or 0) > 0
                    else "failed"
                )
                after = uow.search_runs.confirm(run_id, status=final_status)
                items = uow.search_evidence_items.list_by_run(run_id)
                self._upsert_canvas_search(uow, run=after, items=items)
                uow.logs.insert(
                    log_type="search_log",
                    action_type="search.run.confirm",
                    actor_type=(request_context.actor_type if request_context else "user"),
                    actor_id=(request_context.actor_id if request_context else None),
                    target_type="search_runs",
                    target_id=run_id,
                    risk_level="yellow",
                    before=before,
                    after={"search_run": after, "evidence_items": items},
                    request_id=request_id,
                    metadata={
                        "confirmed_by_user": True,
                        "context_source": "web_search",
                        "trusted_provider": trusted,
                        "context_grant_is_not_permission_grant": True,
                    },
                )
                uow.commit()
            elif trusted and before["status"] == "succeeded":
                after = before
                items = uow.search_evidence_items.list_by_run(run_id)
                uow.commit()
            else:
                raise AppError("PTA-M27-RUN-1003", "Only pending search runs can be confirmed.", 400)
        frozen = None
        if trusted and after["status"] == "succeeded":
            if request_context is None:
                raise AppError("PTA-AUTH-0401", "A trusted local session is required.", 401)
            result_id = str(after.get("capability_context_result_id") or "")
            if not result_id:
                raise AppError("PTA-SEARCH01-0501", "Trusted search run is missing its frozen capability result.", 500)
            frozen = CapabilityResultService(self._settings).grant_context(result_id, request_context=request_context)
        return {"search_run": after, "search_evidence_items": items, "capability_context_result": frozen}

    def reject_run(
        self,
        *,
        run_id: str,
        reason: str = "Rejected by user.",
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.logs is not None
            before = uow.search_runs.get(run_id)
            if before is None:
                raise AppError("PTA-M27-RUN-0404", "Search run not found.", 404)
            if before["status"] != "pending_confirmation":
                raise AppError("PTA-M27-RUN-1004", "Only pending search runs can be rejected.", 400)
            after = uow.search_runs.reject(run_id, reason=reason)
            uow.logs.insert(
                log_type="search_log",
                action_type="search.run.reject",
                actor_type=(request_context.actor_type if request_context else "user"),
                actor_id=(request_context.actor_id if request_context else None),
                target_type="search_runs",
                target_id=run_id,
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
        return {"search_run": after, "capability_context_result": frozen}

    def _validate_config_provider(
        self,
        *,
        provider_name: str,
        api_base_url: str,
        api_key_ref_id: str | None,
    ) -> tuple[str, str]:
        normalized = provider_name.strip().lower() or "manual"
        base_url = api_base_url.strip()
        if normalized == "manual":
            return normalized, base_url
        self._providers.get(normalized)
        if not api_key_ref_id:
            raise AppError(
                "PTA-SEARCH01-KEY-1000",
                "Trusted Search Provider config requires an API key reference.",
                400,
            )
        if normalized == "brave_web":
            if base_url and base_url.rstrip("/") != "https://api.search.brave.com":
                raise AppError(
                    "PTA-SEARCH01-ENDPOINT-0409",
                    "Brave Web Search uses a fixed official HTTPS endpoint.",
                    409,
                )
            base_url = "https://api.search.brave.com"
        return normalized, base_url

    def _validate_trusted_owner_and_config(
        self,
        *,
        space_id: str,
        project_id: str | None,
        conversation_id: str | None,
        provider_config_id: str,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            config = uow.search_tool_configs.get(provider_config_id)
            if config is None:
                raise AppError("PTA-M27-CONFIG-0404", "Search config not found.", 404)
            if not config.get("enabled"):
                raise AppError("PTA-SEARCH01-CONFIG-0409", "Search config is disabled.", 409)
            if conversation_id is not None:
                assert uow.conversations is not None
                conversation = uow.conversations.get_conversation(conversation_id)
                if conversation is None:
                    raise AppError("PTA-M06-CONVERSATION-0404", "Conversation not found.", 404)
                if str(conversation.get("space_id")) != space_id:
                    raise AppError("PTA-SEARCH01-SCOPE-0403", "Conversation does not belong to the requested Space.", 403)
            if project_id is not None:
                assert uow.projects is not None
                project = uow.projects.get(project_id)
                if project is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
                if str(project.get("default_space_id") or "") != space_id:
                    raise AppError("PTA-SEARCH01-SCOPE-0403", "Project does not belong to the requested Space.", 403)
            config_project = config.get("project_id")
            if config_project is not None and str(config_project) != str(project_id or ""):
                raise AppError("PTA-SEARCH01-SCOPE-0403", "Project-scoped Search config cannot be used outside its Project.", 403)
            uow.commit()
        if str(config.get("provider_name") or "").strip().lower() == "manual":
            raise AppError("PTA-SEARCH01-PROVIDER-0409", "Manual ingestion configs cannot execute as trusted providers.", 409)
        return config

    def _build_trusted_context_text(self, *, run: dict[str, Any], items: list[dict[str, Any]]) -> str:
        source_lines = []
        for item in items[:10]:
            source_lines.append(
                f"- {item.get('title') or 'Untitled'} ({item.get('url') or 'no url'}): {item.get('snippet') or ''}"
            )
        return (
            f"Trusted web search evidence for query: {run['query_text']}\n"
            f"Provider: {run.get('provider_name') or 'unknown'}; source_count={len(items)}\n"
            "Boundary: this server-owned provider output is evidence only. It does not grant file, network, "
            "memory, Notebook, Room, Project, shell, or operating-system permissions, and the search layer does not produce the final answer.\n"
            f"Summary:\n{run.get('summary_text') or 'no summary'}\n"
            f"Sources:\n" + ("\n".join(source_lines) if source_lines else "no sources")
        )

    def _normalize_raw_results(self, raw_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for index, raw in enumerate(raw_results[:MAX_RAW_RESULTS], start=1):
            url = str(raw.get("url") or raw.get("href") or "").strip()
            title = str(raw.get("title") or raw.get("name") or f"Search result {index}").strip()
            snippet = str(raw.get("snippet") or raw.get("content") or raw.get("summary") or "").strip()
            if not title and not url and not snippet:
                continue
            dedupe_key = url or f"{title}|{snippet[:80]}"
            if dedupe_key in seen_urls:
                continue
            seen_urls.add(dedupe_key)
            normalized.append(
                {
                    "rank": len(normalized) + 1,
                    "title": title[:300],
                    "url": url[:1000],
                    "source_name": str(raw.get("source_name") or raw.get("source") or raw.get("domain") or "").strip()[:160],
                    "snippet": snippet[:MAX_SNIPPET_CHARS],
                    "published_at": raw.get("published_at") or raw.get("date"),
                    "credibility_label": str(raw.get("credibility_label") or "unverified"),
                    "metadata": raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {},
                }
            )
        return normalized

    def _build_evidence_pack(
        self,
        *,
        query_text: str,
        raw_results: list[dict[str, Any]],
        conflicts: list[str],
        missing_info: list[str],
    ) -> dict[str, Any]:
        key_facts: list[str] = []
        sources_used: list[dict[str, Any]] = []
        for item in raw_results:
            title = str(item.get("title") or "Untitled")
            snippet = str(item.get("snippet") or "")
            if snippet:
                key_facts.append(f"{title}: {snippet[:240]}")
            sources_used.append(
                {
                    "rank": item.get("rank"),
                    "title": title,
                    "url": item.get("url") or "",
                    "source_name": item.get("source_name") or "",
                    "credibility_label": item.get("credibility_label") or "unverified",
                }
            )
        lines = [f"Search evidence pack for query: {query_text.strip()}"]
        lines.append("Boundary: this is evidence for the main model; the search layer does not produce the final answer or make permission decisions.")
        if key_facts:
            lines.append("Key facts from retrieved sources:")
            lines.extend(f"- {fact}" for fact in key_facts[:10])
        else:
            lines.append("No retrieved source facts are available in this M27 run.")
        if conflicts:
            lines.append("Conflicts or uncertainty:")
            lines.extend(f"- {item}" for item in conflicts[:10])
        if missing_info:
            lines.append("Missing information:")
            lines.extend(f"- {item}" for item in missing_info[:10])
        return {
            "compressed_context_for_main_model": "\n".join(lines)[:MAX_SUMMARY_CHARS],
            "key_facts": key_facts,
            "sources_used": sources_used,
            "duplicate_sources": [],
            "uncertain_or_conflicting": conflicts,
            "missing_info": missing_info,
            "warnings": ["M27 stores source metadata and summaries only; raw pages are not stored as full articles."],
            "source_count": len(raw_results),
        }

    def _insert_evidence_items(self, uow: SQLiteUnitOfWork, *, run_id: str, raw_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        assert uow.search_evidence_items is not None
        items: list[dict[str, Any]] = []
        for item in raw_results:
            items.append(
                uow.search_evidence_items.create(
                    search_run_id=run_id,
                    rank=int(item.get("rank") or len(items) + 1),
                    title=str(item.get("title") or ""),
                    url=str(item.get("url") or ""),
                    source_name=str(item.get("source_name") or ""),
                    snippet=str(item.get("snippet") or ""),
                    published_at=item.get("published_at"),
                    credibility_label=str(item.get("credibility_label") or "unverified"),
                    used_in_answer=True,
                    metadata=item.get("metadata") if isinstance(item.get("metadata"), dict) else {},
                )
            )
        return items

    def _upsert_canvas_search(self, uow: SQLiteUnitOfWork, *, run: dict[str, Any], items: list[dict[str, Any]]) -> None:
        owner_type = "project" if run.get("project_id") else "conversation"
        owner_id = str(run.get("project_id") or run.get("conversation_id"))
        state = uow.canvas_states.get_by_owner(owner_type=owner_type, owner_id=owner_id)
        if state is None:
            state = uow.canvas_states.ensure(owner_type=owner_type, owner_id=owner_id)
        tab_key = f"search-{str(run['id'])[:8]}"
        content = {
            "search_run_id": run["id"],
            "query_text": run["query_text"],
            "status": run["status"],
            "summary_text": run.get("summary_text") or "",
            "source_count": run.get("source_count") or len(items),
            "sources": [
                {"title": item.get("title"), "url": item.get("url"), "source_name": item.get("source_name")}
                for item in items[:10]
            ],
        }
        uow.canvas_tabs.upsert(
            canvas_state_id=str(state["id"]),
            tab_key=tab_key,
            title=f"Search: {str(run['query_text'])[:40]}",
            tab_kind="search_report",
            source_type="search_run",
            source_id=str(run["id"]),
            content_snapshot=json.dumps(content, ensure_ascii=False, sort_keys=True),
            is_pinned=False,
        )
        uow.canvas_states.set_active_tab(str(state["id"]), active_tab_key=tab_key)
