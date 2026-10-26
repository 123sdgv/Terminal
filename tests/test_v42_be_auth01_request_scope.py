from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.database_service import DatabaseService


def make_client(tmp_path: Path, *, app_env: str = "development") -> tuple[Settings, TestClient]:
    settings = Settings(
        app_env=app_env,
        data_dir=tmp_path,
        debug=False,
        **{"local_session_secret": "v42-auth01-test-signing-material-0001"},
    )
    DatabaseService(settings).upgrade()
    return settings, TestClient(create_app(settings))


def bootstrap_root(client: TestClient) -> dict:
    response = client.get("/")
    assert response.status_code == 200
    context = client.get("/api/session/context")
    assert context.status_code == 200, context.text
    return context.json()["request_context"]


def apply_pending(client: TestClient, response, *, expected_key: str = "space") -> dict:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][expected_key]


def create_room(client: TestClient, name: str) -> dict:
    response = client.post(
        "/api/spaces",
        json={"parent_id": "space-app-room-area", "space_type": "app_room", "name": name},
        headers={"X-Idempotency-Key": f"auth01-create-room-{name.lower().replace(' ', '-')}"},
    )
    return apply_pending(client, response)


def test_development_api_requires_signed_cookie_and_root_bootstrap(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)

    health = client.get("/health")
    assert health.status_code == 200
    blocked = client.get("/api/spaces/tree")
    assert blocked.status_code == 401
    assert blocked.json()["error"]["code"] == "PTA-AUTH-0401"

    root = client.get("/")
    assert root.status_code == 200
    cookie_header = root.headers["set-cookie"]
    assert "pta_local_session=" in cookie_header
    assert "HttpOnly" in cookie_header
    assert "SameSite=strict" in cookie_header

    context = client.get("/api/session/context")
    assert context.status_code == 200
    body = context.json()["request_context"]
    assert body["actor_type"] == "user"
    assert body["actor_id"] == "local-user"
    assert body["scope_type"] == "root_chat"
    assert body["active_space_id"] == "space-root"
    assert context.headers["x-pta-caller-scope"] == "root_chat"

    token = client.cookies.get("pta_local_session")
    assert token
    client.cookies.set("pta_local_session", token[:-1] + ("A" if token[-1] != "A" else "B"))
    tampered = client.get("/api/spaces/tree")
    assert tampered.status_code == 401
    assert tampered.json()["error"]["code"] == "PTA-AUTH-0401"


def test_untrusted_host_is_rejected_before_application_routes(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    response = client.get("/", headers={"host": "attacker.example"})
    assert response.status_code == 400


def test_root_room_scope_tree_and_mutation_boundaries(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    bootstrap_root(client)
    room_a = create_room(client, "Room A")
    room_b = create_room(client, "Room B")

    switched = client.post("/api/session/context/switch", json={"space_id": room_a["id"]})
    assert switched.status_code == 200, switched.text
    assert switched.json()["request_context"]["scope_type"] == "room"
    assert switched.headers["x-pta-caller-scope"] == "room"

    tree = client.get("/api/spaces/tree")
    assert tree.status_code == 200
    assert [node["id"] for node in tree.json()["spaces"]] == [room_a["id"]]

    cross_room_read = client.get(f"/api/spaces/{room_b['id']}")
    assert cross_room_read.status_code == 404
    assert cross_room_read.json()["error"]["code"] == "PTA-SPACE-0404"

    top_level_create = client.post(
        "/api/spaces",
        json={"parent_id": "space-app-room-area", "space_type": "app_room", "name": "forbidden"},
        headers={"X-Idempotency-Key": "auth01-room-top-level-denied"},
    )
    assert top_level_create.status_code == 403
    assert top_level_create.json()["error"]["code"] == "PTA-SPACE-SCOPE-0403"

    cabinet_response = client.post(
        "/api/spaces",
        json={"parent_id": room_a["id"], "space_type": "cabinet", "name": "Room A cabinet"},
        headers={"X-Idempotency-Key": "auth01-room-a-cabinet"},
    )
    cabinet = apply_pending(client, cabinet_response)
    assert cabinet["parent_id"] == room_a["id"]

    cross_room_create = client.post(
        "/api/spaces",
        json={"parent_id": room_b["id"], "space_type": "cabinet", "name": "cross-room"},
        headers={"X-Idempotency-Key": "auth01-cross-room-create-denied"},
    )
    assert cross_room_create.status_code == 403

    mutate_scope_root = client.patch(
        f"/api/spaces/{room_a['id']}/sort",
        json={"sort_order": 99},
        headers={"X-Idempotency-Key": "auth01-room-sort-root-denied"},
    )
    assert mutate_scope_root.status_code == 403

    back = client.post("/api/session/context/root")
    assert back.status_code == 200
    assert back.json()["request_context"]["scope_type"] == "root_chat"
    full_tree = client.get("/api/spaces/tree")
    assert full_tree.status_code == 200
    assert full_tree.json()["spaces"][0]["id"] == "space-root"


def test_project_or_object_scope_is_narrower_than_owning_room(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    bootstrap_root(client)
    room = create_room(client, "Scoped Room")
    cabinet_a = apply_pending(
        client,
        client.post(
            "/api/spaces",
            json={"parent_id": room["id"], "space_type": "cabinet", "name": "Cabinet A"},
            headers={"X-Idempotency-Key": "auth01-scoped-cabinet-a"},
        ),
    )
    cabinet_b = apply_pending(
        client,
        client.post(
            "/api/spaces",
            json={"parent_id": room["id"], "space_type": "cabinet", "name": "Cabinet B"},
            headers={"X-Idempotency-Key": "auth01-scoped-cabinet-b"},
        ),
    )

    switched = client.post("/api/session/context/switch", json={"space_id": cabinet_a["id"]})
    assert switched.status_code == 200
    assert switched.json()["request_context"]["scope_type"] == "object"
    assert switched.json()["request_context"]["owning_room_id"] == room["id"]

    tree = client.get("/api/spaces/tree").json()["spaces"]
    assert [node["id"] for node in tree] == [cabinet_a["id"]]
    assert client.get(f"/api/spaces/{cabinet_b['id']}").status_code == 404

    local_document_response = client.post(
        "/api/spaces",
        json={"parent_id": cabinet_a["id"], "space_type": "document", "name": "Local document"},
        headers={"X-Idempotency-Key": "auth01-local-document"},
    )
    local_document = apply_pending(client, local_document_response)
    assert local_document["parent_id"] == cabinet_a["id"]

    room_level_sibling = client.post(
        "/api/spaces",
        json={"parent_id": room["id"], "space_type": "cabinet", "name": "outside object scope"},
        headers={"X-Idempotency-Key": "auth01-object-sibling-denied"},
    )
    assert room_level_sibling.status_code == 403


def test_system_and_core_spaces_cannot_be_selected_as_room_context(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    bootstrap_root(client)
    for space_id in ("space-core-ai-area", "space-core-gpt-mainline", "space-public-core-memory"):
        response = client.post("/api/session/context/switch", json={"space_id": space_id})
        assert response.status_code == 403, (space_id, response.text)
        assert response.json()["error"]["code"] == "PTA-AUTH-SCOPE-0403"


def test_public_actor_fields_are_ignored_and_audit_uses_trusted_identity(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    bootstrap_root(client)

    room_response = client.post(
        "/api/spaces",
        json={
            "parent_id": "space-app-room-area",
            "space_type": "app_room",
            "name": "Trusted actor room",
            "actor_type": "core_ai",
            "actor_id": "spoofed-actor",
        },
        headers={"X-Idempotency-Key": "auth01-trusted-actor-room"},
    )
    room = apply_pending(client, room_response)
    assert room["name"] == "Trusted actor room"

    proposed = client.post(
        "/api/pending-changes",
        headers={"X-Idempotency-Key": "auth01-trusted-actor-pending"},
        json={
            "change_type": "auth01-test",
            "target_type": "settings",
            "operation": "settings.update",
            "actor_type": "system",
            "actor_id": "spoofed-system",
            "before": {"value": "old"},
            "proposed_after": {"value": "new"},
        },
    )
    assert proposed.status_code == 200, proposed.text
    pending = proposed.json()["pending_change"]
    assert pending["proposed_by_actor_type"] == "user"
    assert pending["proposed_by_actor_id"] == "local-user"

    confirmed = client.post(
        f"/api/pending-changes/{pending['id']}/confirm",
        json={"actor_type": "core_ai", "actor_id": "spoofed-confirm"},
    )
    assert confirmed.status_code == 200, confirmed.text
    confirmation = confirmed.json()["confirmation"]
    assert confirmation["actor_type"] == "user"
    assert confirmation["actor_id"] == "local-user"

    connection = connect_sqlite(settings.database_path)
    try:
        row = connection.execute(
            "SELECT actor_type, actor_id, metadata_json FROM logs WHERE action_type = 'space.create' ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
    finally:
        close_quietly(connection)
    assert row is not None
    assert row["actor_type"] == "user"
    assert row["actor_id"] == "local-user"
    assert "formal_write_gateway" in row["metadata_json"]
    assert "spoofed-actor" not in row["metadata_json"]


def test_test_environment_uses_deterministic_trusted_context_without_browser_cookie(tmp_path: Path) -> None:
    _, client = make_client(tmp_path, app_env="test")
    response = client.get("/api/session/context")
    assert response.status_code == 200
    context = response.json()["request_context"]
    assert context["actor_id"] == "test-local-user"
    assert context["scope_type"] == "root_chat"
