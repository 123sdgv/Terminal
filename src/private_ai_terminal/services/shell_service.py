"""M10 Terminal Shell read models and bootstrap aggregation."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import from_json_text
from private_ai_terminal.db.connection import close_quietly, connect_sqlite

CORE_AI_TYPES = ("gemini", "gpt", "claude", "grok")


class ShellService:
    """Builds backend-owned data for the static Terminal Shell.

    The browser receives display-ready records from this service. It does not
    infer model identity, memory access, or permission state from names.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def bootstrap(self) -> dict[str, Any]:
        connection = connect_sqlite(self._settings.database_path)
        try:
            spaces = self._select_all(connection, "spaces")
            model_instances = self._select_all(connection, "model_instances")
            core_ai_identities = self._select_all(connection, "core_ai_identities")
            conversations = self._select_all(
                connection,
                "conversations",
                order_by="updated_at DESC, created_at DESC, id DESC",
                limit=30,
            )
            private_notebooks = self._select_all(connection, "private_notebooks", order_by="sort_order, core_ai_type")
            private_notebook_pages = self._select_all(connection, "private_notebook_pages", order_by="notebook_id, sort_order")
            provider_groups = self._select_all(connection, "provider_groups", order_by="sort_order, name")
            provider_configs = self._select_all(connection, "provider_configs", order_by="provider_name, name")
            model_role_slots = self._select_all(connection, "model_role_slots", order_by="sort_order, role_key")
            model_role_assignments = self._select_all(connection, "model_role_assignments", order_by="scope_type, role_key")
            projects = self._select_all(connection, "projects", order_by="updated_at DESC, created_at DESC", limit=30)
            project_files = self._select_all(connection, "project_files", order_by="updated_at DESC, created_at DESC", limit=50)
            canvas_states = self._select_all(connection, "canvas_states", order_by="updated_at DESC", limit=50)
            canvas_tabs = self._select_all(connection, "canvas_tabs", order_by="canvas_state_id, sort_order", limit=100)
            python_sandbox_jobs = self._select_all(connection, "python_sandbox_jobs", order_by="updated_at DESC, created_at DESC", limit=50)
            python_sandbox_files = self._select_all(connection, "python_sandbox_files", order_by="job_id, file_role, display_name", limit=100)
            search_tool_configs = self._select_all(connection, "search_tool_configs", order_by="updated_at DESC, created_at DESC", limit=50)
            search_runs = self._select_all(connection, "search_runs", order_by="updated_at DESC, created_at DESC", limit=50)
            search_evidence_items = self._select_all(connection, "search_evidence_items", order_by="search_run_id, rank", limit=100)
            media_tool_configs = self._select_all(connection, "media_tool_configs", order_by="tool_kind, updated_at DESC", limit=50)
            media_assets = self._select_all(connection, "media_assets", order_by="updated_at DESC, created_at DESC", limit=100)
            media_tasks = self._select_all(connection, "media_tasks", order_by="updated_at DESC, created_at DESC", limit=100)
            mcp_servers = self._select_all(connection, "mcp_servers", order_by="updated_at DESC, created_at DESC", limit=100)
            mcp_server_tools = self._select_all(connection, "mcp_server_tools", order_by="server_id, tool_name", limit=200)
            mcp_tool_invocations = self._select_all(connection, "mcp_tool_invocations", order_by="updated_at DESC, created_at DESC", limit=100)
            memory_edges = self._select_all(connection, "memory_edges", order_by="weight DESC, updated_at DESC", limit=100)
            state_digests = self._select_all(connection, "state_digests", order_by="updated_at DESC, created_at DESC", limit=100)
            corridor_notes = self._select_all(connection, "corridor_notes", order_by="importance DESC, created_at DESC", limit=100)
        finally:
            close_quietly(connection)
        identity_by_type = {str(item.get("core_ai_type")): item for item in core_ai_identities}
        model_by_id = {str(item.get("id")): item for item in model_instances}
        current_models = []
        for core_ai_type in CORE_AI_TYPES:
            identity = identity_by_type.get(core_ai_type) or {"core_ai_type": core_ai_type, "display_name": core_ai_type.title()}
            current_model_id = identity.get("current_model_instance_id")
            model = model_by_id.get(str(current_model_id)) if current_model_id else None
            current_models.append(
                {
                    "core_ai_type": core_ai_type,
                    "identity": identity,
                    "model_instance": model,
                    "capabilities": self._capabilities_for_model(model),
                }
            )
        return {
            "shell": {
                "module": "M10",
                "name": "Terminal Shell",
                "theme": "mono-minimal",
                "layout": "left-navigation center-chat right-canvas",
                "v312_simple_shell": "implemented_in_m22",
                "v312_provider_role_settings": "implemented_in_m23",
                "v312_model_switch_summary": "implemented_in_m24",
                "v312_project_file_canvas": "implemented_in_m25",
                "v312_python_sandbox": "implemented_in_m26",
                "v312_search_evidence": "implemented_in_m27",
                "v42_trusted_search_provider": "implemented_in_search01_brave_web_server_owned",
                "v312_media_voice": "implemented_in_media01",
                "v312_image_voice": "implemented_in_media01",
                "v42_trusted_media_provider": "implemented_in_media01_http_json_server_owned",
                "v312_mcp_compat": "implemented_in_mcp01_registry_plus_trusted_runner",
                "v42_trusted_mcp_runner": "implemented_in_mcp01_server_owned_stdio_streamable_http",
                "v311_alive_memory_minimal": "implemented_in_m30",
            },
            "space_tree": self._build_space_tree(spaces),
            "recent_conversations": conversations,
            "core_ai_identities": core_ai_identities,
            "current_core_ai_models": current_models,
            "model_instances": model_instances,
            "provider_groups": provider_groups,
            "provider_configs": provider_configs,
            "model_role_slots": model_role_slots,
            "model_role_assignments": model_role_assignments,
            "projects": projects,
            "project_files": project_files,
            "canvas_states": canvas_states,
            "canvas_tabs": canvas_tabs,
            "python_sandbox_jobs": python_sandbox_jobs,
            "python_sandbox_files": python_sandbox_files,
            "search_tool_configs": search_tool_configs,
            "search_runs": search_runs,
            "search_evidence_items": search_evidence_items,
            "media_tool_configs": media_tool_configs,
            "media_assets": media_assets,
            "media_tasks": media_tasks,
            "mcp_servers": mcp_servers,
            "mcp_server_tools": mcp_server_tools,
            "mcp_tool_invocations": mcp_tool_invocations,
            "memory_edges": memory_edges,
            "state_digests": state_digests,
            "corridor_notes": corridor_notes,
            "private_notebooks": private_notebooks,
            "private_notebook_pages": private_notebook_pages,
            "permission_status_summary": {
                "source": "backend",
                "frontend_direct_database_access": False,
                "frontend_policy_decision": False,
                "writes_go_through_backend_services": True,
                "context_badge_source": "context_build_records",
                "model_role_assignment_grants_memory": False,
                "provider_settings_store_secret_values": False,
                "model_switch_summary_requires_user_confirmation": True,
                "model_switch_raw_cross_core_messages_sent": False,
                "project_files_enter_context_automatically": False,
                "canvas_executes_code": False,
                "python_sandbox_requires_confirmation": True,
                "python_sandbox_network_disabled_by_policy": True,
                "search_requires_confirmation": True,
                "search_evidence_final_answer": False,
                "search_client_raw_results_trusted": False,
                "search_trusted_result_auto_granted": False,
                "media_requires_confirmation": True,
                "media_raw_binary_stored_in_database": False,
                "media_layer_final_answer": False,
                "image_voice_requires_confirmation": True,
                "image_voice_raw_binary_sent_to_context": False,
                "mcp_tool_invocation_requires_confirmation": True,
                "mcp_tool_results_grant_permissions": False,
                "mcp_browser_direct_stdio": False,
                "state_digests_are_formal_facts": False,
                "memory_edges_grant_permissions": False,
                "corridor_notes_core_private": True,
                "dream_generation_enabled": False,
            },
            "business_features": {
                "terminal_shell": "implemented_in_m10",
                "unified_chat_ui": "implemented_in_m10",
                "context_badge_ui": "implemented_in_m10",
                "context_detail_modal": "implemented_in_m10",
                "v312_simple_ui_shell": "implemented_in_m22",
                "v312_left_navigation": "settings_new_chat_search_history_mcp_project",
                "v312_tool_grid_placeholder": "implemented_in_m22_no_provider_execution",
                "v312_canvas_placeholder": "implemented_in_m22",
                "v312_provider_groups": "implemented_in_m23",
                "v312_provider_configs": "implemented_in_m23_no_secret_storage",
                "v312_model_role_slots": "implemented_in_m23",
                "v312_model_role_assignments": "implemented_in_m23_identity_safe",
                "v312_model_switch_summary": "implemented_in_m24_user_confirmed_third_person_bridge",
                "v312_model_switch_context_source": "implemented_in_m24_confirmed_summary_only",
                "v312_projects": "implemented_in_m25",
                "v312_project_files": "implemented_in_m25_registry_no_binary_storage",
                "v312_canvas_state": "implemented_in_m25_right_drawer_state",
                "v312_project_file_context_source": "implemented_in_m25_project_files",
                "v312_python_sandbox": "implemented_in_m26_confirmed_subprocess_runner",
                "v312_python_sandbox_context_source": "implemented_in_run01_unified_receipts_explicit_grant",
                "v312_search": "implemented_in_search01_trusted_provider_plus_legacy_evidence_pack",
                "v312_search_provider": "brave_web_server_owned_fixed_endpoint",
                "v312_search_context_source": "implemented_in_search01_explicit_run_and_unified_receipt_grant",
                "v312_media_assets": "implemented_in_media01_server_owned_storage_no_binary_database",
                "v312_media_context_source": "implemented_in_media01_explicit_task_and_unified_receipt_grant",
                "v312_image_voice": "implemented_in_media01_trusted_provider_adapter",
                "v42_trusted_media_provider": "implemented_in_media01_http_json_server_owned",
                "v312_image_voice_context_source": "implemented_in_media01_explicit_task_and_unified_receipt_grant",
                "v312_mcp_compat": "implemented_in_mcp01_registry_plus_server_owned_runner",
                "v42_trusted_mcp_runner": "implemented_in_mcp01_stdio_streamable_http_receipts",
                "v312_mcp_context_source": "implemented_in_mcp01_explicit_invocation_and_unified_receipt_grant",
                "v312_mcp_tool_invocation": "requires_user_confirmation_before_trusted_execution",
                "v312_mcp_client_result_body_trusted": False,
                "v311_alive_memory_minimal": "implemented_in_m30",
                "v311_memory_edges": "implemented_in_m30_no_permission_grant",
                "v311_state_digest_context_source": "implemented_in_m30_derived_not_fact",
                "v311_corridor_note_context_source": "implemented_in_m30_core_private",
                "memory": "space_object_and_public_core_memory_panel_minimal_in_m12",
                "space_object_memory_cards": "implemented_in_m11",
                "public_core_memory": "implemented_in_m12",
                "public_memory_chunks": "implemented_in_m12",
                "embedding_models": "implemented_in_m12",
                "memory_panel_ui": "implemented_in_m12_minimal",
                "notebook": "implemented_in_m13_minimal",
                "private_notebook_panel_ui": "implemented_in_m13_minimal",
                "reference_bridge": "implemented_in_m14_minimal",
            },
        }

    def _capabilities_for_model(self, model: dict[str, Any] | None) -> dict[str, Any]:
        if not model:
            return {
                "inherits_core_mainline": False,
                "can_read_public_core_memory": False,
                "can_read_core_ai_private_notebook": False,
                "can_directly_answer_user": False,
                "reason": "No current model instance is bound.",
            }
        identity_type = str(model.get("system_identity_type") or "none")
        runtime_role = str(model.get("runtime_role") or "none")
        is_core = identity_type == "core_ai"
        is_compression = identity_type == "compression_worker" or runtime_role.endswith("compressor")
        return {
            "inherits_core_mainline": is_core,
            "can_read_public_core_memory": is_core,
            "can_read_core_ai_private_notebook": is_core,
            "can_directly_answer_user": not is_compression and identity_type in {"core_ai", "room_external_model", "tool_model"},
            "public_core_memory_label": "可用" if is_core else "不可用",
            "core_ai_private_notebook_label": "可用" if is_core else "不可用",
            "identity_gate": "system_identity_type + core_ai_binding; never upstream_model_id or display name",
            "identity_source": "explicit_model_instance_binding",
        }

    def _select_all(
        self,
        connection: sqlite3.Connection,
        table: str,
        *,
        order_by: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        if not self._table_exists(connection, table):
            return []
        query = f"SELECT * FROM {table}"
        if order_by:
            available = set(self._table_columns(connection, table))
            usable_parts = []
            for raw_part in order_by.split(","):
                part = raw_part.strip()
                column = part.split()[0]
                if column in available:
                    usable_parts.append(part)
            if usable_parts:
                query += " ORDER BY " + ", ".join(usable_parts)
        if limit is not None:
            query += " LIMIT ?"
            rows = connection.execute(query, (limit,)).fetchall()
        else:
            rows = connection.execute(query).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _table_exists(self, connection: sqlite3.Connection, table: str) -> bool:
        row = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
        return row is not None

    def _table_columns(self, connection: sqlite3.Connection, table: str) -> list[str]:
        return [str(row["name"]) for row in connection.execute(f"PRAGMA table_info({table})").fetchall()]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for key in list(item.keys()):
            if key.endswith("_json"):
                value = item.pop(key)
                item[key.removesuffix("_json")] = from_json_text(value or "{}")
            elif item[key] in (0, 1) and key.startswith(("is_", "has_", "can_")):
                item[key] = bool(item[key])
        return item

    def _build_space_tree(self, spaces: list[dict[str, Any]]) -> list[dict[str, Any]]:
        nodes: dict[str, dict[str, Any]] = {}
        for space in spaces:
            node = dict(space)
            node["children"] = []
            nodes[str(node["id"])] = node
        roots: list[dict[str, Any]] = []
        for node in nodes.values():
            parent_id = node.get("parent_id")
            if parent_id and str(parent_id) in nodes:
                nodes[str(parent_id)]["children"].append(node)
            else:
                roots.append(node)
        self._sort_tree(roots)
        return roots

    def _sort_tree(self, nodes: list[dict[str, Any]]) -> None:
        nodes.sort(key=lambda item: (str(item.get("sort_order") or ""), str(item.get("name") or ""), str(item.get("id") or "")))
        for node in nodes:
            self._sort_tree(node.get("children", []))
