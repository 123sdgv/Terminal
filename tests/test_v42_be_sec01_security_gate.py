from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.private_notebook_service import PrivateNotebookService
from private_ai_terminal.services.space_service import SpaceService


def upgrade(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return settings


def create_core_model(settings: Settings, core: str = "gpt") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=f"{core}-fake",
        user_display_name=f"{core} fake",
        system_identity_type="core_ai",
        core_ai_binding=core,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def test_ctx_public_receipt_never_exposes_private_notebook_body(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core_model(settings)
    sentinel = "NOTEBOOK_CTX_SENTINEL_V42_SEC01"
    service = PrivateNotebookService(settings)
    notebook = service.list_notebooks(actor_type="core_ai", model_instance_id=str(model["id"]))["private_notebooks"][0]
    page = service.create_page(
        notebook_id=str(notebook["id"]),
        title="security page",
        summary=sentinel,
        actor_type="core_ai",
        model_instance_id=str(model["id"]),
    )["page"]
    service.create_block(
        page_id=str(page["id"]),
        content=sentinel,
        actor_type="core_ai",
        model_instance_id=str(model["id"]),
    )
    room = SpaceService(settings).create_space(
        parent_id="space-app-room-area",
        space_type="app_room",
        name="V42 security room",
        default_memory_mode=3,
    )
    conversation = ConversationService(settings).create_conversation(space_id=str(room["id"]), title="V42 security")
    ConversationService(settings).add_message(conversation_id=str(conversation["id"]), role="user", content="security page")
    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="v42-sec01-ctx",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "private_notebook"),
            required_sources=("system_identity", "messages"),
            metadata={"memory_mode": 3, "private_notebook_query": "security page"},
        )
    )
    assert sentinel in json.dumps(result.messages_for_provider, ensure_ascii=False)

    client = TestClient(create_app(settings))
    response = client.get(f"/api/context-build-records/{result.record_id}")
    assert response.status_code == 200
    body_text = json.dumps(response.json(), ensure_ascii=False)
    assert sentinel not in body_text
    record = response.json()["context_build_record"]
    notebook_items = [item for item in record["items"] if item["source_type"] == "private_notebook"]
    assert notebook_items
    assert notebook_items[0]["content_redacted"] is True
    assert "content_snapshot" not in notebook_items[0]
    assert "snapshot" not in record
    assert "resolved_context" not in record

    connection = connect_sqlite(settings.database_path)
    try:
        raw = connection.execute(
            "SELECT content_snapshot FROM context_build_record_items WHERE context_build_record_id = ? AND source_type = 'private_notebook'",
            (result.record_id,),
        ).fetchone()[0]
    finally:
        close_quietly(connection)
    assert sentinel in raw


def test_all_public_notebook_http_routes_are_locked(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core_model(settings)
    service = PrivateNotebookService(settings)
    notebook = service.list_notebooks(actor_type="core_ai", model_instance_id=str(model["id"]))["private_notebooks"][0]
    page = service.list_pages(notebook_id=str(notebook["id"]), actor_type="core_ai", model_instance_id=str(model["id"]))["pages"][0]
    client = TestClient(create_app(settings))

    calls = [
        ("get", "/api/private-notebooks", None),
        ("get", f"/api/private-notebooks/{notebook['id']}", None),
        ("get", f"/api/private-notebooks/{notebook['id']}/pages", None),
        ("get", f"/api/private-notebooks/pages/{page['id']}", None),
        ("post", "/api/private-notebooks/context-snippets", {"model_instance_id": model["id"]}),
        ("post", f"/api/private-notebooks/{notebook['id']}/pages", {"title": "blocked"}),
        ("post", f"/api/private-notebooks/pages/{page['id']}/promote-to-public-core", {}),
    ]
    for method, path, payload in calls:
        response = getattr(client, method)(path, json=payload) if payload is not None else getattr(client, method)(path)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["error"]["code"] == "PTA-NOTEBOOK-ACCESS-0403"
