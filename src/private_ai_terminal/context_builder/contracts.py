"""Typed contracts for the M09 Context Builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

STANDARD_SOURCES = (
    "system_identity",
    "messages",
    "space_memory",
    "object_memory",
    "public_core_memory",
    "private_notebook",
    "reference_bridge",
    "tool_results",
    "compression_layer",
    "model_switch_summary",
    "project_files",
    "python_sandbox",
    "web_search",
    "media_assets",
    "mcp_tool_results",
    "cli_tool_results",
    "state_digest",
    "corridor_notes",
    "worldbook",
)
IMPLEMENTED_SOURCES = {"tool_results", "system_identity", "messages", "space_memory", "object_memory", "public_core_memory", "private_notebook", "reference_bridge", "compression_layer", "model_switch_summary", "project_files", "python_sandbox", "web_search", "media_assets", "mcp_tool_results", "cli_tool_results", "state_digest", "corridor_notes", "worldbook"}
STRATEGIES = {"recent_n", "direct_truncate", "summary_truncate", "combined_truncate"}


@dataclass(frozen=True, slots=True)
class ContextBuildRequest:
    request_id: str
    conversation_id: str
    branch_id: str | None
    model_instance_id: str
    trigger_message_id: str | None = None
    space_id: str | None = None
    object_id: str | None = None
    turn_id: str | None = None
    strategy: str = "recent_n"
    max_context_messages: int = 40
    token_budget: int | None = None
    requested_sources: tuple[str, ...] = ("system_identity", "messages")
    required_sources: tuple[str, ...] = ("system_identity", "messages")
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ContextBuildResult:
    record_id: str
    messages_for_provider: list[dict[str, str]]
    items_included: list[dict[str, Any]]
    items_excluded: list[dict[str, Any]]
    source_statuses: list[dict[str, Any]]
    plan_hash: str
    snapshot_hash: str
    resolved_context_hash: str
    context_badge_summary: dict[str, Any]
