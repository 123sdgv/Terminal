"""Health reporting service for the runtime skeleton."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.repositories.runtime_repository import RuntimeRepository
from private_ai_terminal.services.database_service import DatabaseService


class HealthService:
    """Builds structured health data without touching future business tables."""

    def __init__(self, settings: Settings, runtime_repository: RuntimeRepository) -> None:
        self._settings = settings
        self._runtime_repository = runtime_repository

    def get_health(self) -> dict[str, Any]:
        runtime_status = self._runtime_repository.describe_runtime_storage()
        database_status = DatabaseService(self._settings).status()
        runtime_status["migration"] = database_status["current_version"] or "not_initialized"
        return {
            "status": "ok",
            "service": {
                "name": self._settings.app_name,
                "version": self._settings.app_version,
                "environment": self._settings.app_env,
            },
            "components": {
                "configuration": {
                    "status": "ok",
                    "debug": self._settings.debug,
                    "optional_ai_keys_configured": self._settings.optional_ai_keys_configured,
                },
                "storage": runtime_status,
                "database": {
                    "status": "ok" if database_status["is_latest"] else "not_initialized",
                    "database_schema": database_status["current_version"] or "not_initialized",
                    "latest_schema": database_status["latest_version"],
                    "is_latest": database_status["is_latest"],
                    "database_exists": database_status["database_exists"],
                },
            },
            "business_features": {
                "space_tree": "implemented_in_m03",
                "settings_api": "implemented_in_m03",
                "prompt_version_api": "implemented_in_m03",
                "model_registry": "implemented_in_m04",
                "core_ai_identity_binding": "implemented_in_m04",
                "capability_calculation": "implemented_in_m04",
                "chat": "data_model_implemented_in_m06_no_real_ai",
                "model_invocation": "provider_gateway_implemented_in_m05",
                "memory": "space_object_public_core_private_notebook_and_reference_bridge_implemented_in_m14",
                "space_object_memory_cards": "implemented_in_m11",
                "public_core_memory": "implemented_in_m12",
                "public_memory_chunks": "implemented_in_m12",
                "public_memory_embeddings": "implemented_in_m12_sqlite_metadata",
                "embedding_models": "implemented_in_m12",
                "bge_v1_5_embedding_model": "configured_in_m12",
                "memory_cards": "implemented_in_m11",
                "memory_links": "implemented_in_m11",
                "notebook": "implemented_in_m13",
                "private_notebooks": "implemented_in_m13",
                "private_notebook_databases": "implemented_in_m13",
                "private_notebook_pages": "implemented_in_m13",
                "private_notebook_blocks": "implemented_in_m13",
                "private_notebook_decorations": "implemented_in_m13",
                "api_key_refs": "implemented_in_m05",
                "provider_gateway": "implemented_in_m05",
                "message_versions": "implemented_in_m06",
                "conversation_branches": "implemented_in_m06",
                "audit_logs": "implemented_in_m07",
                "policy_decisions": "implemented_in_m07",
                "pending_changes": "implemented_in_m07",
                "permission_confirmations": "implemented_in_m07",
                "core_ai_invocation": "implemented_in_m08",
                "core_ai_mainline_isolation": "implemented_in_m08",
                "context_builder": "implemented_in_m09",
                "context_build_records": "implemented_in_m09",
                "terminal_shell": "implemented_in_m10",
                "unified_chat_ui": "implemented_in_m10",
                "context_badge_ui": "implemented_in_m10",
                "context_detail_modal": "implemented_in_m10_m14_bridge_detail",
                "v312_simple_ui_shell": "implemented_in_m22",
                "v312_left_navigation": "settings_new_chat_search_history_mcp_project",
                "v312_tool_grid_placeholder": "implemented_in_m22_no_provider_execution",
                "v312_canvas_placeholder": "implemented_in_m22",
                "v312_provider_groups": "implemented_in_m23",
                "v312_provider_configs": "implemented_in_m23_no_secret_storage",
                "v312_model_role_slots": "implemented_in_m23",
                "v312_model_role_assignments": "implemented_in_m23_identity_safe",
                "v312_model_switch_summary": "implemented_in_m24_confirmed_third_person_only",
                "v312_model_switch_raw_message_bridge": "blocked_in_m24",
                "v312_projects": "implemented_in_m25",
                "v312_project_files": "implemented_in_m25_registry_no_binary_storage",
                "v312_canvas_state": "implemented_in_m25_right_drawer_state",
                "v312_project_files_context_source": "implemented_in_m25_context_builder_recorded",
                "v312_python_sandbox": "implemented_in_m26_confirmed_subprocess_runner",
                "v312_python_sandbox_security": "isolated_cwd_sanitized_env_static_network_block",
                "v312_python_sandbox_context_source": "implemented_in_m26_confirmed_results_only",
                "v312_search": "implemented_in_m27_evidence_pack",
                "v312_search_context_source": "implemented_in_m27_confirmed_evidence_only",
                "v312_search_final_answer": "blocked_in_m27_search_layer",
                "v312_media_assets": "implemented_in_m28_registry_no_binary_storage",
                "v312_media_tasks": "implemented_in_m28_confirmed_results_only",
                "v312_media_context_source": "implemented_in_m28_media_assets",
                "v312_realtime_voice": "blocked_in_m28",
                "v312_image_voice": "implemented_in_m28_media_entry_records",
                "v312_image_voice_context_source": "implemented_in_m28_confirmed_media_only",
                "v312_image_voice_raw_binary_context": "blocked_in_m28",
                "v312_mcp_compat": "implemented_in_m29_stdio_streamable_http_sse_registry",
                "v312_mcp_context_source": "implemented_in_m29_confirmed_mcp_tool_results",
                "v312_mcp_browser_direct_stdio": "blocked_in_m29_backend_only",
                "v311_alive_memory_minimal": "implemented_in_m30",
                "v311_memory_signals": "implemented_in_m30",
                "v311_memory_edges": "implemented_in_m30_edges_do_not_grant_permissions",
                "v311_state_digests": "implemented_in_m30_derived_not_fact",
                "v311_corridor_notes": "implemented_in_m30_core_private",
                "v311_dream_generation": "blocked_in_m30",
                "reference_bridge": "implemented_in_m14",
                "reference_bridges": "implemented_in_m14",
                "external_api_configs": "implemented_in_m15",
                "room_external_model_scopes": "implemented_in_m15",
                "external_model_output_quarantine": "implemented_in_m15",
                "compression_workers": "implemented_in_m16",
                "local_compression_configs": "implemented_in_m16",
                "compression_downgrade": "implemented_in_m16",
            },
        }
