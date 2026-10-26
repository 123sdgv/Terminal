"""Trusted HTTP caller and active-space context.

The public API must never infer authority from caller-supplied ``actor_type`` or
``actor_id`` fields.  A RequestContext is created by the local-session
middleware and attached to ``request.state``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

ScopeType = Literal["root_chat", "room", "project", "object"]


@dataclass(frozen=True, slots=True)
class RequestContext:
    """Server-owned identity and active permission scope for one HTTP request."""

    actor_type: str
    actor_id: str
    session_id: str
    scope_type: ScopeType
    active_space_id: str
    owning_room_id: str | None
    can_manage_root: bool
    auth_source: str
    issued_at: int
    expires_at: int

    @property
    def is_root_scope(self) -> bool:
        return self.scope_type == "root_chat" and self.active_space_id == "space-root"

    def with_scope(
        self,
        *,
        scope_type: ScopeType,
        active_space_id: str,
        owning_room_id: str | None,
        issued_at: int,
        expires_at: int,
    ) -> "RequestContext":
        return replace(
            self,
            scope_type=scope_type,
            active_space_id=active_space_id,
            owning_room_id=owning_room_id,
            issued_at=issued_at,
            expires_at=expires_at,
        )

    def public_dict(self) -> dict[str, Any]:
        """Return the safe, non-secret portion of the caller context."""

        return {
            "actor_type": self.actor_type,
            "actor_id": self.actor_id,
            "session_id": self.session_id,
            "scope_type": self.scope_type,
            "active_space_id": self.active_space_id,
            "owning_room_id": self.owning_room_id,
            "can_manage_root": self.can_manage_root,
            "auth_source": self.auth_source,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
        }
