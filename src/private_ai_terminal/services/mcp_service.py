"""M29 MCP compatibility-first backend service."""

from __future__ import annotations

from typing import Any
import json

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

SUPPORTED_TRANSPORTS = {"stdio", "streamable_http", "sse"}
DANGEROUS_TOOL_WORDS = {"delete", "remove", "write", "overwrite", "shell", "exec", "rm", "format"}


class MCPService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            assert uow.mcp_config_imports is not None
            assert uow.mcp_tool_invocations is not None
            servers = uow.mcp_servers.list(limit=200)
            imports = uow.mcp_config_imports.list(limit=50)
            invocations = uow.mcp_tool_invocations.list(limit=100)
            tools = []
            if uow.mcp_server_tools is not None:
                for server in servers[:50]:
                    tools.extend(uow.mcp_server_tools.list_by_server(str(server["id"])))
            uow.commit()
        return {
            "mcp_servers": servers,
            "mcp_config_imports": imports,
            "mcp_server_tools": tools,
            "mcp_tool_invocations": invocations,
            "m29_boundaries": {
                "supported_transports": ["stdio", "streamable_http", "sse"],
                "browser_direct_stdio": False,
                "tool_invocation_requires_confirmation": True,
                "tool_results_grant_memory_permissions": False,
                "external_model_requires_mcp_tool_results_grant": True,
            },
        }

    def create_server(
        self,
        *,
        project_id: str | None,
        name: str,
        transport_type: str,
        command: str = "",
        args: list[str] | None = None,
        cwd: str = "",
        env: dict[str, str] | None = None,
        url: str = "",
        headers: dict[str, str] | None = None,
        timeout_seconds: int = 30,
        auto_start: bool = False,
        enabled: bool = True,
        tool_allowlist: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        normalized_transport = self._normalize_transport(transport_type)
        if not name.strip():
            raise AppError("PTA-M29-SERVER-1001", "MCP server name is required.", 400)
        if normalized_transport == "stdio" and not command.strip():
            raise AppError("PTA-M29-SERVER-1002", "stdio MCP server requires a command.", 400)
        if normalized_transport in {"streamable_http", "sse"} and not url.strip():
            raise AppError("PTA-M29-SERVER-1003", "HTTP/SSE MCP server requires a URL.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            assert uow.logs is not None
            server = uow.mcp_servers.create(
                project_id=project_id,
                name=name,
                transport_type=normalized_transport,
                command=command,
                args=args or [],
                cwd=cwd,
                env=self._redact_env(env or {}),
                url=url,
                headers=self._redact_headers(headers or {}),
                timeout_seconds=timeout_seconds,
                auto_start=auto_start,
                enabled=enabled,
                tool_allowlist=tool_allowlist or [],
                metadata={"compatibility_first": True, "secret_values_stored": False, **(metadata or {})},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.server.create",
                actor_type="user",
                target_type="mcp_servers",
                target_id=str(server["id"]),
                risk_level="yellow",
                after=server,
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_server": server}

    def import_config(self, *, project_id: str | None, raw_config: dict[str, Any], source_format: str = "mcpServers_json", request_id: str | None = None) -> dict[str, Any]:
        servers_config = raw_config.get("mcpServers") if isinstance(raw_config.get("mcpServers"), dict) else raw_config
        if not isinstance(servers_config, dict):
            raise AppError("PTA-M29-IMPORT-1001", "MCP config must be an object or contain mcpServers object.", 400)
        imported: list[dict[str, Any]] = []
        warnings: list[str] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            assert uow.mcp_config_imports is not None
            assert uow.logs is not None
            for name, config in servers_config.items():
                if not isinstance(config, dict):
                    warnings.append(f"Skipped {name}: config is not an object.")
                    continue
                try:
                    transport = self._transport_from_config(config)
                    server = uow.mcp_servers.create(
                        project_id=project_id,
                        name=str(config.get("name") or name),
                        transport_type=transport,
                        command=str(config.get("command") or ""),
                        args=[str(item) for item in (config.get("args") or [])] if isinstance(config.get("args") or [], list) else [],
                        cwd=str(config.get("cwd") or config.get("workingDirectory") or ""),
                        env=self._redact_env(config.get("env") if isinstance(config.get("env"), dict) else {}),
                        url=str(config.get("url") or config.get("endpoint") or ""),
                        headers=self._redact_headers(config.get("headers") if isinstance(config.get("headers"), dict) else {}),
                        timeout_seconds=int(config.get("timeout_seconds") or config.get("timeout") or 30),
                        auto_start=bool(config.get("auto_start") or config.get("autoStart") or False),
                        enabled=bool(config.get("enabled", True)),
                        tool_allowlist=[str(item) for item in (config.get("tool_allowlist") or config.get("toolAllowlist") or [])] if isinstance(config.get("tool_allowlist") or config.get("toolAllowlist") or [], list) else [],
                        metadata={"imported_from": source_format, "secret_values_stored": False},
                    )
                    imported.append(server)
                except Exception as exc:
                    warnings.append(f"Skipped {name}: {str(exc)[:160]}")
            status = "succeeded" if imported and not warnings else "partial" if imported else "failed"
            import_record = uow.mcp_config_imports.create(
                project_id=project_id,
                source_format=source_format,
                raw_config=raw_config,
                imported_server_ids=[str(item["id"]) for item in imported],
                status=status,
                warnings=warnings,
                metadata={"compatibility_first_import": True},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.config.import",
                actor_type="user",
                target_type="mcp_config_imports",
                target_id=str(import_record["id"]),
                risk_level="yellow",
                after={"import_record": import_record, "server_count": len(imported)},
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_config_import": import_record, "mcp_servers": imported}

    def list_servers(self, *, project_id: str | None = None, enabled: bool | None = None) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            servers = uow.mcp_servers.list(project_id=project_id, enabled=enabled)
            uow.commit()
        return servers

    def diagnose(self, *, server_id: str, stdout_excerpt: str = "", stderr_excerpt: str = "", response_excerpt: str = "", request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            assert uow.mcp_connection_diagnostics is not None
            assert uow.logs is not None
            server = uow.mcp_servers.get(server_id)
            if server is None:
                raise AppError("PTA-M29-SERVER-0404", "MCP server not found.", 404)
            steps = self._diagnostic_steps(server)
            failed = [step for step in steps if not step["ok"]]
            degraded = [step for step in steps if step.get("degraded")]
            status = "failed" if failed else "degraded" if degraded else "ok"
            message = "; ".join(step["message"] for step in failed[:3])
            diagnostic = uow.mcp_connection_diagnostics.create(
                server_id=server_id,
                status=status,
                transport_type=str(server["transport_type"]),
                checked_steps=steps,
                error_message=message,
                stdout_excerpt=stdout_excerpt,
                stderr_excerpt=stderr_excerpt,
                response_excerpt=response_excerpt,
                metadata={"real_network_or_process_started": False, "diagnostic_mode": "static_compatibility_probe"},
            )
            updated_server = uow.mcp_servers.set_connection_status(server_id, status=status)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.connection.diagnose",
                actor_type="user",
                target_type="mcp_connection_diagnostics",
                target_id=str(diagnostic["id"]),
                risk_level="green" if status == "ok" else "yellow",
                after=diagnostic,
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_server": updated_server, "mcp_connection_diagnostic": diagnostic}

    def cache_tools(self, *, server_id: str, tools: list[dict[str, Any]], request_id: str | None = None) -> dict[str, Any]:
        cached: list[dict[str, Any]] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            assert uow.mcp_server_tools is not None
            assert uow.logs is not None
            server = uow.mcp_servers.get(server_id)
            if server is None:
                raise AppError("PTA-M29-SERVER-0404", "MCP server not found.", 404)
            for raw_tool in tools[:100]:
                name = str(raw_tool.get("name") or raw_tool.get("tool_name") or "").strip()
                if not name:
                    continue
                schema = raw_tool.get("inputSchema") or raw_tool.get("input_schema") or {}
                schema_status = "ok" if isinstance(schema, dict) else "degraded"
                if not isinstance(schema, dict):
                    schema = {"_degraded_original_schema": str(schema)[:500]}
                dangerous = any(word in name.lower() for word in DANGEROUS_TOOL_WORDS)
                cached.append(
                    uow.mcp_server_tools.upsert(
                        server_id=server_id,
                        tool_name=name,
                        title=str(raw_tool.get("title") or ""),
                        description=str(raw_tool.get("description") or ""),
                        input_schema=schema,
                        schema_status=schema_status,
                        enabled=True,
                        dangerous_hint=dangerous,
                        metadata={"schema_degraded": schema_status != "ok", "compatibility_first": True},
                    )
                )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.tools.cache",
                actor_type="user",
                target_type="mcp_servers",
                target_id=server_id,
                risk_level="green",
                after={"tool_count": len(cached)},
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_server_tools": cached}

    def list_tools(self, *, server_id: str) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_server_tools is not None
            tools = uow.mcp_server_tools.list_by_server(server_id)
            uow.commit()
        return tools

    def create_invocation(
        self,
        *,
        server_id: str,
        tool_name: str,
        project_id: str | None,
        conversation_id: str | None,
        arguments: dict[str, Any] | None = None,
        result_text: str = "",
        result_json: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            assert uow.mcp_server_tools is not None
            assert uow.mcp_tool_invocations is not None
            assert uow.logs is not None
            server = uow.mcp_servers.get(server_id)
            if server is None:
                raise AppError("PTA-M29-SERVER-0404", "MCP server not found.", 404)
            tool = uow.mcp_server_tools.get_by_name(server_id, tool_name)
            allowlist = set(str(item) for item in (server.get("tool_allowlist") or []))
            if allowlist and tool_name not in allowlist:
                raise AppError("PTA-M29-TOOL-0403", "Tool is not in this server allowlist.", 403)
            invocation = uow.mcp_tool_invocations.create(
                server_id=server_id,
                tool_id=str(tool["id"]) if tool else None,
                project_id=project_id,
                conversation_id=conversation_id,
                tool_name=tool_name,
                arguments=arguments or {},
                result_text=result_text,
                result_json=result_json or {},
                metadata={"requires_user_confirmation_before_execution": True, **(metadata or {})},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.tool_invocation.create",
                actor_type="user",
                target_type="mcp_tool_invocations",
                target_id=str(invocation["id"]),
                risk_level="yellow",
                after=invocation,
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_tool_invocation": invocation}

    def approve_invocation(self, *, invocation_id: str, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            assert uow.logs is not None
            before = uow.mcp_tool_invocations.get(invocation_id)
            if before is None:
                raise AppError("PTA-M29-INVOKE-0404", "MCP invocation not found.", 404)
            approved = uow.mcp_tool_invocations.mark_approved(invocation_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.tool_invocation.approve",
                actor_type="user",
                target_type="mcp_tool_invocations",
                target_id=invocation_id,
                risk_level="yellow",
                before=before,
                after=approved,
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_tool_invocation": approved}

    def finish_invocation(self, *, invocation_id: str, status: str = "succeeded", result_text: str = "", result_json: dict[str, Any] | None = None, error_message: str = "", request_id: str | None = None) -> dict[str, Any]:
        if status not in {"succeeded", "failed"}:
            raise AppError("PTA-M29-INVOKE-1001", "Finished MCP invocation status must be succeeded or failed.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            assert uow.canvas_tabs is not None
            assert uow.logs is not None
            before = uow.mcp_tool_invocations.get(invocation_id)
            if before is None:
                raise AppError("PTA-M29-INVOKE-0404", "MCP invocation not found.", 404)
            if not before["confirmed_by_user"]:
                raise AppError("PTA-M29-INVOKE-0403", "MCP invocation must be approved before finish/result recording.", 403)
            finished = uow.mcp_tool_invocations.finish(invocation_id, status=status, result_text=result_text, result_json=result_json or {}, error_message=error_message)
            if finished.get("project_id") or finished.get("conversation_id"):
                assert uow.canvas_states is not None
                owner_type = "project" if finished.get("project_id") else "conversation"
                owner_id = str(finished.get("project_id") or finished.get("conversation_id"))
                state = uow.canvas_states.get_by_owner(owner_type=owner_type, owner_id=owner_id)
                if state is None:
                    state = uow.canvas_states.ensure(owner_type=owner_type, owner_id=owner_id)
                tab_key = f"mcp-{str(finished['id'])[:8]}"
                uow.canvas_tabs.upsert(
                    canvas_state_id=str(state["id"]),
                    tab_key=tab_key,
                    title=f"MCP: {finished['tool_name']}",
                    tab_kind="other",
                    source_type="mcp_tool_invocation",
                    source_id=str(finished["id"]),
                    content_snapshot=json.dumps({"status": status, "tool_name": finished["tool_name"], "result_text": finished["result_text"], "error_message": finished["error_message"]}, ensure_ascii=False, sort_keys=True),
                    is_pinned=False,
                )
                uow.canvas_states.set_active_tab(str(state["id"]), active_tab_key=tab_key)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.tool_invocation.finish",
                actor_type="user",
                target_type="mcp_tool_invocations",
                target_id=invocation_id,
                risk_level="yellow",
                before=before,
                after=finished,
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_tool_invocation": finished}

    def reject_invocation(self, *, invocation_id: str, reason: str = "Rejected by user.", request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            assert uow.logs is not None
            before = uow.mcp_tool_invocations.get(invocation_id)
            if before is None:
                raise AppError("PTA-M29-INVOKE-0404", "MCP invocation not found.", 404)
            rejected = uow.mcp_tool_invocations.reject(invocation_id, reason=reason)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.tool_invocation.reject",
                actor_type="user",
                target_type="mcp_tool_invocations",
                target_id=invocation_id,
                risk_level="green",
                before=before,
                after=rejected,
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_tool_invocation": rejected}

    def list_invocations(self, *, project_id: str | None = None, conversation_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            items = uow.mcp_tool_invocations.list(project_id=project_id, conversation_id=conversation_id, status=status)
            uow.commit()
        return items

    def context_invocations(self, *, project_id: str | None, conversation_id: str | None, invocation_ids: list[str], limit: int = 5) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            items: list[dict[str, Any]] = []
            if invocation_ids:
                for invocation_id in invocation_ids[:limit]:
                    item = uow.mcp_tool_invocations.get(str(invocation_id))
                    if item and item["status"] == "succeeded" and item["confirmed_by_user"]:
                        items.append(item)
            else:
                items = [item for item in uow.mcp_tool_invocations.list(project_id=project_id, conversation_id=conversation_id, status="succeeded", limit=limit) if item["confirmed_by_user"]]
            uow.commit()
        return items[:limit]

    def _normalize_transport(self, transport_type: str) -> str:
        normalized = transport_type.strip().lower().replace("-", "_")
        aliases = {"http": "streamable_http", "streamable-http": "streamable_http", "server_sent_events": "sse"}
        normalized = aliases.get(normalized, normalized)
        if normalized not in SUPPORTED_TRANSPORTS:
            raise AppError("PTA-M29-TRANSPORT-1001", "Unsupported MCP transport type.", 400)
        return normalized

    def _transport_from_config(self, config: dict[str, Any]) -> str:
        raw = str(config.get("transport") or config.get("transport_type") or "").strip()
        if raw:
            return self._normalize_transport(raw)
        if config.get("command"):
            return "stdio"
        if config.get("url") or config.get("endpoint"):
            url = str(config.get("url") or config.get("endpoint") or "").lower()
            return "sse" if "sse" in url else "streamable_http"
        raise AppError("PTA-M29-TRANSPORT-1002", "Cannot infer MCP transport type.", 400)

    def _redact_env(self, env: dict[str, Any]) -> dict[str, str]:
        return {str(key): "***" if self._looks_secret(str(key)) else str(value) for key, value in env.items()}

    def _redact_headers(self, headers: dict[str, Any]) -> dict[str, str]:
        return {str(key): "***" if self._looks_secret(str(key)) else str(value) for key, value in headers.items()}

    def _looks_secret(self, key: str) -> bool:
        lowered = key.lower()
        return any(word in lowered for word in ("key", "token", "secret", "authorization", "password"))

    def _diagnostic_steps(self, server: dict[str, Any]) -> list[dict[str, Any]]:
        transport = str(server["transport_type"])
        steps: list[dict[str, Any]] = [{"step": "transport_supported", "ok": transport in SUPPORTED_TRANSPORTS, "message": f"transport={transport}"}]
        if transport == "stdio":
            command_ok = bool(str(server.get("command") or "").strip())
            steps.append({"step": "stdio_command_present", "ok": command_ok, "message": "command is configured" if command_ok else "stdio command is missing"})
            steps.append({"step": "stdio_process_not_started", "ok": True, "degraded": True, "message": "M29 records diagnostics but does not start local MCP processes yet."})
        else:
            url_ok = bool(str(server.get("url") or "").strip())
            steps.append({"step": "remote_url_present", "ok": url_ok, "message": "URL is configured" if url_ok else "URL is missing"})
            steps.append({"step": "remote_request_not_sent", "ok": True, "degraded": True, "message": "M29 records diagnostics but does not send network requests yet."})
        return steps
