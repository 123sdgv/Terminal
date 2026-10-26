"""Backend-owned scope profiles for Root, Room, and Project TUI sessions.

TUI-01 does not add a terminal appearance or arbitrary command execution.  It
freezes a scope-specific contract on top of the existing controlled CLI
runtime so the same runtime cannot silently acquire Root authority in a Room.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from private_ai_terminal.cli.contracts import CliOrchestratorAction
from private_ai_terminal.domain.errors import AppError

TUI_MANIFEST_POLICY_VERSION = "v42-tui01-v1"
_SUPPORTED_SCOPES = {"root_chat", "room", "project"}

_ROOT_SCOPE_CAPABILITIES = {
    "room.create": "control_plane_route_only",
    "room.configure": "control_plane_route_only",
    "capability.bind": "control_plane_route_only",
    "project.create": "control_plane_route_only",
    "authorized_workspace.read": "runtime_available",
    "authorized_workspace.write_confirmed": "change_set_then_pending_change",
    "command.execute_confirmed": "unavailable_in_tui01",
}
_ROOM_SCOPE_CAPABILITIES = {
    "room_project.read": "runtime_available",
    "room_project.patch_propose": "runtime_available",
    "room_project.run": "unavailable_in_tui01",
    "room_project.preview": "unavailable_in_tui01",
    "snapshot.create": "unavailable_in_tui01",
}
_PROJECT_SCOPE_CAPABILITIES = {
    "project_workspace.read": "runtime_available",
    "project_workspace.patch_propose": "runtime_available",
    "project_workspace.run": "unavailable_in_tui01",
    "project_workspace.preview": "unavailable_in_tui01",
    "snapshot.create": "unavailable_in_tui01",
}
_COMMON_DENIED = {
    "permission.bypass",
    "context_builder.bypass",
    "pending_change.bypass",
    "private_notebook.read_implicit",
    "public_core_memory.read_implicit",
    "command.execute_unconfirmed",
    "workspace.write_direct",
}
_ROOM_DENIED = {
    "room.create",
    "global_mcp.configure",
    "global_skill.install",
    "system_settings.write",
    "other_room.read",
    "external_path.read",
}
_PROJECT_DENIED = _ROOM_DENIED | {"room.configure", "capability.bind"}


class TuiCapabilityManifestService:
    """Create and verify immutable backend-owned TUI contract overlays."""

    def overview(self) -> dict[str, Any]:
        return {
            "milestone": "V42-BE-TUI-01-R1",
            "policy_version": TUI_MANIFEST_POLICY_VERSION,
            "same_runtime_different_scope_manifest": True,
            "root_profile": "root_tui",
            "room_profile": "room_tui_restricted",
            "project_profile": "project_tui_restricted",
            "arbitrary_command_execution": False,
            "direct_workspace_write": False,
            "final_tui_appearance": False,
            "concrete_room": False,
        }

    def build_overlay(
        self,
        *,
        scope_type: str,
        workspace_root: str,
        workspace_binding_source: str,
        action: CliOrchestratorAction,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        if scope_type not in _SUPPORTED_SCOPES:
            raise AppError("PTA-TUI-SCOPE-0403", "Unsupported TUI caller scope.", 403)
        expected_binding_source = {
            "root_chat": "user_confirmed",
            "room": "room_binding",
            "project": "project_binding",
        }[scope_type]
        if workspace_binding_source != expected_binding_source:
            raise AppError("PTA-TUI-SCOPE-0403", "TUI workspace binding source does not match its scope.", 403)
        if scope_type == "project" and not project_id:
            raise AppError("PTA-TUI-SCOPE-0403", "Project TUI scope requires a project binding.", 403)
        if scope_type != "project" and project_id is not None:
            raise AppError("PTA-TUI-SCOPE-0403", "Only Project TUI scope may carry a project binding.", 403)
        runtime_operations = ["workspace.list", "workspace.read"]
        if action == CliOrchestratorAction.PROPOSE_PATCH:
            runtime_operations.append("workspace.patch_propose")

        if scope_type == "root_chat":
            profile = "root_tui"
            scope_capabilities = dict(_ROOT_SCOPE_CAPABILITIES)
            denied = set(_COMMON_DENIED) | {"other_room.content.read_implicit"}
        elif scope_type == "room":
            profile = "room_tui_restricted"
            scope_capabilities = dict(_ROOM_SCOPE_CAPABILITIES)
            denied = set(_COMMON_DENIED) | set(_ROOM_DENIED)
        else:
            profile = "project_tui_restricted"
            scope_capabilities = dict(_PROJECT_SCOPE_CAPABILITIES)
            denied = set(_COMMON_DENIED) | set(_PROJECT_DENIED)

        contract = {
            "profile": profile,
            "scope_type": scope_type,
            "action": action.value,
            "workspace_root": workspace_root,
            "workspace_binding_source": workspace_binding_source,
            "project_id": project_id,
            "runtime_operations": sorted(runtime_operations),
            "scope_capabilities": scope_capabilities,
            "denied_capabilities": sorted(denied),
            "formal_write_mode": "change_set_then_pending_change",
            "runtime_write_mode": "patch_proposal_only",
            "context_content_forwarded": False,
            "private_notebook_forwarded": False,
            "public_core_memory_forwarded": False,
            "other_room_content_forwarded": False,
            "result_context_requires_explicit_grant": True,
            "authority_grant": False,
            "command_execution_enabled": False,
            "direct_workspace_write_enabled": False,
            "final_tui_appearance": False,
        }
        digest = self._digest(TUI_MANIFEST_POLICY_VERSION, contract)
        return {
            "manifest_policy_version": TUI_MANIFEST_POLICY_VERSION,
            "manifest_sha256": digest,
            "tui_contract": contract,
        }

    def verify_session_manifest(self, manifest: dict[str, Any]) -> None:
        present = {
            key for key in ("manifest_policy_version", "manifest_sha256", "tui_contract") if key in manifest
        }
        if not present:
            return
        if present != {"manifest_policy_version", "manifest_sha256", "tui_contract"}:
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI manifest overlay is incomplete.", 409)
        policy_version = str(manifest.get("manifest_policy_version") or "")
        contract = manifest.get("tui_contract")
        actual_hash = str(manifest.get("manifest_sha256") or "")
        if policy_version != TUI_MANIFEST_POLICY_VERSION or not isinstance(contract, dict):
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI manifest policy is invalid.", 409)
        expected_hash = self._digest(policy_version, contract)
        if actual_hash != expected_hash:
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI manifest hash does not match its frozen contract.", 409)
        try:
            action = CliOrchestratorAction(str(contract.get("action") or ""))
        except ValueError as exc:
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI manifest action is invalid.", 409) from exc
        try:
            canonical = self.build_overlay(
                scope_type=str(contract.get("scope_type") or ""),
                workspace_root=str(contract.get("workspace_root") or ""),
                workspace_binding_source=str(contract.get("workspace_binding_source") or ""),
                action=action,
                project_id=(str(contract["project_id"]) if contract.get("project_id") is not None else None),
            )
        except AppError as exc:
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI manifest scope binding is invalid.", 409) from exc
        if contract != canonical["tui_contract"] or actual_hash != canonical["manifest_sha256"]:
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI manifest does not match the backend-owned scope policy.", 409)
        outer_operations = sorted(str(item) for item in (manifest.get("allowed_operations") or []))
        contract_operations = sorted(str(item) for item in (contract.get("runtime_operations") or []))
        if outer_operations != contract_operations:
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI runtime operations do not match the scope contract.", 409)
        if str(manifest.get("workspace_root") or "") != str(contract.get("workspace_root") or ""):
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI workspace does not match the scope contract.", 409)
        if str(manifest.get("formal_write_mode") or "") != str(contract.get("formal_write_mode") or ""):
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI formal-write mode does not match the scope contract.", 409)
        if contract.get("authority_grant") is not False:
            raise AppError("PTA-TUI-MANIFEST-1001", "A TUI manifest cannot be used as an authority grant.", 409)
        if contract.get("command_execution_enabled") is not False:
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI-01 does not permit command execution.", 409)
        if contract.get("direct_workspace_write_enabled") is not False:
            raise AppError("PTA-TUI-MANIFEST-1001", "TUI-01 does not permit direct workspace writes.", 409)

    @staticmethod
    def _digest(policy_version: str, contract: dict[str, Any]) -> str:
        payload = json.dumps(
            {"manifest_policy_version": policy_version, "tui_contract": contract},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()
