from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        app_env="test",
        data_dir=tmp_path,
        debug=False,
        **{"local_session_secret": "cap01-local-session-signing-material-0001"},
    )
    DatabaseService(settings).upgrade()
    return settings


def make_client(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = Settings(
        app_env="development",
        data_dir=tmp_path,
        debug=False,
        **{"local_session_secret": "cap01-local-session-signing-material-0001"},
    )
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    return settings, client


def apply_pending(client: TestClient, response, *, result_key: str) -> dict:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def create_room(client: TestClient, name: str) -> dict:
    response = client.post(
        "/api/spaces",
        headers={"X-Idempotency-Key": f"cap01-room:{name}"},
        json={"parent_id": "space-app-room-area", "space_type": "app_room", "name": name},
    )
    return apply_pending(client, response, result_key="space")


def mount(client: TestClient, *, space_id: str, key: str, idem: str) -> dict:
    response = client.post(
        f"/api/capabilities/spaces/{space_id}/bindings",
        headers={"X-Idempotency-Key": idem},
        json={"capability_key": key, "binding_policy": {"source": "test"}},
    )
    return apply_pending(client, response, result_key="binding")


def test_cap01_migration_creates_registry_mount_turn_invocation_and_snapshot_tables(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert {
        "capability_registry",
        "space_capability_bindings",
        "turn_capability_selections",
        "capability_invocations",
        "capability_effective_snapshots",
    } <= tables


def test_seeded_registry_is_honest_about_shells_and_production_readiness(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    response = client.get("/api/capabilities/registry")
    assert response.status_code == 200, response.text
    rows = {row["capability_key"]: row for row in response.json()["capabilities"]}
    assert rows["web_search"]["lifecycle_state"] == "available"
    assert rows["mcp_tool_results"]["metadata"]["real_execution"] is False
    assert rows["python_sandbox"]["metadata"]["production_ready"] is False
    assert rows["skill_runtime"]["enabled"] is True
    assert rows["skill_runtime"]["lifecycle_state"] == "available"
    assert rows["skill_runtime"]["metadata"]["contract_only_execution"] == 1
    assert rows["skill_runtime"]["metadata"]["arbitrary_command_execution"] == 0
    assert rows["cli_runtime"]["metadata"]["sidecar_default_enabled"] is False


def test_global_registry_create_is_root_only_and_uses_pending_kernel(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room = create_room(client, "CAP Room")
    assert client.post("/api/session/context/switch", json={"space_id": room["id"]}).status_code == 200
    denied = client.post(
        "/api/capabilities/registry",
        headers={"X-Idempotency-Key": "room-registry-create"},
        json={"capability_key": "room.fake", "display_name": "Fake", "capability_kind": "tool"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "PTA-CAP-SCOPE-0403"
    assert client.post("/api/session/context/root").status_code == 200
    proposal = client.post(
        "/api/capabilities/registry",
        headers={"X-Idempotency-Key": "root-registry-create"},
        json={
            "capability_key": "custom.reader",
            "display_name": "Custom Reader",
            "capability_kind": "tool",
            "lifecycle_state": "configured",
        },
    )
    assert proposal.status_code == 200
    assert client.get("/api/capabilities/registry/custom.reader").status_code == 404
    created = apply_pending(client, proposal, result_key="capability")
    assert created["capability_key"] == "custom.reader"


def test_registry_and_binding_writes_require_idempotency_headers(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    registry = client.post(
        "/api/capabilities/registry",
        json={"capability_key": "missing.idem", "display_name": "Missing", "capability_kind": "tool"},
    )
    assert registry.status_code == 422
    binding = client.post(
        "/api/capabilities/spaces/space-root/bindings",
        json={"capability_key": "project_files"},
    )
    assert binding.status_code == 422


def test_space_mount_is_explicit_and_root_mount_does_not_inherit_to_room(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room = create_room(client, "No Inheritance Room")
    mount(client, space_id="space-root", key="project_files", idem="mount-root-project-files")
    root_effective = client.get("/api/capabilities/effective", params={"space_id": "space-root"})
    assert root_effective.status_code == 200
    assert root_effective.json()["effective_capabilities"]["effective_count"] == 1
    room_effective = client.get("/api/capabilities/effective", params={"space_id": room["id"]})
    assert room_effective.status_code == 200
    payload = room_effective.json()["effective_capabilities"]
    assert payload["inheritance"] == "none"
    assert payload["capabilities"] == []


def test_room_can_mount_own_capability_but_cannot_mount_other_room(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room_a = create_room(client, "Mount Room A")
    room_b = create_room(client, "Mount Room B")
    assert client.post("/api/session/context/switch", json={"space_id": room_a["id"]}).status_code == 200
    own = client.post(
        f"/api/capabilities/spaces/{room_a['id']}/bindings",
        headers={"X-Idempotency-Key": "room-a-mount"},
        json={"capability_key": "project_files"},
    )
    assert own.status_code == 200, own.text
    apply_pending(client, own, result_key="binding")
    cross = client.post(
        f"/api/capabilities/spaces/{room_b['id']}/bindings",
        headers={"X-Idempotency-Key": "room-a-cross-mount"},
        json={"capability_key": "project_files"},
    )
    assert cross.status_code == 403


def test_turn_selection_can_only_enable_capabilities_mounted_in_same_space(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room = create_room(client, "Turn Room")
    assert client.post("/api/session/context/switch", json={"space_id": room["id"]}).status_code == 200
    denied = client.put(
        "/api/capabilities/turns/turn-1/selection",
        json={"space_id": room["id"], "capability_keys": ["web_search"]},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "PTA-CAP-TURN-0403"
    mount(client, space_id=room["id"], key="project_files", idem="turn-room-mount")
    selected = client.put(
        "/api/capabilities/turns/turn-1/selection",
        json={"space_id": room["id"], "capability_keys": ["project_files"]},
    )
    assert selected.status_code == 200, selected.text
    assert [row["capability_key"] for row in selected.json()["selection"]] == ["project_files"]


def test_effective_snapshot_distinguishes_configured_mounted_turn_enabled_and_actual_called(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    mount(client, space_id="space-root", key="project_files", idem="effective-mount")
    assert client.put(
        "/api/capabilities/turns/turn-effective/selection",
        json={"space_id": "space-root", "capability_keys": ["project_files"]},
    ).status_code == 200
    before = client.get(
        "/api/capabilities/effective",
        params={"space_id": "space-root", "turn_id": "turn-effective", "persist_snapshot": True},
    ).json()["effective_capabilities"]
    item = before["capabilities"][0]
    assert (item["configured"], item["mounted"], item["turn_enabled"], item["actual_called"], item["effective"]) == (
        True,
        True,
        True,
        False,
        True,
    )
    from private_ai_terminal.services.capability_service import CapabilityService

    service = CapabilityService(settings)
    invocation = service.start_invocation(
        capability_key="project_files",
        space_id="space-root",
        turn_id="turn-effective",
        actor_type="system",
        input_data={"path": "PRIVATE_SENTINEL_DO_NOT_STORE", "item_count": 1},
    )
    service.finish_invocation(
        invocation["id"], status="succeeded", output_data={"body": "OUTPUT_SENTINEL_DO_NOT_STORE", "result_count": 1}
    )
    after = client.get(
        "/api/capabilities/effective",
        params={"space_id": "space-root", "turn_id": "turn-effective"},
    ).json()["effective_capabilities"]
    assert after["actual_called_count"] == 1
    assert after["capabilities"][0]["actual_called"] is True


def test_external_model_allowed_tools_intersects_effective_capabilities(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    mount(client, space_id="space-root", key="project_files", idem="model-project-mount")
    mount(client, space_id="space-root", key="web_search", idem="model-search-mount")
    assert client.put(
        "/api/capabilities/turns/model-turn/selection",
        json={"space_id": "space-root", "capability_keys": ["project_files", "web_search"]},
    ).status_code == 200
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        upstream_model_id="external-test",
        user_display_name="External Test",
        system_identity_type="room_external_model",
        runtime_role="main_chat",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-root",
        allowed_tools=["project_files"],
    )
    result = client.get(
        "/api/capabilities/effective",
        params={"space_id": "space-root", "turn_id": "model-turn", "model_instance_id": model["id"]},
    ).json()["effective_capabilities"]
    by_key = {row["capability_key"]: row for row in result["capabilities"]}
    assert by_key["project_files"]["effective"] is True
    assert by_key["web_search"]["effective"] is False
    assert by_key["web_search"]["denial_reasons"] == ["model_not_granted"]


def test_disabled_registry_item_cannot_be_mounted_or_enabled_for_turn(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    proposal = client.post(
        "/api/capabilities/registry",
        headers={"X-Idempotency-Key": "create-disabled-capability"},
        json={
            "capability_key": "disabled.test",
            "display_name": "Disabled Test",
            "capability_kind": "tool",
            "lifecycle_state": "disabled",
            "enabled": False,
        },
    )
    assert proposal.status_code == 200, proposal.text
    apply_pending(client, proposal, result_key="capability")
    disabled = client.post(
        "/api/capabilities/spaces/space-root/bindings",
        headers={"X-Idempotency-Key": "disabled-test-mount"},
        json={"capability_key": "disabled.test"},
    )
    assert disabled.status_code == 400
    assert disabled.json()["error"]["code"] == "PTA-CAP-1004"


def test_unmount_via_pending_removes_effective_capability(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    mount(client, space_id="space-root", key="project_files", idem="unmount-initial")
    proposal = client.delete(
        "/api/capabilities/spaces/space-root/bindings/project_files",
        headers={"X-Idempotency-Key": "unmount-project-files"},
    )
    binding = apply_pending(client, proposal, result_key="binding")
    assert binding["enabled"] is False
    result = client.get("/api/capabilities/effective", params={"space_id": "space-root"}).json()[
        "effective_capabilities"
    ]
    assert result["effective_count"] == 0
    assert result["capabilities"][0]["denial_reasons"] == ["binding_disabled"]


def test_public_http_cannot_fabricate_actual_invocation_receipts(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    response = client.post(
        "/api/capabilities/invocations",
        json={"capability_key": "project_files", "space_id": "space-root", "turn_id": "fake"},
    )
    assert response.status_code == 405


def test_invocation_receipts_store_hashes_and_shape_not_raw_bodies(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    mount(client, space_id="space-root", key="project_files", idem="receipt-mount")
    client.put(
        "/api/capabilities/turns/receipt-turn/selection",
        json={"space_id": "space-root", "capability_keys": ["project_files"]},
    )
    from private_ai_terminal.services.capability_service import CapabilityService

    service = CapabilityService(settings)
    invocation = service.start_invocation(
        capability_key="project_files",
        space_id="space-root",
        turn_id="receipt-turn",
        input_data={"body": "INPUT_SECRET_SENTINEL", "operation": "read", "item_count": 2},
    )
    finished = service.finish_invocation(
        invocation["id"],
        status="succeeded",
        output_data={"body": "OUTPUT_SECRET_SENTINEL", "status": "ok", "result_count": 2},
    )
    serialized = json.dumps(finished, ensure_ascii=False)
    assert "INPUT_SECRET_SENTINEL" not in serialized
    assert "OUTPUT_SECRET_SENTINEL" not in serialized
    assert finished["input_summary"]["operation"] == "read"
    assert finished["output_summary"]["result_count"] == 2
    database_bytes = settings.database_path.read_bytes()
    assert b"INPUT_SECRET_SENTINEL" not in database_bytes
    assert b"OUTPUT_SECRET_SENTINEL" not in database_bytes


def test_invocation_requires_turn_selection_not_only_mount(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    mount(client, space_id="space-root", key="project_files", idem="selection-required-mount")
    from private_ai_terminal.domain.errors import AppError
    from private_ai_terminal.services.capability_service import CapabilityService

    with pytest.raises(AppError) as exc:
        CapabilityService(settings).start_invocation(
            capability_key="project_files", space_id="space-root", turn_id="not-selected"
        )
    assert exc.value.code == "PTA-CAP-INVOKE-0403"


def test_turn_selection_and_invocation_lists_are_room_scoped(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    room_a = create_room(client, "Receipt Room A")
    room_b = create_room(client, "Receipt Room B")
    mount(client, space_id=room_a["id"], key="project_files", idem="receipt-a-mount")
    mount(client, space_id=room_b["id"], key="project_files", idem="receipt-b-mount")
    assert client.post("/api/session/context/switch", json={"space_id": room_a["id"]}).status_code == 200
    assert client.put(
        "/api/capabilities/turns/room-a-turn/selection",
        json={"space_id": room_a["id"], "capability_keys": ["project_files"]},
    ).status_code == 200
    from private_ai_terminal.services.capability_service import CapabilityService

    CapabilityService(settings).start_invocation(
        capability_key="project_files", space_id=room_a["id"], turn_id="room-a-turn"
    )
    assert client.get(
        "/api/capabilities/invocations", params={"space_id": room_a["id"]}
    ).status_code == 200
    assert client.get(
        "/api/capabilities/invocations", params={"space_id": room_b["id"]}
    ).status_code == 404


def test_registry_update_uses_pending_and_disabled_state_blocks_effective_use(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    mount(client, space_id="space-root", key="project_files", idem="disable-registry-mount")
    proposal = client.patch(
        "/api/capabilities/registry/project_files",
        headers={"X-Idempotency-Key": "disable-project-files-registry"},
        json={"enabled": False, "lifecycle_state": "disabled"},
    )
    assert proposal.status_code == 200
    before = client.get("/api/capabilities/registry/project_files").json()["capability"]
    assert before["enabled"] is True
    updated = apply_pending(client, proposal, result_key="capability")
    assert updated["enabled"] is False
    effective = client.get("/api/capabilities/effective", params={"space_id": "space-root"}).json()[
        "effective_capabilities"
    ]
    assert effective["effective_count"] == 0
    assert effective["capabilities"][0]["denial_reasons"] == ["capability_disabled"]


def test_health_reports_capability_registry_without_claiming_shells_are_production_ready(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    health = client.get("/health")
    assert health.status_code == 200
    features = health.json()["business_features"]
    assert features["capability_registry"] == "implemented_in_v42_cap01"
    assert features["capability_mount_inheritance"] == "none_explicit_mounts_only"
    assert features["capability_actual_invocations"] == "receipt_kernel_implemented_adapters_incremental"
    assert features["v312_search"] != "production_ready"


def test_openapi_exposes_read_and_pending_write_contract_but_no_invocation_write_route(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/capabilities/registry" in paths
    assert "post" in paths["/api/capabilities/registry"]
    assert "/api/capabilities/spaces/{space_id}/bindings" in paths
    assert "/api/capabilities/effective" in paths
    assert paths["/api/capabilities/invocations"].keys() == {"get"}
