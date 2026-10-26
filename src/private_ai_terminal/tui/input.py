"""Strict structured-command parser for the terminal interface."""

from __future__ import annotations

from dataclasses import dataclass
import shlex


@dataclass(frozen=True, slots=True)
class TuiCommand:
    name: str
    args: tuple[str, ...] = ()


_ALIASES = {
    "?": "help",
    "q": "quit",
    "exit": "quit",
    "ctx": "status",
    "convs": "conversations",
    "use-conv": "conversation",
    "use-model": "model",
    "use-project": "project",
    "ws": "workspace",
    "ls": "list",
    "cat": "read",
    "long": "long-running",
    "change-set": "change",
    "apply": "apply-change",
}
_ALLOWED = {
    "help",
    "quit",
    "clear",
    "connect",
    "status",
    "doctor",
    "readiness",
    "scope",
    "conversations",
    "models",
    "sessions",
    "tasks",
    "conversation",
    "model",
    "turn",
    "project",
    "workspace",
    "runtime",
    "describe",
    "list",
    "read",
    "patch",
    "long-running",
    "task",
    "events",
    "watch",
    "confirm",
    "reject",
    "cancel",
    "grant-result",
    "revoke-result",
    "change",
    "review",
    "reject-change",
    "apply-change",
    "end",
}


def parse_command(text: str) -> TuiCommand:
    """Parse one command without shell interpolation or command execution."""

    if any(ord(character) < 32 and character not in {"\t"} for character in text):
        raise ValueError("Control characters are not allowed in terminal commands.")
    try:
        parts = shlex.split(text, posix=False)
    except ValueError as exc:
        raise ValueError(f"Command quoting is invalid: {exc}") from exc
    if not parts:
        return TuiCommand("status")
    normalized: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in {"\"", "'"}:
            part = part[1:-1]
        normalized.append(part)
    parts = normalized
    name = _ALIASES.get(parts[0].lower(), parts[0].lower())
    if name not in _ALLOWED:
        raise ValueError("Unknown command. Use help to list structured actions.")
    return TuiCommand(name, tuple(parts[1:]))


HELP_TEXT = """Structured commands

Connection and scope
  connect [url]               bootstrap the trusted local session
  status                      show current backend, scope, manifest, and run
  doctor [workspace]          static doctor; add --active for a live probe
  readiness [workspace]       persist a readiness attestation
  scope root|SPACE_ID         return to Root or switch to an allowed Space

Selection
  conversations               list visible conversations
  models                      list enabled model instances (Root scope)
  conversation ID             select one conversation
  model ID                    select one model instance
  turn ID|none                select a prepared turn capability context
  project ID|none             select or clear a Project binding
  workspace PATH              select the explicit Root workspace
  runtime fake|acp_sidecar    select the controlled runtime kind

Controlled actions
  describe [summary]          describe the structured Runtime contract
  list [MAX_ENTRIES]          list the authorized workspace
  read RELATIVE_PATH          read one authorized relative path
  patch RELATIVE_PATH FILE    propose a unified diff from FILE; never writes directly
  long-running [summary]      start the cancellable test action
  events                      refresh ordered events
  watch [SECONDS]             poll the active run for bounded time
  cancel                      cancel the active task/run
  confirm | reject            decide an awaiting Runtime task
  grant-result                explicitly grant a completed trusted result to context
  revoke-result               revoke the active result-context grant

Change review
  change                      refresh the active Change Set
  review FILE_ID[,FILE_ID]    approve selected files for review
  reject-change [reason]      reject the active Change Set
  apply-change                apply only after review and Pending Change approval

Lifecycle
  sessions | tasks            list durable records
  task ID                     select an existing orchestrator task
  end                         end the active CLI session
  clear                       clear the screen
  quit                        request session shutdown and exit

There is no raw shell mode. Reflection, readiness, and manifests never grant authority.
"""
