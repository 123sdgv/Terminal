from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.domain.errors import AppError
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
        upstream_model_id="gpt-media-test",
        user_display_name="GPT Media Test",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )



def create_project_via_permission(client: TestClient, payload: dict, key: str) -> dict:
    proposed = client.post("/api/projects", json=payload, headers={"X-Idempotency-Key": key})
    assert proposed.status_code == 200, proposed.text
    pending_id = proposed.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]["project"]

def test_m28_media_asset_task_confirm_canvas_and_output_asset(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    project = create_project_via_permission(client, {"name": "Media Project", "tool_settings": {"image_generation": True, "voice": True}}, "m28-project-v1")

    proposed = client.post(
        "/api/media-configs",
        json={
            "project_id": project["id"],
            "tool_kind": "ocr",
            "name": "Manual OCR Placeholder",
            "provider_name": "manual",
            "api_base_url": "",
        },
        headers={"X-Idempotency-Key": "m28-media-config-v1"},
    )
    assert proposed.status_code == 200, proposed.text
    pending_id = proposed.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    config = applied.json()["pending_change"]["apply_result"]["media_tool_config"]
    assert config["metadata"]["secret_values_stored"] is False

    asset_response = client.post(
        "/api/media-assets",
        json={
            "project_id": project["id"],
            "asset_kind": "image",
            "display_name": "leaf.png",
            "original_filename": "leaf.png",
            "mime_type": "image/png",
            "size_bytes": 128,
            "content_summary": "A registered image asset for later understanding.",
        },
    )
    assert asset_response.status_code == 200
    asset = asset_response.json()["media_asset"]
    assert asset["metadata"]["raw_binary_stored_in_db"] is False

    task_response = client.post(
        "/api/media-tasks",
        json={
            "project_id": project["id"],
            "provider_config_id": config["id"],
            "input_asset_id": asset["id"],
            "task_kind": "ocr",
            "prompt_text": "Read visible labels.",
            "result_text": "OCR result: leaf area label.",
        },
    )
    assert task_response.status_code == 200
    task = task_response.json()["media_task"]
    assert task["status"] == "pending_confirmation"
    assert task["requires_confirmation"] is True
    assert task["confirmed_by_user"] is False

    confirmed = client.post(f"/api/media-tasks/{task['id']}/confirm", json={"create_output_asset": True})
    assert confirmed.status_code == 200
    confirmed_task = confirmed.json()["media_task"]
    assert confirmed_task["status"] == "succeeded"
    assert confirmed_task["confirmed_by_user"] is True
    assert confirmed.json()["output_asset"]["asset_kind"] == "ocr_text"
    assert confirmed.json()["output_asset"]["metadata"]["raw_binary_stored_in_db"] is False

    canvas = client.get("/api/canvas", params={"owner_type": "project", "owner_id": project["id"]}).json()
    assert canvas["canvas_state"]["active_tab_key"].startswith("media-")
    assert any(tab["source_type"] == "media_task" for tab in canvas["canvas_tabs"])


def test_m28_context_builder_records_confirmed_media_task_output_only(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="media context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="读取媒体结果。")
    client = TestClient(create_app(settings))
    task = client.post(
        "/api/media-tasks",
        json={
            "conversation_id": conversation["id"],
            "task_kind": "speech_to_text",
            "prompt_text": "Transcribe audio metadata only.",
            "result_text": "Transcript: hello media context.",
        },
    ).json()["media_task"]

    before = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m28-before",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "media_assets"),
            required_sources=("system_identity", "messages"),
            metadata={"media_task_ids": [task["id"]]},
        )
    )
    assert before.context_badge_summary["media_asset_count"] == 0

    client.post(f"/api/media-tasks/{task['id']}/confirm", json={"create_output_asset": True})
    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m28-after",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "media_assets"),
            required_sources=("system_identity", "messages"),
            metadata={"media_task_ids": [task["id"]]},
        )
    )
    included_text = "\n".join(item["content_snapshot"] for item in result.items_included)
    assert "Media asset: Speech To Text result" in included_text
    assert "Transcript: hello media context." in included_text
    assert result.context_badge_summary["media_asset_count"] == 1
    assert result.context_badge_summary["media_assets_used"] is True

    record = client.get(f"/api/context-build-records/{result.record_id}").json()["context_build_record"]
    media_items = [item for item in record["items"] if item["source_type"] == "media_assets"]
    assert media_items[0]["metadata"]["raw_binary_sent"] is False


def test_m28_context_builder_can_include_context_enabled_media_asset(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="asset context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="读取图片摘要。")
    client = TestClient(create_app(settings))
    asset = client.post(
        "/api/media-assets",
        json={
            "conversation_id": conversation["id"],
            "asset_kind": "image",
            "display_name": "diagram.png",
            "content_summary": "Diagram shows the Project-Canvas relationship.",
            "context_enabled": True,
        },
    ).json()["media_asset"]

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m28-asset-context",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "media_assets"),
            required_sources=("system_identity", "messages"),
            metadata={"media_asset_ids": [asset["id"]]},
        )
    )
    included_text = "\n".join(item["content_snapshot"] for item in result.items_included)
    assert "Media asset: diagram.png" in included_text
    assert "raw image/audio binary was not sent" in included_text


def test_m28_external_model_needs_explicit_media_assets_tool_grant(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="media external")
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="tool-media-model",
        user_display_name="Tool Media Model",
        system_identity_type="tool_model",
        core_ai_binding=None,
        runtime_role="tool_helper",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
        allowed_tools=[],
    )
    with pytest.raises(AppError) as exc_info:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m28-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=str(model["id"]),
                requested_sources=("system_identity", "messages", "media_assets"),
                required_sources=("system_identity", "messages"),
            )
        )
    assert exc_info.value.code == "PTA-CONTEXT-0403"


def test_m28_shell_and_health_expose_media_status(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    shell = client.get("/api/shell/bootstrap").json()
    assert shell["shell"]["v312_media_voice"] == "implemented_in_media01"
    assert shell["permission_status_summary"]["media_requires_confirmation"] is True
    assert shell["permission_status_summary"]["media_raw_binary_stored_in_database"] is False
    assert shell["business_features"]["v312_media_context_source"] == "implemented_in_media01_explicit_task_and_unified_receipt_grant"

    health = client.get("/health").json()
    assert health["business_features"]["v312_media_tasks"] == "implemented_in_media01_trusted_provider_plus_legacy_registry"
    assert health["business_features"]["v312_media_context_source"] == "implemented_in_media01_explicit_task_and_unified_receipt_grant"


def test_m28_static_shell_contains_media_panel_markers() -> None:
    root = Path(__file__).resolve().parents[1]
    html = (root / "src/private_ai_terminal/web/static/index.html").read_text(encoding="utf-8")
    js = (root / "src/private_ai_terminal/web/static/app.js").read_text(encoding="utf-8")

    for marker in ["media-asset-count", "media-task-count", "media-config-count", "media-task-list"]:
        assert marker in html
    assert "renderMediaPanel" in js
    assert "/api/media-workspace/overview" in (root / "src/private_ai_terminal/api/media_workspace.py").read_text(encoding="utf-8")
