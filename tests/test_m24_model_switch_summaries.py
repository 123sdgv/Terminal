from __future__ import annotations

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


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings, core_ai_type: str, upstream: str) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name=f"{core_ai_type} core",
        system_identity_type="core_ai",
        core_ai_binding=core_ai_type,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def seed_switch_segment(settings: Settings) -> tuple[dict, dict, dict, dict]:
    gpt = create_core(settings, "gpt", "gpt-fake")
    claude = create_core(settings, "claude", "claude-fake")
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="switch")
    first = ConversationService(settings).add_message(
        conversation_id=conversation["id"],
        role="user",
        content="先和 GPT 讨论 Project 文件归属。",
        author_type="user",
    )
    ConversationService(settings).add_message(
        conversation_id=conversation["id"],
        role="assistant",
        content="GPT 建议文件默认归当前 Project，没有 Project 时归当前聊天。",
        parent_message_id=first["message"]["id"],
        author_type="core_ai",
        author_model_instance_id=str(gpt["id"]),
    )
    ConversationService(settings).add_message(
        conversation_id=conversation["id"],
        role="user",
        content="准备切到 Claude，让它接着做。",
        author_type="user",
    )
    return gpt, claude, conversation, first


def test_m24_prepare_edit_confirm_and_system_card(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    _, _, conversation, _ = seed_switch_segment(settings)
    client = TestClient(create_app(settings))

    candidate = client.post(
        "/api/model-switch-summaries/prepare",
        headers={"X-Request-ID": "m24-prepare"},
        json={
            "conversation_id": conversation["id"],
            "source_core_ai_type": "gpt",
            "target_core_ai_type": "claude",
            "limit": 20,
        },
    )

    assert candidate.status_code == 200
    slot = candidate.json()["summary_slot"]
    assert slot["status"] == "candidate"
    assert slot["confirmed_by_user"] is False
    assert slot["metadata"]["raw_cross_core_messages_sent"] is False
    assert "third-person summary" in slot["summary_text"]
    assert candidate.json()["selected_message_count"] >= 2

    edited = client.patch(
        f"/api/model-switch-summaries/{slot['id']}/summary-text",
        json={"summary_text": "用户与 GPT 讨论了 Project 文件归属；GPT 建议默认归当前 Project。"},
    )
    assert edited.status_code == 200
    assert edited.json()["summary_slot"]["metadata"]["updated_at"]

    confirmed = client.post(f"/api/model-switch-summaries/{slot['id']}/confirm", json={"create_system_card": True})
    assert confirmed.status_code == 200
    payload = confirmed.json()
    assert payload["summary_slot"]["status"] == "confirmed"
    assert payload["summary_slot"]["confirmed_by_user"] is True
    assert payload["system_card"]["message"]["role"] == "summary"

    listed = client.get("/api/model-switch-summaries", params={"target_core_ai_type": "claude", "status": "confirmed"})
    assert listed.status_code == 200
    assert listed.json()["summary_slots"][0]["id"] == slot["id"]


def test_m24_context_builder_uses_confirmed_summary_without_raw_cross_core_message(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    gpt, claude, conversation, _ = seed_switch_segment(settings)
    client = TestClient(create_app(settings))
    candidate = client.post(
        "/api/model-switch-summaries/prepare",
        json={
            "conversation_id": conversation["id"],
            "source_core_ai_type": "gpt",
            "target_core_ai_type": "claude",
        },
    ).json()["summary_slot"]
    client.post(f"/api/model-switch-summaries/{candidate['id']}/confirm", json={"create_system_card": False})

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m24-context",
            conversation_id=conversation["id"],
            branch_id=None,
            trigger_message_id=None,
            model_instance_id=str(claude["id"]),
            max_context_messages=20,
            requested_sources=("system_identity", "messages", "model_switch_summary"),
            required_sources=("system_identity", "messages"),
        )
    )

    included_text = "\n".join(item["content_snapshot"] for item in result.items_included)
    excluded_reasons = {item["excluded_reason"] for item in result.items_excluded}
    assert "Confirmed third-person model switch summary for claude" in included_text
    assert "GPT 建议文件默认归当前 Project" in included_text
    assert "other_core_ai_raw_message" in excluded_reasons
    assert result.context_badge_summary["model_switch_summary_count"] == 1
    assert result.context_badge_summary["model_switch_summary_used"] is True
    assert result.context_badge_summary["core_ai_binding"] == "claude"
    assert gpt["id"] != claude["id"]


def test_m24_external_models_cannot_request_model_switch_summary(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    _, _, conversation, _ = seed_switch_segment(settings)
    external = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="tool-fake",
        user_display_name="tool",
        system_identity_type="tool_model",
        runtime_role="tool_helper",
        owner_scope_type="tool_scoped",
    )

    response_code = None
    try:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m24-external-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                trigger_message_id=None,
                model_instance_id=str(external["id"]),
                requested_sources=("system_identity", "messages", "model_switch_summary"),
                required_sources=("system_identity", "messages", "model_switch_summary"),
            )
        )
    except Exception as exc:
        response_code = getattr(exc, "code", "")
    assert response_code == "PTA-CONTEXT-0403"

    connection = connect_sqlite(settings.database_path)
    try:
        record = connection.execute(
            "SELECT * FROM context_source_status_records WHERE source_type = 'model_switch_summary'"
        ).fetchone()
    finally:
        close_quietly(connection)
    assert record["status"] == "permission_denied"


def test_m24_shell_static_markers_and_health(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    shell = client.get("/api/shell/bootstrap").json()
    assert shell["shell"]["v312_model_switch_summary"] == "implemented_in_m24"
    assert shell["permission_status_summary"]["model_switch_summary_requires_user_confirmation"] is True
    assert shell["permission_status_summary"]["model_switch_raw_cross_core_messages_sent"] is False

    health = client.get("/health").json()
    assert health["business_features"]["v312_model_switch_summary"] == "implemented_in_m24_confirmed_third_person_only"
    assert health["business_features"]["v312_model_switch_raw_message_bridge"] == "blocked_in_m24"

    root = Path(__file__).resolve().parents[1]
    html = (root / "src/private_ai_terminal/web/static/index.html").read_text(encoding="utf-8")
    js = (root / "src/private_ai_terminal/web/static/app.js").read_text(encoding="utf-8")
    assert "right-switch" in html
    assert "model-switch-summary-list" in html
    assert "renderModelSwitchPanel" in js
