"""Deterministic ACP stdio agent used only by backend tests and probes."""

from __future__ import annotations

import json
import sys


def send(message: dict) -> None:
    print(json.dumps(message, ensure_ascii=False, separators=(",", ":")), flush=True)


def main() -> int:
    session_id = "mock-acp-session"
    pending_prompt_id: int | str | None = None
    pending_cancel_prompt_id: int | str | None = None

    for line in sys.stdin:
        try:
            message = json.loads(line)
        except Exception:
            continue
        method = message.get("method")
        request_id = message.get("id")
        params = message.get("params") or {}

        if method == "initialize":
            send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": 1,
                        "authMethods": [],
                        "agentCapabilities": {
                            "loadSession": False,
                            "promptCapabilities": {"image": False, "embeddedContext": True},
                        },
                    },
                }
            )
            continue
        if method == "session/new":
            send({"jsonrpc": "2.0", "id": request_id, "result": {"sessionId": session_id}})
            continue
        if method == "session/prompt":
            prompt_text = json.dumps(params.get("prompt") or [], ensure_ascii=False)
            if "CANCEL_TEST" in prompt_text:
                pending_cancel_prompt_id = request_id
                continue
            pending_prompt_id = request_id
            send(
                {
                    "jsonrpc": "2.0",
                    "id": "mock-permission-1",
                    "method": "session/request_permission",
                    "params": {
                        "sessionId": session_id,
                        "options": [
                            {"optionId": "allow-once", "name": "Allow once", "kind": "allow_once"},
                            {"optionId": "reject-once", "name": "Reject", "kind": "reject_once"},
                        ],
                        "_meta": {
                            "resourceType": "cli_workspace",
                            "operation": "workspace.read",
                            "reason": "Mock sidecar read probe.",
                        },
                    },
                }
            )
            continue
        if method == "session/cancel":
            if pending_cancel_prompt_id is not None:
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": pending_cancel_prompt_id,
                        "result": {"stopReason": "cancelled"},
                    }
                )
                pending_cancel_prompt_id = None
            continue
        if method is None and request_id == "mock-permission-1":
            outcome = ((message.get("result") or {}).get("outcome") or {})
            if outcome.get("outcome") == "selected" and outcome.get("optionId") == "allow-once":
                send(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/update",
                        "params": {
                            "sessionId": session_id,
                            "update": {
                                "sessionUpdate": "agent_thought_chunk",
                                "content": {"type": "text", "text": "Mock adapter inspected the authorized workspace."},
                            },
                        },
                    }
                )
                send(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/update",
                        "params": {
                            "sessionId": session_id,
                            "update": {
                                "sessionUpdate": "tool_call",
                                "toolCallId": "mock-tool-1",
                                "title": "Read workspace",
                                "kind": "read",
                            },
                        },
                    }
                )
                send(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/update",
                        "params": {
                            "sessionId": session_id,
                            "update": {
                                "sessionUpdate": "tool_call_update",
                                "toolCallId": "mock-tool-1",
                                "status": "completed",
                            },
                        },
                    }
                )
                send(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/update",
                        "params": {
                            "sessionId": session_id,
                            "update": {
                                "sessionUpdate": "agent_message_chunk",
                                "content": {"type": "text", "text": "mock sidecar ok"},
                            },
                        },
                    }
                )
                if pending_prompt_id is not None:
                    send(
                        {
                            "jsonrpc": "2.0",
                            "id": pending_prompt_id,
                            "result": {"stopReason": "end_turn"},
                        }
                    )
                    pending_prompt_id = None
            elif pending_prompt_id is not None:
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": pending_prompt_id,
                        "error": {"code": -32001, "message": "permission rejected"},
                    }
                )
                pending_prompt_id = None
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
