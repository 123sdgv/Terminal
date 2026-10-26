"""Provider-neutral ACP engine double matching the M32-B orchestrator envelope."""

from __future__ import annotations

import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any

PROTECTED = {".env", ".git", ".grok", ".private-ai", "auth.json", "data", "secure_store"}


def send(message: dict[str, Any]) -> None:
    print(json.dumps(message, ensure_ascii=False, separators=(",", ":")), flush=True)


def protected(raw: str) -> bool:
    path = PurePosixPath(raw.replace("\\", "/"))
    return path.is_absolute() or ".." in path.parts or any(
        part.lower() in PROTECTED or part.lower().startswith(".env.") for part in path.parts
    )


def emit(session_id: str, update_type: str, **payload: Any) -> None:
    update = {"sessionUpdate": update_type, **payload}
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": session_id, "update": update}})


def main() -> int:
    sessions: dict[str, Path] = {}
    pending: dict[str, tuple[Any, str, dict[str, Any]]] = {}
    long_runs: dict[str, Any] = {}
    counter = 0

    for line in sys.stdin:
        try:
            message = json.loads(line)
        except Exception:
            continue
        method = message.get("method")
        request_id = message.get("id")
        params = message.get("params") or {}

        if method == "initialize":
            send({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": 1,
                    "authMethods": [],
                    "agentCapabilities": {
                        "loadSession": False,
                        "promptCapabilities": {"image": False, "embeddedContext": True},
                        "externalOrchestrator": True,
                        "providerNeutral": True,
                    },
                },
            })
            continue
        if method == "session/new":
            cwd = Path(str(params.get("cwd") or ""))
            if not cwd.is_absolute() or not cwd.is_dir():
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": "bad cwd"}})
                continue
            session_id = f"m33-session-{len(sessions)+1}"
            sessions[session_id] = cwd.resolve()
            send({"jsonrpc": "2.0", "id": request_id, "result": {"sessionId": session_id}})
            continue
        if method == "session/prompt":
            session_id = str(params.get("sessionId") or "")
            if session_id not in sessions:
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32004, "message": "unknown session"}})
                continue
            try:
                text = next(item["text"] for item in params.get("prompt", []) if item.get("type") == "text")
                envelope = json.loads(text)
            except Exception as exc:
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": str(exc)}})
                continue
            if envelope.get("protocol_version") != "pta.cli.orchestrator.v1":
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": "wrong envelope"}})
                continue
            action = envelope.get("action")
            if action == "describe":
                emit(session_id, "agent_message_chunk", content={"type": "text", "text": json.dumps({
                    "kind": "engine_descriptor",
                    "engine_id": "terminal_cli_engine",
                    "protocol_version": "pta.cli.v1",
                    "orchestrator_prompt_schema": "pta.cli.orchestrator.v1",
                    "provider_mode": "external_orchestrator",
                    "features": {
                        "acp_stdio": True,
                        "external_orchestrator_entry": True,
                        "checkpoint": True,
                        "direct_model_calls": False,
                        "upstream_auth": False,
                        "telemetry": False,
                        "auto_update": False,
                        "cloud_sessions": False,
                    },
                    "direct_model_calls": False,
                }, separators=(",", ":"))})
                send({"jsonrpc": "2.0", "id": request_id, "result": {"stopReason": "end_turn"}})
                continue
            if action == "long_running":
                long_runs[session_id] = request_id
                emit(session_id, "agent_thought_chunk", content={"type": "text", "text": "Waiting for cancellation."})
                continue
            relative_path = str(envelope.get("relative_path") or "")
            if action in {"read_file", "propose_patch"} and protected(relative_path):
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32003, "message": "protected path"}})
                continue
            counter += 1
            permission_id = f"m33-permission-{counter}"
            operation = {
                "list_workspace": "workspace.list",
                "read_file": "workspace.read",
                "propose_patch": "workspace.patch",
            }.get(action, "unknown")
            pending[permission_id] = (request_id, session_id, envelope)
            send({
                "jsonrpc": "2.0",
                "id": permission_id,
                "method": "session/request_permission",
                "params": {
                    "sessionId": session_id,
                    "options": [
                        {"optionId": "allow-once", "kind": "allow_once", "name": "Allow once"},
                        {"optionId": "reject-once", "kind": "reject_once", "name": "Reject"},
                    ],
                    "_meta": {
                        "resourceType": "cli_workspace",
                        "operation": operation,
                        "relativePath": relative_path or None,
                        "reason": "M33 provider-neutral engine mock permission.",
                    },
                },
            })
            continue
        if method == "session/cancel":
            session_id = str(params.get("sessionId") or "")
            prompt_id = long_runs.pop(session_id, None)
            if prompt_id is not None:
                send({"jsonrpc": "2.0", "id": prompt_id, "result": {"stopReason": "cancelled"}})
            continue
        if method is None and str(request_id) in pending:
            prompt_id, session_id, envelope = pending.pop(str(request_id))
            outcome = message.get("result", {}).get("outcome", {})
            if outcome.get("optionId") != "allow-once":
                send({"jsonrpc": "2.0", "id": prompt_id, "error": {"code": -32001, "message": "permission rejected"}})
                continue
            action = envelope["action"]
            emit(session_id, "tool_call", toolCallId="m33-tool", title=action, kind="read" if action != "propose_patch" else "edit")
            root = sessions[session_id]
            if action == "list_workspace":
                entries = sorted(item.name for item in root.iterdir() if not protected(item.name))
                result = {"kind": "workspace_listing", "entries": entries, "protected_entries_omitted": True}
            elif action == "read_file":
                path = (root / envelope["relative_path"]).resolve()
                if not path.is_relative_to(root) or not path.is_file():
                    send({"jsonrpc": "2.0", "id": prompt_id, "error": {"code": -32002, "message": "not readable"}})
                    continue
                result = {"kind": "file_content", "relative_path": envelope["relative_path"], "content": path.read_text(encoding="utf-8"), "truncated": False}
            elif action == "propose_patch":
                result = {
                    "kind": "change_set_proposal",
                    "relative_path": envelope["relative_path"],
                    "unified_diff": envelope["unified_diff"],
                    "applied_to_workspace": False,
                    "requires_backend_confirmation": True,
                }
            else:
                result = {"kind": "unknown"}
            emit(session_id, "tool_call_update", toolCallId="m33-tool", status="completed")
            emit(session_id, "agent_message_chunk", content={"type": "text", "text": json.dumps(result, ensure_ascii=False, separators=(",", ":"))})
            send({"jsonrpc": "2.0", "id": prompt_id, "result": {"stopReason": "end_turn"}})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
