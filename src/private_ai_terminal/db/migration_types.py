"""Migration data structures."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Migration:
    version: str
    name: str
    upgrade_sql: str
    downgrade_sql: str | None = None

    @property
    def checksum(self) -> str:
        payload = f"{self.version}\n{self.name}\n{self.upgrade_sql}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()
