"""MCP compatibility and trusted server-owned runner service."""

from __future__ import annotations

from typing import Any
from datetime import datetime, timezone
import hashlib
import json

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.mcp.runner import MCPRunner, MCPRunnerError
from private_ai_terminal.services.capability_result_service import CapabilityResultService
from private_ai_terminal.services.capability_runtime_bridge_service import CapabilityRuntimeBridgeService
from private_ai_terminal.services.request_scope_service import RequestScopeService

SUPPORTED_TRANSPORTS = {"stdio", "streamable_http", "sse"}
DANGEROUS_TOOL_WORDS = {"delete", "remove", "write", "overwrite", "shell", "exec", "rm", "format"}


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class MCPService:
    def __init__(self, settings: Settings, *, runner: MCPRunner | None = None) -> None:
        self._settings = settings
        self._runner = runner or MCPRunner(settings)
        self._scope = RequestScopeService(settings)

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
                "trusted_runner_transports": ["stdio", "streamable_http"],
                "legacy_sse_runner_enabled": False,
                "browser_direct_stdio": False,
                "tool_invocation_requires_confirmation": True,
                "tool_results_grant_memory_permissions": False,
                "external_model_requires_mcp_tool_results_grant": True,
                "client_result_body_trusted": False,
                "trusted_result_auto_granted": False,
                "trusted_context_requires_same_space_turn_model": True,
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
        env_key_refs: dict[str, str] | None = None,
        url: str = "",
        headers: dict[str, str] | None = None,
        header_key_refs: dict[str, str] | None = None,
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
        self._validate_key_refs(env_key_refs or {})
        self._validate_key_refs(header_key_refs or {})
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
                env_key_refs=env_key_refs or {},
                url=url,
                headers=self._redact_headers(headers or {}),
                header_key_refs=header_key_refs or {},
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
        sanitized_raw_config = self._sanitize_import_config(raw_config)
        sanitized_servers = sanitized_raw_config.get("mcpServers") if isinstance(sanitized_raw_config.get("mcpServers"), dict) else sanitized_raw_config
        assert isinstance(sanitized_servers, dict)
        for config in sanitized_servers.values():
            if isinstance(config, dict):
                self._validate_key_refs(self._normalize_key_ref_map(config.get("envKeyRefs") or config.get("env_key_refs") or {}))
                self._validate_key_refs(self._normalize_key_ref_map(config.get("headerKeyRefs") or config.get("header_key_refs") or {}))
        imported: list[dict[str, Any]] = []
        warnings: list[str] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            assert uow.mcp_config_imports is not None
            assert uow.logs is not None
            for name, config in sanitized_servers.items():
                if not isinstance(config, dict):
                    warnings.append(f"Skipped {name}: config is not an object.")
                    continue
                try:
                    transport = self._transport_from_config(config)
                    env_key_refs = self._normalize_key_ref_map(config.get("envKeyRefs") or config.get("env_key_refs") or {})
                    header_key_refs = self._normalize_key_ref_map(config.get("headerKeyRefs") or config.get("header_key_refs") or {})
                    self._validate_key_refs_in_uow(uow, env_key_refs)
                    self._validate_key_refs_in_uow(uow, header_key_refs)
                    server = uow.mcp_servers.create(
                        project_id=project_id,
                        name=str(config.get("name") or name),
                        transport_type=transport,
                        command=str(config.get("command") or ""),
                        args=[str(item) for item in (config.get("args") or [])] if isinstance(config.get("args") or [], list) else [],
                        cwd=str(config.get("cwd") or config.get("workingDirectory") or ""),
                        env=self._redact_env(config.get("env") if isinstance(config.get("env"), dict) else {}),
                        env_key_refs=env_key_refs,
                        url=str(config.get("url") or config.get("endpoint") or ""),
                        headers=self._redact_headers(config.get("headers") if isinstance(config.get("headers"), dict) else {}),
                        header_key_refs=header_key_refs,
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
                raw_config=sanitized_raw_config,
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

    def preflight_server_create(
        self,
        *,
        project_id: str | None,
        name: str,
        transport_type: str,
        command: str = "",
        args: list[str] | None = None,
        cwd: str = "",
        env: dict[str, str] | None = None,
        env_key_refs: dict[str, str] | None = None,
        url: str = "",
        headers: dict[str, str] | None = None,
        header_key_refs: dict[str, str] | None = None,
        timeout_seconds: int = 30,
        auto_start: bool = False,
        enabled: bool = True,
        tool_allowlist: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_transport = self._normalize_transport(transport_type)
        if not name.strip():
            raise AppError("PTA-M29-SERVER-1001", "MCP server name is required.", 400)
        if normalized_transport == "stdio" and not command.strip():
            raise AppError("PTA-M29-SERVER-1002", "stdio MCP server requires a command.", 400)
        if normalized_transport in {"streamable_http", "sse"} and not url.strip():
            raise AppError("PTA-M29-SERVER-1003", "HTTP/SSE MCP server requires a URL.", 400)
        self._validate_key_refs(env_key_refs or {})
        self._validate_key_refs(header_key_refs or {})
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(project_id) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            uow.commit()
        return {
            "project_id": project_id,
            "name": name.strip(),
            "transport_type": normalized_transport,
            "command": command,
            "args": args or [],
            "cwd": cwd,
            "env": self._redact_env(env or {}),
            "env_key_refs": dict(env_key_refs or {}),
            "url": url,
            "headers": self._redact_headers(headers or {}),
            "header_key_refs": dict(header_key_refs or {}),
            "timeout_seconds": max(1, int(timeout_seconds)),
            "auto_start": bool(auto_start),
            "enabled": bool(enabled),
            "tool_allowlist": tool_allowlist or [],
            "metadata": {"compatibility_first": True, "secret_values_stored": False, **(metadata or {})},
        }

    def preflight_import_config(
        self,
        *,
        project_id: str | None,
        raw_config: dict[str, Any],
        source_format: str = "mcpServers_json",
    ) -> dict[str, Any]:
        servers_config = raw_config.get("mcpServers") if isinstance(raw_config.get("mcpServers"), dict) else raw_config
        if not isinstance(servers_config, dict):
            raise AppError("PTA-M29-IMPORT-1001", "MCP config must be an object or contain mcpServers object.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(project_id) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            uow.commit()
        sanitized = self._sanitize_import_config(raw_config)
        sanitized_servers = sanitized.get("mcpServers") if isinstance(sanitized.get("mcpServers"), dict) else sanitized
        assert isinstance(sanitized_servers, dict)
        for config in sanitized_servers.values():
            if isinstance(config, dict):
                self._validate_key_refs(self._normalize_key_ref_map(config.get("envKeyRefs") or config.get("env_key_refs") or {}))
                self._validate_key_refs(self._normalize_key_ref_map(config.get("headerKeyRefs") or config.get("header_key_refs") or {}))
        return {
            "project_id": project_id,
            "source_format": source_format,
            "raw_config": {"mcpServers": sanitized_servers},
        }

    def preflight_tools_cache(self, server_id: str, tools: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            server = uow.mcp_servers.get(server_id)
            uow.commit()
        if server is None:
            raise AppError("PTA-M29-SERVER-0404", "MCP server not found.", 404)
        return server, tools[:100]

    def apply_pending_item(self, uow: SQLiteUnitOfWork, pending: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
        action_type = str(item.get("action_type") or "")
        payload = dict(item.get("apply_payload") or {})
        actor_type = str(pending.get("proposed_by_actor_type") or "system")
        actor_id = pending.get("proposed_by_actor_id")
        assert uow.mcp_servers is not None
        assert uow.logs is not None
        if action_type == "mcp_server.create":
            transport = self._normalize_transport(str(payload.get("transport_type") or ""))
            name = str(payload.get("name") or "").strip()
            command = str(payload.get("command") or "")
            url = str(payload.get("url") or "")
            if not name:
                raise AppError("PTA-M29-SERVER-1001", "MCP server name is required.", 400)
            if transport == "stdio" and not command.strip():
                raise AppError("PTA-M29-SERVER-1002", "stdio MCP server requires a command.", 400)
            if transport in {"streamable_http", "sse"} and not url.strip():
                raise AppError("PTA-M29-SERVER-1003", "HTTP/SSE MCP server requires a URL.", 400)
            project_id = payload.get("project_id")
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(str(project_id)) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            env_key_refs = self._normalize_key_ref_map(payload.get("env_key_refs") or {})
            header_key_refs = self._normalize_key_ref_map(payload.get("header_key_refs") or {})
            self._validate_key_refs_in_uow(uow, env_key_refs)
            self._validate_key_refs_in_uow(uow, header_key_refs)
            server = uow.mcp_servers.create(
                project_id=str(project_id) if project_id is not None else None,
                name=name, transport_type=transport, command=command,
                args=[str(x) for x in list(payload.get("args") or [])], cwd=str(payload.get("cwd") or ""),
                env=self._redact_env(dict(payload.get("env") or {})),
                env_key_refs=env_key_refs,
                url=url,
                headers=self._redact_headers(dict(payload.get("headers") or {})),
                header_key_refs=header_key_refs,
                timeout_seconds=max(1, int(payload.get("timeout_seconds") or 30)),
                auto_start=bool(payload.get("auto_start", False)), enabled=bool(payload.get("enabled", True)),
                tool_allowlist=[str(x) for x in list(payload.get("tool_allowlist") or [])],
                metadata={"compatibility_first": True, "secret_values_stored": False, **dict(payload.get("metadata") or {})},
            )
            uow.logs.insert(log_type="mutation_log", action_type="mcp.server.create", actor_type=actor_type, actor_id=actor_id,
                target_type="mcp_servers", target_id=str(server["id"]), risk_level="yellow", after=server,
                request_id=pending.get("request_id"), metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"})
            return {"applied": True, "framework": action_type, "mcp_server": server}
        if action_type == "mcp_config.import":
            assert uow.mcp_config_imports is not None
            raw_config = dict(payload.get("raw_config") or {})
            servers_config = raw_config.get("mcpServers") if isinstance(raw_config.get("mcpServers"), dict) else raw_config
            if not isinstance(servers_config, dict):
                raise AppError("PTA-M29-IMPORT-1001", "MCP config must be an object or contain mcpServers object.", 400)
            project_id = payload.get("project_id")
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(str(project_id)) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            imported, warnings = [], []
            for name, config in servers_config.items():
                if not isinstance(config, dict):
                    warnings.append(f"Skipped {name}: config is not an object.")
                    continue
                try:
                    transport = self._transport_from_config(config)
                    env_key_refs = self._normalize_key_ref_map(config.get("envKeyRefs") or config.get("env_key_refs") or {})
                    header_key_refs = self._normalize_key_ref_map(config.get("headerKeyRefs") or config.get("header_key_refs") or {})
                    self._validate_key_refs_in_uow(uow, env_key_refs)
                    self._validate_key_refs_in_uow(uow, header_key_refs)
                    server = uow.mcp_servers.create(
                        project_id=str(project_id) if project_id is not None else None,
                        name=str(config.get("name") or name), transport_type=transport,
                        command=str(config.get("command") or ""),
                        args=[str(x) for x in (config.get("args") or [])] if isinstance(config.get("args") or [], list) else [],
                        cwd=str(config.get("cwd") or config.get("workingDirectory") or ""),
                        env=self._redact_env(config.get("env") if isinstance(config.get("env"), dict) else {}),
                        env_key_refs=env_key_refs,
                        url=str(config.get("url") or config.get("endpoint") or ""),
                        headers=self._redact_headers(config.get("headers") if isinstance(config.get("headers"), dict) else {}),
                        header_key_refs=header_key_refs,
                        timeout_seconds=int(config.get("timeout_seconds") or config.get("timeout") or 30),
                        auto_start=bool(config.get("auto_start") or config.get("autoStart") or False),
                        enabled=bool(config.get("enabled", True)),
                        tool_allowlist=[str(x) for x in (config.get("tool_allowlist") or config.get("toolAllowlist") or [])] if isinstance(config.get("tool_allowlist") or config.get("toolAllowlist") or [], list) else [],
                        metadata={"imported_from": str(payload.get("source_format") or "mcpServers_json"), "secret_values_stored": False},
                    )
                    imported.append(server)
                except Exception as exc:
                    warnings.append(f"Skipped {name}: {str(exc)[:160]}")
            status = "succeeded" if imported and not warnings else "partial" if imported else "failed"
            record = uow.mcp_config_imports.create(
                project_id=str(project_id) if project_id is not None else None,
                source_format=str(payload.get("source_format") or "mcpServers_json"), raw_config=raw_config,
                imported_server_ids=[str(x["id"]) for x in imported], status=status, warnings=warnings,
                metadata={"compatibility_first_import": True, "secret_values_stored": False},
            )
            uow.logs.insert(log_type="mutation_log", action_type="mcp.config.import", actor_type=actor_type, actor_id=actor_id,
                target_type="mcp_config_imports", target_id=str(record["id"]), risk_level="yellow",
                after={"import_record": record, "server_count": len(imported)}, request_id=pending.get("request_id"),
                metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"})
            return {"applied": True, "framework": action_type, "mcp_config_import": record, "mcp_servers": imported}
        if action_type == "mcp_server.cache_tools":
            assert uow.mcp_server_tools is not None
            server_id = str(payload.get("server_id") or item.get("target_id") or "")
            server = uow.mcp_servers.get(server_id)
            if server is None:
                raise AppError("PTA-M29-SERVER-0404", "MCP server not found.", 404)
            if dict(item.get("before") or {}) != server:
                raise AppError("PTA-PENDING-STALE-0409", "MCP server changed after proposal.", 409)
            cached = []
            for raw_tool in list(payload.get("tools") or [])[:100]:
                name = str(raw_tool.get("name") or raw_tool.get("tool_name") or "").strip()
                if not name: continue
                schema = raw_tool.get("inputSchema") or raw_tool.get("input_schema") or {}
                schema_status = "ok" if isinstance(schema, dict) else "degraded"
                if not isinstance(schema, dict): schema = {"_degraded_original_schema": str(schema)[:500]}
                dangerous = any(word in name.lower() for word in DANGEROUS_TOOL_WORDS)
                cached.append(uow.mcp_server_tools.upsert(
                    server_id=server_id, tool_name=name, title=str(raw_tool.get("title") or ""),
                    description=str(raw_tool.get("description") or ""), input_schema=schema,
                    schema_status=schema_status, enabled=True, dangerous_hint=dangerous,
                    metadata={"schema_degraded": schema_status != "ok", "compatibility_first": True},
                ))
            uow.logs.insert(log_type="mutation_log", action_type="mcp.tools.cache", actor_type=actor_type, actor_id=actor_id,
                target_type="mcp_servers", target_id=server_id, risk_level="yellow", after={"tool_count": len(cached)},
                request_id=pending.get("request_id"), metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"})
            return {"applied": True, "framework": action_type, "mcp_server_tools": cached}
        raise AppError("PTA-PENDING-1004", "No MCP configuration applier exists for this change type.", 501)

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

    def discover_tools_trusted(
        self,
        *,
        server_id: str,
        request_context: RequestContext,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not request_context.is_root_scope:
            raise AppError("PTA-MCP-RUNNER-0403", "Only Root Chat can refresh an MCP server tool catalog.", 403)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            server = uow.mcp_servers.get(server_id)
            uow.commit()
        if server is None:
            raise AppError("PTA-M29-SERVER-0404", "MCP server not found.", 404)
        try:
            response = self._runner.list_tools(server)
            raw_tools = list(response.result.get("tools") or [])
            if not all(isinstance(item, dict) for item in raw_tools):
                raise MCPRunnerError("PTA-MCP-RUNNER-TOOLS", "MCP tools/list returned an invalid tools array.")
        except MCPRunnerError as exc:
            self._record_runner_diagnostic(server, status="failed", error=exc, request_id=request_id)
            raise AppError(exc.code, exc.message, 502 if exc.retryable else 400, details=exc.details) from exc
        cached = self.cache_tools(server_id=server_id, tools=[dict(item) for item in raw_tools], request_id=request_id)
        diagnostic = self._record_runner_diagnostic(
            server,
            status="ok",
            checked_steps=[
                {"step": "trusted_runner_started", "ok": True, "message": "Server-owned runner executed."},
                {"step": "protocol_initialized", "ok": True, "message": f"protocol={response.protocol_version}"},
                {"step": "tools_list_received", "ok": True, "message": f"tool_count={len(raw_tools)}"},
            ],
            response_metadata=response.response_metadata,
            request_id=request_id,
        )
        return {
            **cached,
            "mcp_connection_diagnostic": diagnostic,
            "transport_protocol_version": response.protocol_version,
            "trusted_runner": True,
        }

    def create_trusted_invocation(
        self,
        *,
        server_id: str,
        space_id: str,
        turn_id: str,
        model_instance_id: str,
        tool_name: str,
        project_id: str | None,
        conversation_id: str | None,
        arguments: dict[str, Any] | None,
        metadata: dict[str, Any] | None,
        request_context: RequestContext,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not turn_id.strip() or not model_instance_id.strip():
            raise AppError("PTA-MCP-RUNNER-1000", "turn_id and model_instance_id are required.", 400)
        self._scope.assert_space_access(request_context, space_id, mutation=True)
        if conversation_id is not None:
            conversation = self._scope.assert_conversation_access(request_context, conversation_id, mutation=False)
            if str(conversation["space_id"]) != space_id:
                raise AppError("PTA-MCP-RUNNER-0409", "Conversation does not belong to the requested Space.", 409)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_servers is not None
            assert uow.mcp_server_tools is not None
            assert uow.mcp_tool_invocations is not None
            assert uow.logs is not None
            server = uow.mcp_servers.get(server_id)
            if server is None:
                raise AppError("PTA-M29-SERVER-0404", "MCP server not found.", 404)
            if not bool(server.get("enabled")):
                raise AppError("PTA-MCP-RUNNER-DISABLED", "MCP server is disabled.", 409)
            if str(server.get("transport_type") or "") not in {"stdio", "streamable_http"}:
                raise AppError("PTA-MCP-RUNNER-TRANSPORT", "Trusted MCP execution supports stdio and Streamable HTTP only.", 409)
            if server.get("project_id") is not None and str(server.get("project_id")) != str(project_id or ""):
                raise AppError("PTA-MCP-RUNNER-PROJECT", "MCP server is bound to a different Project.", 403)
            tool = uow.mcp_server_tools.get_by_name(server_id, tool_name)
            if tool is None or not bool(tool.get("enabled")):
                raise AppError("PTA-MCP-RUNNER-TOOL", "MCP tool is not present in the trusted server catalog.", 404)
            allowlist = set(str(item) for item in (server.get("tool_allowlist") or []))
            if allowlist and tool_name not in allowlist:
                raise AppError("PTA-M29-TOOL-0403", "Tool is not in this server allowlist.", 403)
            invocation = uow.mcp_tool_invocations.create(
                server_id=server_id,
                tool_id=str(tool["id"]),
                project_id=project_id,
                conversation_id=conversation_id,
                tool_name=tool_name,
                arguments=arguments or {},
                result_text="",
                result_json={},
                metadata={
                    "requires_user_confirmation_before_execution": True,
                    "client_result_body_trusted": False,
                    "stage": "V42-BE-MCP-01-R1",
                    **(metadata or {}),
                },
                execution_mode="trusted_runner",
                space_id=space_id,
                turn_id=turn_id,
                model_instance_id=model_instance_id,
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.trusted_invocation.create",
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                target_type="mcp_tool_invocations",
                target_id=str(invocation["id"]),
                risk_level="yellow",
                after={"id": invocation["id"], "server_id": server_id, "tool_name": tool_name, "execution_mode": "trusted_runner"},
                request_id=request_id,
            )
            uow.commit()
        return {"mcp_tool_invocation": invocation}

    def execute_trusted_invocation(
        self,
        *,
        invocation_id: str,
        request_context: RequestContext,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            assert uow.mcp_servers is not None
            invocation = uow.mcp_tool_invocations.get(invocation_id)
            if invocation is None:
                raise AppError("PTA-M29-INVOKE-0404", "MCP invocation not found.", 404)
            server = uow.mcp_servers.get(str(invocation["server_id"]))
            uow.commit()
        if server is None:
            raise AppError("PTA-M29-SERVER-0404", "MCP server not found.", 404)
        if invocation.get("execution_mode") != "trusted_runner":
            raise AppError("PTA-MCP-RUNNER-LEGACY", "Legacy client-supplied MCP invocation cannot use the trusted runner.", 409)
        if invocation.get("status") != "approved" or not bool(invocation.get("confirmed_by_user")):
            raise AppError("PTA-M29-INVOKE-0403", "MCP invocation must be approved before trusted execution.", 403)
        space_id = str(invocation.get("space_id") or "")
        turn_id = str(invocation.get("turn_id") or "")
        model_instance_id = str(invocation.get("model_instance_id") or "")
        self._scope.assert_space_access(request_context, space_id, mutation=True)
        request_shape = {
            "server_id": invocation["server_id"],
            "transport": server["transport_type"],
            "tool_name": invocation["tool_name"],
            "arguments": invocation.get("arguments") or {},
            "server_config_hash": self._server_config_hash(server),
        }
        started_at = _utc_now()
        bridge = CapabilityRuntimeBridgeService(self._settings)
        receipt = bridge.start(
            capability_key="mcp_tool_results",
            space_id=space_id,
            turn_id=turn_id,
            model_instance_id=model_instance_id,
            actor_type=request_context.actor_type,
            actor_id=request_context.actor_id,
            input_data={**request_shape, "operation": "tools/call"},
            metadata={"stage": "V42-BE-MCP-01-R1", "mcp_tool_invocation_id": invocation_id},
        )
        request_hash = _canonical_hash(request_shape)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            uow.mcp_tool_invocations.mark_running_receipt(
                invocation_id,
                capability_invocation_id=str(receipt["id"]),
                runner_request_hash=request_hash,
                runner_started_at=started_at,
                transport_protocol_version=self._settings.mcp_protocol_version,
            )
            uow.commit()
        try:
            runner_response = self._runner.call_tool(
                server,
                tool_name=str(invocation["tool_name"]),
                arguments=dict(invocation.get("arguments") or {}),
            )
            result_json = self._sanitize_runner_result(dict(runner_response.result))
            response_hash = _canonical_hash(result_json)
            result_text = self._tool_result_text(str(invocation["tool_name"]), result_json)
            finished_at = _utc_now()
            bridge_result = bridge.finish(
                invocation_id=str(receipt["id"]),
                status="succeeded",
                output_data={
                    "mcp_tool_invocation_id": invocation_id,
                    "runner_response_hash": response_hash,
                    "transport": runner_response.transport,
                    "protocol_version": runner_response.protocol_version,
                },
                source_type="mcp_tool_invocation",
                source_id=invocation_id,
                context_text=result_text,
                context={
                    "tool_name": invocation["tool_name"],
                    "server_id": invocation["server_id"],
                    "result": result_json,
                    "transport": runner_response.transport,
                    "protocol_version": runner_response.protocol_version,
                },
                metadata={
                    "mcp01_trusted_runner": True,
                    "runner_request_hash": request_hash,
                    "runner_response_hash": response_hash,
                    "response_metadata": runner_response.response_metadata,
                },
            )
            frozen = bridge_result["capability_context_result"]
            assert frozen is not None
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.mcp_tool_invocations is not None
                assert uow.logs is not None
                finished = uow.mcp_tool_invocations.finish_trusted(
                    invocation_id,
                    status="succeeded",
                    result_text=result_text,
                    result_json=result_json,
                    capability_context_result_id=str(frozen["id"]),
                    runner_response_hash=response_hash,
                    runner_finished_at=finished_at,
                    transport_protocol_version=runner_response.protocol_version,
                    metadata={
                        "trusted_runner": True,
                        "response_metadata": runner_response.response_metadata,
                        "context_auto_granted": False,
                    },
                )
                uow.logs.insert(
                    log_type="mutation_log",
                    action_type="mcp.trusted_invocation.succeeded",
                    actor_type=request_context.actor_type,
                    actor_id=request_context.actor_id,
                    target_type="mcp_tool_invocations",
                    target_id=invocation_id,
                    risk_level="yellow",
                    after={"status": "succeeded", "runner_response_hash": response_hash},
                    request_id=request_id,
                )
                uow.commit()
            return {
                "mcp_tool_invocation": finished,
                "capability_invocation": bridge_result["capability_invocation"],
                "capability_context_result": frozen,
                "receipt_mode": "unified",
            }
        except MCPRunnerError as exc:
            bridge_result = self._finish_trusted_failure(
                bridge=bridge,
                receipt_id=str(receipt["id"]),
                invocation_id=invocation_id,
                error_code=exc.code,
                error_message=exc.message,
                retryable=exc.retryable,
            )
            raise AppError(
                exc.code,
                exc.message,
                502 if exc.retryable else 400,
                details={**exc.details, "mcp_tool_invocation_id": invocation_id, "capability_invocation_id": bridge_result["capability_invocation"]["id"]},
            ) from exc
        except AppError as exc:
            bridge_result = self._finish_trusted_failure(
                bridge=bridge,
                receipt_id=str(receipt["id"]),
                invocation_id=invocation_id,
                error_code=exc.code,
                error_message=exc.public_message,
                retryable=exc.status_code >= 500,
            )
            exc.details = {**dict(exc.details or {}), "mcp_tool_invocation_id": invocation_id, "capability_invocation_id": bridge_result["capability_invocation"]["id"]}
            raise
        except Exception as exc:
            code = "PTA-MCP-RUNNER-UNEXPECTED"
            message = "MCP runner failed unexpectedly."
            bridge_result = self._finish_trusted_failure(
                bridge=bridge,
                receipt_id=str(receipt["id"]),
                invocation_id=invocation_id,
                error_code=code,
                error_message=message,
                retryable=False,
            )
            raise AppError(
                code,
                message,
                500,
                details={"error_type": type(exc).__name__, "mcp_tool_invocation_id": invocation_id, "capability_invocation_id": bridge_result["capability_invocation"]["id"]},
            ) from exc

    def grant_invocation_context(
        self,
        *,
        invocation_id: str,
        request_context: RequestContext,
    ) -> dict[str, Any]:
        invocation = self._require_trusted_succeeded(invocation_id)
        result_id = str(invocation.get("capability_context_result_id") or "")
        granted = CapabilityResultService(self._settings).grant_context(result_id, request_context=request_context)
        return {"mcp_tool_invocation": invocation, "capability_context_result": granted}

    def revoke_invocation_context(
        self,
        *,
        invocation_id: str,
        request_context: RequestContext,
    ) -> dict[str, Any]:
        invocation = self._require_trusted_succeeded(invocation_id)
        result_id = str(invocation.get("capability_context_result_id") or "")
        revoked = CapabilityResultService(self._settings).revoke_context(result_id, request_context=request_context)
        return {"mcp_tool_invocation": invocation, "capability_context_result": revoked}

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
                metadata={
                    "requires_user_confirmation_before_execution": True,
                    "legacy_client_supplied_result": True,
                    "client_result_body_trusted": False,
                    **(metadata or {}),
                },
                execution_mode="legacy_untrusted",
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

    def approve_invocation(
        self,
        *,
        invocation_id: str,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            assert uow.logs is not None
            before = uow.mcp_tool_invocations.get(invocation_id)
            if before is None:
                raise AppError("PTA-M29-INVOKE-0404", "MCP invocation not found.", 404)
            if before.get("execution_mode") == "trusted_runner" and request_context is not None:
                self._scope.assert_space_access(request_context, str(before.get("space_id") or ""), mutation=True)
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
            if before.get("execution_mode") == "trusted_runner":
                raise AppError("PTA-MCP-RUNNER-CLIENT-RESULT", "Trusted MCP results can only be produced by the server-owned runner.", 409)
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

    def reject_invocation(
        self,
        *,
        invocation_id: str,
        reason: str = "Rejected by user.",
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            assert uow.logs is not None
            before = uow.mcp_tool_invocations.get(invocation_id)
            if before is None:
                raise AppError("PTA-M29-INVOKE-0404", "MCP invocation not found.", 404)
            if before.get("execution_mode") == "trusted_runner" and request_context is not None:
                self._scope.assert_space_access(request_context, str(before.get("space_id") or ""), mutation=True)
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

    def context_invocations(
        self,
        *,
        space_id: str,
        turn_id: str,
        model_instance_id: str,
        invocation_ids: list[str],
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        if not invocation_ids:
            return []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            selected: list[dict[str, Any]] = []
            result_ids: list[str] = []
            for invocation_id in invocation_ids[:limit]:
                item = uow.mcp_tool_invocations.get(str(invocation_id))
                if (
                    item
                    and item.get("execution_mode") == "trusted_runner"
                    and item.get("status") == "succeeded"
                    and str(item.get("space_id") or "") == space_id
                    and str(item.get("turn_id") or "") == turn_id
                    and str(item.get("model_instance_id") or "") == model_instance_id
                    and item.get("capability_context_result_id")
                ):
                    selected.append(item)
                    result_ids.append(str(item["capability_context_result_id"]))
            uow.commit()
        granted = CapabilityResultService(self._settings).list_explicit_for_context(
            result_ids=result_ids,
            space_id=space_id,
            turn_id=turn_id,
            model_instance_id=model_instance_id,
            limit=limit,
        )
        granted_by_id = {str(item["id"]): item for item in granted}
        output: list[dict[str, Any]] = []
        for item in selected:
            result = granted_by_id.get(str(item["capability_context_result_id"]))
            if result is not None:
                output.append({**item, "capability_context_result": result})
        return output[:limit]

    def _finish_trusted_failure(
        self,
        *,
        bridge: CapabilityRuntimeBridgeService,
        receipt_id: str,
        invocation_id: str,
        error_code: str,
        error_message: str,
        retryable: bool,
    ) -> dict[str, Any]:
        bridge_result = bridge.finish(
            invocation_id=receipt_id,
            status="failed",
            output_data={"mcp_tool_invocation_id": invocation_id},
            error_code=error_code,
            error_message=error_message,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            assert uow.logs is not None
            uow.mcp_tool_invocations.finish_trusted(
                invocation_id,
                status="failed",
                error_message=error_message,
                runner_finished_at=_utc_now(),
                metadata={"trusted_runner": True, "runner_error_code": error_code, "retryable": retryable},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.trusted_invocation.failed",
                actor_type="system",
                target_type="mcp_tool_invocations",
                target_id=invocation_id,
                risk_level="yellow",
                after={"status": "failed", "runner_error_code": error_code, "retryable": retryable},
            )
            uow.commit()
        return bridge_result

    def _require_trusted_succeeded(self, invocation_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_tool_invocations is not None
            invocation = uow.mcp_tool_invocations.get(invocation_id)
            uow.commit()
        if invocation is None:
            raise AppError("PTA-M29-INVOKE-0404", "MCP invocation not found.", 404)
        if invocation.get("execution_mode") != "trusted_runner" or invocation.get("status") != "succeeded" or not invocation.get("capability_context_result_id"):
            raise AppError("PTA-MCP-RUNNER-0409", "MCP invocation does not have a trusted succeeded context result.", 409)
        return invocation

    def _validate_key_refs(self, values: dict[str, str]) -> None:
        normalized = self._normalize_key_ref_map(values)
        if len(normalized) > 50:
            raise AppError("PTA-MCP-CREDENTIAL-1001", "Too many MCP credential bindings.", 400)
        if not normalized:
            return
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.api_key_refs is not None
            for field_name, ref_id in normalized.items():
                if not field_name.strip() or uow.api_key_refs.get(ref_id) is None:
                    raise AppError("PTA-MCP-CREDENTIAL-0404", "MCP credential reference not found.", 404)
            uow.commit()

    @staticmethod
    def _validate_key_refs_in_uow(uow: SQLiteUnitOfWork, values: dict[str, str]) -> None:
        if len(values) > 50:
            raise AppError("PTA-MCP-CREDENTIAL-1001", "Too many MCP credential bindings.", 400)
        if not values:
            return
        assert uow.api_key_refs is not None
        for field_name, ref_id in values.items():
            if not field_name.strip() or uow.api_key_refs.get(ref_id) is None:
                raise AppError("PTA-MCP-CREDENTIAL-0404", "MCP credential reference not found.", 404)

    def _sanitize_import_config(self, raw_config: dict[str, Any]) -> dict[str, Any]:
        servers_config = raw_config.get("mcpServers") if isinstance(raw_config.get("mcpServers"), dict) else raw_config
        if not isinstance(servers_config, dict):
            return {"mcpServers": {}}
        sanitized_servers: dict[str, Any] = {}
        for name, config in servers_config.items():
            if not isinstance(config, dict):
                sanitized_servers[str(name)] = config
                continue
            safe = dict(config)
            safe["env"] = self._redact_env(config.get("env") if isinstance(config.get("env"), dict) else {})
            safe["headers"] = self._redact_headers(config.get("headers") if isinstance(config.get("headers"), dict) else {})
            safe["envKeyRefs"] = self._normalize_key_ref_map(config.get("envKeyRefs") or config.get("env_key_refs") or {})
            safe["headerKeyRefs"] = self._normalize_key_ref_map(config.get("headerKeyRefs") or config.get("header_key_refs") or {})
            safe.pop("env_key_refs", None)
            safe.pop("header_key_refs", None)
            sanitized_servers[str(name)] = safe
        return {"mcpServers": sanitized_servers}

    @staticmethod
    def _normalize_key_ref_map(value: Any) -> dict[str, str]:
        if not isinstance(value, dict):
            return {}
        return {str(key).strip(): str(ref).strip() for key, ref in value.items() if str(key).strip() and str(ref).strip()}

    @staticmethod
    def _server_config_hash(server: dict[str, Any]) -> str:
        return _canonical_hash({
            "id": server.get("id"),
            "transport_type": server.get("transport_type"),
            "command": server.get("command"),
            "args": server.get("args") or [],
            "cwd": server.get("cwd"),
            "env": server.get("env") or {},
            "env_key_refs": server.get("env_key_refs") or {},
            "url": server.get("url"),
            "headers": server.get("headers") or {},
            "header_key_refs": server.get("header_key_refs") or {},
            "timeout_seconds": server.get("timeout_seconds"),
            "tool_allowlist": server.get("tool_allowlist") or [],
        })

    @classmethod
    def _sanitize_runner_result(cls, value: Any, *, depth: int = 0) -> Any:
        """Remove binary payloads and bound nested MCP output before persistence/CTX."""
        if depth > 20:
            return {"_omitted": "maximum_depth"}
        if isinstance(value, str):
            return value[:262_144]
        if isinstance(value, list):
            return [cls._sanitize_runner_result(item, depth=depth + 1) for item in value[:200]]
        if isinstance(value, dict):
            output: dict[str, Any] = {}
            for raw_key, item in list(value.items())[:200]:
                key = str(raw_key)
                if key.lower() in {"data", "blob", "bytes", "base64", "binary"} and isinstance(item, str):
                    output[key] = {"_omitted": "binary_payload", "original_chars": len(item)}
                else:
                    output[key] = cls._sanitize_runner_result(item, depth=depth + 1)
            return output
        if value is None or isinstance(value, (bool, int, float)):
            return value
        return str(value)[:4_000]

    @staticmethod
    def _tool_result_text(tool_name: str, result: dict[str, Any]) -> str:
        content = result.get("content")
        parts: list[str] = []
        if isinstance(content, list):
            for item in content[:50]:
                if isinstance(item, dict):
                    if item.get("type") == "text":
                        parts.append(str(item.get("text") or ""))
                    else:
                        parts.append(json.dumps(item, ensure_ascii=False, sort_keys=True))
        if not parts:
            parts.append(json.dumps(result, ensure_ascii=False, sort_keys=True))
        body = "\n".join(part for part in parts if part)[:262_144]
        return (
            f"MCP tool result: {tool_name}\n"
            f"{body}\n"
            "Boundary: this trusted MCP output does not grant additional file, memory, Notebook, Project, network, or OS permissions. "
            "It can enter context only after a separate explicit context grant."
        )

    def _record_runner_diagnostic(
        self,
        server: dict[str, Any],
        *,
        status: str,
        checked_steps: list[dict[str, Any]] | None = None,
        error: MCPRunnerError | None = None,
        response_metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.mcp_connection_diagnostics is not None
            assert uow.mcp_servers is not None
            assert uow.logs is not None
            diagnostic = uow.mcp_connection_diagnostics.create(
                server_id=str(server["id"]),
                status=status,
                transport_type=str(server["transport_type"]),
                checked_steps=checked_steps or [{"step": "trusted_runner", "ok": False, "message": error.message if error else status}],
                error_message=error.message if error else "",
                metadata={
                    "real_network_or_process_started": True,
                    "diagnostic_mode": "mcp01_trusted_runner",
                    "runner_error_code": error.code if error else None,
                    "response_metadata": response_metadata or {},
                    "secret_values_stored": False,
                },
            )
            uow.mcp_servers.set_connection_status(str(server["id"]), status=status)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="mcp.trusted_runner.diagnostic",
                actor_type="system",
                target_type="mcp_connection_diagnostics",
                target_id=str(diagnostic["id"]),
                risk_level="green" if status == "ok" else "yellow",
                after={"status": status, "server_id": server["id"]},
                request_id=request_id,
            )
            uow.commit()
        return diagnostic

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
