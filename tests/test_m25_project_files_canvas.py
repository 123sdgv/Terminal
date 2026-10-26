from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-file-test",
        user_display_name="GPT File Test",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )



def propose_confirm_apply(client: TestClient, method: str, path: str, *, key: str, json: dict | None = None) -> dict:
    response = client.request(method, path, json=json, headers={"X-Idempotency-Key": key})
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]


def create_project_via_permission(client: TestClient, payload: dict, key: str) -> dict:
    return propose_confirm_apply(client, "POST", "/api/projects", key=key, json=payload)

def test_m25_project_file_and_canvas_crud(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    created = create_project_via_permission(
        client,
        {
            "name": "M25 Project",
            "description": "文件与 Canvas 后端测试",
            "tool_settings": {"sandbox": False, "file_library": True},
        },
        "m25-project-create-v1",
    )
    project = created["project"]
    assert project["tool_settings"]["file_library"] is True
    assert created["canvas_state"]["owner_type"] == "project"

    file_response = client.post(
        "/api/project-files",
        json={
            "project_id": project["id"],
            "display_name": "brief.pdf",
            "original_filename": "brief.pdf",
            "file_kind": "pdf",
            "mime_type": "application/pdf",
            "size_bytes": 1234,
            "content_summary": "一份 Project 文件归属说明。",
            "text_excerpt": "文件默认归当前 Project，没有 Project 时归当前聊天。",
            "context_enabled": False,
        },
    )
    assert file_response.status_code == 200
    project_file = file_response.json()["project_file"]
    assert project_file["context_enabled"] is False
    assert project_file["metadata"]["raw_binary_stored_in_db"] is False

    enabled = client.patch(f"/api/project-files/{project_file['id']}/context", json={"context_enabled": True})
    assert enabled.status_code == 200
    assert enabled.json()["project_file"]["context_enabled"] is True

    tab = client.post(
        "/api/canvas/tabs",
        json={
            "owner_type": "project",
            "owner_id": project["id"],
            "tab_key": "files",
            "title": "Files",
            "tab_kind": "file_preview",
            "source_type": "project_file",
            "source_id": project_file["id"],
            "content_snapshot": "文件预览摘要",
            "is_pinned": True,
        },
    )
    assert tab.status_code == 200
    assert tab.json()["canvas_tab"]["is_pinned"] is True

    canvas = client.get("/api/canvas", params={"owner_type": "project", "owner_id": project["id"]})
    assert canvas.status_code == 200
    assert canvas.json()["canvas_state"]["active_tab_key"] == "files"
    assert canvas.json()["canvas_tabs"][0]["tab_key"] in {"project-home", "files"}


def test_m25_context_builder_records_project_files_without_raw_binary(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="project file context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="读取 Project 文件摘要。")
    client = TestClient(create_app(settings))
    project = create_project_via_permission(client, {"name": "CTX Project"}, "m25-project-ctx-v1")["project"]
    client.post(
        f"/api/projects/{project['id']}/conversation-links",
        json={"conversation_id": conversation["id"]},
    )
    project_file = client.post(
        "/api/project-files",
        json={
            "project_id": project["id"],
            "conversation_id": conversation["id"],
            "display_name": "plan.md",
            "file_kind": "document",
            "content_summary": "Project 文件摘要只通过 Context Builder 进入上下文。",
            "text_excerpt": "raw binary was not sent",
            "context_enabled": True,
        },
    ).json()["project_file"]

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m25-context",
            conversation_id=conversation["id"],
            branch_id=None,
            trigger_message_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "project_files"),
            required_sources=("system_identity", "messages"),
            metadata={"project_id": project["id"], "project_file_ids": [project_file["id"]]},
        )
    )

    included_text = "\n".join(item["content_snapshot"] for item in result.items_included)
    assert "Project file: plan.md" in included_text
    assert "raw binary was not sent" in included_text
    assert result.context_badge_summary["project_file_count"] == 1
    assert result.context_badge_summary["project_files_used"] is True

    record = client.get(f"/api/context-build-records/{result.record_id}").json()["context_build_record"]
    file_items = [item for item in record["items"] if item["source_type"] == "project_files"]
    assert file_items[0]["source_id"] == project_file["id"]
    assert file_items[0]["metadata"]["raw_binary_sent"] is False


def test_m25_project_links_update_and_archive_for_v15_frontend(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    first = create_project_via_permission(client, {"name": "First", "description": "old prompt"}, "m25-project-first-v1")["project"]
    second = create_project_via_permission(client, {"name": "Second"}, "m25-project-second-v1")["project"]
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="linked chat")

    linked = client.post(f"/api/projects/{first['id']}/conversation-links", json={"conversation_id": conversation["id"]})
    assert linked.status_code == 200

    listed = client.get(f"/api/projects/{first['id']}/conversation-links")
    assert listed.status_code == 200
    assert listed.json()["conversations"][0]["conversation"]["title"] == "linked chat"

    moved = client.post(f"/api/projects/{second['id']}/conversation-links", json={"conversation_id": conversation["id"]})
    assert moved.status_code == 200
    assert moved.json()["link"]["project_id"] == second["id"]
    assert client.get(f"/api/projects/{first['id']}/conversation-links").json()["conversations"] == []
    assert client.get(f"/api/projects/{second['id']}/conversation-links").json()["conversations"][0]["link"]["project_id"] == second["id"]

    renamed = propose_confirm_apply(
        client, "PATCH", f"/api/projects/{second['id']}", key="m25-project-rename-v1",
        json={"name": "Second Renamed", "description": "new prompt"},
    )["project"]
    assert renamed["name"] == "Second Renamed"
    assert renamed["description"] == "new prompt"

    archived = propose_confirm_apply(
        client, "DELETE", f"/api/projects/{second['id']}", key="m25-project-archive-v1", json=None,
    )["project"]
    assert archived["status"] == "deleted_soft"


def test_m25_shell_and_health_expose_project_file_canvas_status(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    shell = client.get("/api/shell/bootstrap").json()
    assert shell["shell"]["v312_project_file_canvas"] == "implemented_in_m25"
    assert shell["permission_status_summary"]["project_files_enter_context_automatically"] is False
    assert shell["permission_status_summary"]["canvas_executes_code"] is False
    assert shell["business_features"]["v312_project_file_context_source"] == "implemented_in_m25_project_files"

    health = client.get("/health").json()
    assert health["business_features"]["v312_projects"] == "implemented_in_m25"
    assert health["business_features"]["v312_project_files"] == "implemented_in_m25_registry_no_binary_storage"
    assert health["business_features"]["v312_canvas_state"] == "implemented_in_m25_right_drawer_state"


def test_m25_static_shell_contains_files_panel_markers() -> None:
    root = Path(__file__).resolve().parents[1]
    html = (root / "src/private_ai_terminal/web/static/index.html").read_text(encoding="utf-8")
    js = (root / "src/private_ai_terminal/web/static/app.js").read_text(encoding="utf-8")

    for marker in ["project-count", "project-file-count", "canvas-state-count", "canvas-tab-count", "project-file-list"]:
        assert marker in html
    assert "renderProjectFilesPanel" in js
    assert "/api/project-workspace/overview" in (root / "src/private_ai_terminal/api/project_workspace.py").read_text(encoding="utf-8")
