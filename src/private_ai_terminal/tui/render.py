"""Safe terminal rendering with narrow-console degradation."""

from __future__ import annotations

import json
import re
import shutil
from typing import Any
import unicodedata

from private_ai_terminal.tui.input import HELP_TEXT
from private_ai_terminal.tui.state import TuiState

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{8,}", re.IGNORECASE),
    re.compile(r"pta_local_session\s*[=:]\s*[^\s;,]+", re.IGNORECASE),
    re.compile(r'"(?:token|secret|password|api_key|cookie)"\s*:\s*"[^"]+"', re.IGNORECASE),
    re.compile(
        r"\b(?:api[_-]?key|token|secret|password|cookie)\b\s*[=:]\s*[^\s,;]+",
        re.IGNORECASE,
    ),
    re.compile(r"Basic\s+[A-Za-z0-9+/=]{8,}", re.IGNORECASE),
)
_CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BIDI_PATTERN = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_ANSI_PATTERN = re.compile(r"\x1b\[[0-9;]*m")


def safe_text(value: Any, *, limit: int = 600) -> str:
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            text = str(value)
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    text = _CONTROL_PATTERN.sub("?", text)
    text = _BIDI_PATTERN.sub("?", text)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    if len(text) > limit:
        return f"{text[: max(0, limit - 1)]}…"
    return text


def _character_width(character: str) -> int:
    if unicodedata.combining(character):
        return 0
    return 2 if unicodedata.east_asian_width(character) in {"W", "F"} else 1


def _visible_width(text: str) -> int:
    plain = _ANSI_PATTERN.sub("", text)
    return sum(_character_width(character) for character in plain)


def _clip(text: str, width: int) -> str:
    if width <= 0:
        return ""
    if _visible_width(text) <= width:
        return text
    if width == 1:
        return "…"
    target = width - 1
    result: list[str] = []
    visible = 0
    index = 0
    has_ansi = False
    while index < len(text):
        ansi = _ANSI_PATTERN.match(text, index)
        if ansi is not None:
            result.append(ansi.group(0))
            has_ansi = True
            index = ansi.end()
            continue
        character = text[index]
        character_width = _character_width(character)
        if visible + character_width > target:
            break
        result.append(character)
        visible += character_width
        index += 1
    clipped = "".join(result) + "…"
    if has_ansi:
        clipped += "\x1b[0m"
    return clipped


def _field(item: dict[str, Any] | None, name: str, fallback: str = "-") -> str:
    if not item:
        return fallback
    return safe_text(item.get(name) or fallback, limit=160)


class TerminalRenderer:
    """Render a stable five-region terminal view without external UI libraries."""

    def __init__(self, *, color: bool = True, unicode_symbols: bool = True) -> None:
        self.color = color
        self.unicode_symbols = unicode_symbols

    @property
    def clear_sequence(self) -> str:
        return "\x1b[2J\x1b[H"

    def render(self, state: TuiState, *, width: int | None = None, height: int | None = None) -> str:
        size = shutil.get_terminal_size((100, 32))
        resolved_width = max(24, width or size.columns)
        resolved_height = max(12, height or size.lines)
        line = "─" if self.unicode_symbols else "-"
        divider = line * resolved_width
        connected = self._badge("ONLINE", "green") if state.connected else self._badge("OFFLINE", "red")
        doctor_status = str((state.doctor.get("cli_doctor") or {}).get("status") or "unknown").upper()
        run_status = state.run_status.upper()
        header = _clip(
            f"PRIVATE AI TERMINAL 4.2  {connected}  DOCTOR:{doctor_status}  RUN:{run_status}",
            resolved_width,
        )
        context_line = _clip(
            f"Scope {state.scope_type} / {state.active_space_id}  Profile {state.profile}  "
            f"Manifest {state.manifest_hash[:12]}",
            resolved_width,
        )
        selection = state.selection
        selection_line = _clip(
            f"Conversation {selection.conversation_id or '-'}  Model {selection.model_instance_id or '-'}  "
            f"Turn {selection.turn_id or '-'}",
            resolved_width,
        )
        project_line = _clip(
            f"Project {selection.project_id or '-'}  Runtime {selection.runtime_kind}", resolved_width
        )
        workspace_line = _clip(f"Workspace {selection.workspace_root or '-'}", resolved_width)

        lines = [header, context_line, selection_line, project_line, workspace_line, divider]
        if state.show_help:
            for item in HELP_TEXT.rstrip().splitlines():
                lines.append(_clip(item, resolved_width))
            return "\n".join(lines[: resolved_height - 1])

        lines.append(self._title("EVENT TRANSCRIPT"))
        event_room = max(3, resolved_height - 17)
        event_lines = [self._format_event(item, resolved_width) for item in state.events[-event_room:]]
        if not event_lines:
            event_lines = ["No runtime events. Use describe, list, read, patch, or long-running."]
        lines.extend(event_lines)
        lines.append(divider)
        lines.append(self._title("REVIEW / RECOVERY"))
        if state.active_change_set:
            change_id = _field(state.active_change_set, "id")
            change_status = _field(state.active_change_set, "status")
            lines.append(_clip(f"Change Set {change_id}  status={change_status}", resolved_width))
            for item in state.change_files[:3]:
                lines.append(
                    _clip(
                        f"  file {_field(item, 'id')}  {_field(item, 'relative_path')}  "
                        f"review={_field(item, 'review_status')}",
                        resolved_width,
                    )
                )
        else:
            lines.append(_clip("No active Change Set. Patch proposals never write directly.", resolved_width))
        result_context_status = _field(state.active_task, "result_context_status", "not_granted")
        lines.append(_clip(f"Result context status={result_context_status}", resolved_width))
        matched = list(state.reflection_preflight.get("matched_lesson_ids") or [])
        lines.append(
            _clip(
                f"Reflection approved-only matches={len(matched)} permission_grant=false "
                f"content_forwarded=false",
                resolved_width,
            )
        )
        if state.error:
            recovery = state.error.get("recovery") or {}
            lines.append(
                _clip(
                    f"ERROR {safe_text(state.error.get('code'))}: {safe_text(state.error.get('message'))}",
                    resolved_width,
                )
            )
            action = recovery.get("recommended_action")
            if action:
                lines.append(_clip(f"Recovery: {safe_text(action)}", resolved_width))
        elif state.notice:
            lines.append(_clip(f"INFO {safe_text(state.notice)}", resolved_width))
        else:
            lines.append(_clip("Ready. Type help for the structured command map.", resolved_width))
        lines.append(divider)
        lines.append(_clip("[help] commands  [events] refresh  [cancel] stop  [quit] safe exit", resolved_width))
        return "\n".join(lines[: resolved_height - 1])

    def _format_event(self, event: dict[str, Any], width: int) -> str:
        sequence = event.get("sequence") or event.get("sequence_number") or "?"
        name = event.get("event_name") or event.get("event_type") or "event"
        status = event.get("status") or ""
        payload = event.get("payload") or event.get("data") or event.get("metadata") or {}
        summary = ""
        if isinstance(payload, dict):
            for key in ("message", "phase", "relative_path", "action", "error_code"):
                if payload.get(key):
                    summary = f" {key}={safe_text(payload[key], limit=180)}"
                    break
        return _clip(f"{sequence:>4}  {safe_text(name, limit=100)} {safe_text(status)}{summary}", width)

    def _title(self, text: str) -> str:
        return self._badge(text, "cyan")

    def _badge(self, text: str, color: str) -> str:
        if not self.color:
            return f"[{text}]"
        codes = {"green": "32", "red": "31", "cyan": "36"}
        return f"\x1b[{codes[color]}m[{text}]\x1b[0m"
