from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.database_service import DatabaseService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def confirm_and_apply(client: TestClient, response) -> dict:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    assert response.json()["pending_change"]["status"] == "awaiting_confirmation"
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]


def test_m23_migration_seeds_provider_group_and_model_role_slots(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    overview = client.get("/api/provider-role-registry/overview")

    assert overview.status_code == 200
    payload = overview.json()
    assert payload["m23_boundaries"]["role_assignment_changes_identity"] is False
    assert payload["m23_boundaries"]["role_assignment_grants_memory"] is False
    assert payload["provider_groups"][0]["name"] == "默认组"
    role_keys = {slot["role_key"] for slot in payload["model_role_slots"]}
    assert {
        "main_chat",
        "core_ai_gemini",
        "core_ai_gpt",
        "core_ai_claude",
        "core_ai_grok",
        "organizer",
        "search_compressor",
        "ocr",
        "image_understanding",
        "image_generation",
        "speech_to_text",
        "text_to_speech",
        "embedding",
        "code_assistant",
        "fallback",
    }.issubset(role_keys)


def test_m23_provider_config_and_model_cache_do_not_store_secret_values(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    group_id = client.get("/api/provider-groups").json()["provider_groups"][0]["id"]

    proposed = client.post(
        "/api/provider-configs",
        json={
            "provider_group_id": group_id,
            "name": "OpenRouter 主配置",
            "provider_name": "openrouter",
            "api_base_url": "https://openrouter.ai/api/v1",
            "api_path": "/chat/completions",
            "api_mode": "chat_completions",
            "supports_multiple_keys": True,
        },
        headers={"X-Idempotency-Key": "m23-provider-config-create"},
    )

    assert proposed.status_code == 200
    assert client.get("/api/provider-configs").json()["provider_configs"] == []
    provider_config = confirm_and_apply(client, proposed)["provider_config"]
    assert provider_config["enabled"] is True
    assert provider_config["supports_multiple_keys"] is True
    assert "secret" not in str(provider_config).lower()

    cache_proposal = client.patch(
        f"/api/provider-configs/{provider_config['id']}/model-cache",
        json={"models": [{"id": "gpt-test", "context_window": 128000}], "account_balance": {"status": "unknown"}},
        headers={"X-Idempotency-Key": "m23-provider-cache-v1"},
    )
    before_apply = client.get("/api/provider-configs").json()["provider_configs"][0]
    assert before_apply["model_list_cache"] == []
    cached_config = confirm_and_apply(client, cache_proposal)["provider_config"]
    assert cached_config["model_list_cache"] == [{"id": "gpt-test", "context_window": 128000}]
    assert cached_config["account_balance"] == {"status": "unknown"}


def test_m23_role_assignment_is_identity_safe_and_validates_core_binding(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    model_proposal = client.post(
        "/api/model-instances",
        json={
            "provider_name": "openrouter",
            "upstream_model_id": "openai/gpt-test",
            "user_display_name": "GPT Test",
            "system_identity_type": "core_ai",
            "core_ai_binding": "gpt",
            "runtime_role": "main_chat",
            "owner_scope_type": "global",
        },
        headers={"X-Idempotency-Key": "m23-model-create-v1"},
    )
    model_id = confirm_and_apply(client, model_proposal)["model_instance"]["id"]

    bad = client.post(
        "/api/model-role-assignments",
        json={"role_key": "core_ai_claude", "model_instance_id": model_id},
        headers={"X-Idempotency-Key": "m23-role-bad"},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "PTA-M23-ASSIGN-1006"

    good = client.post(
        "/api/model-role-assignments",
        json={"role_key": "core_ai_gpt", "model_instance_id": model_id, "metadata": {"reason": "m23 test"}},
        headers={"X-Idempotency-Key": "m23-role-good"},
    )
    assert client.get("/api/model-role-assignments").json()["model_role_assignments"] == []
    assignment = confirm_and_apply(client, good)["model_role_assignment"]
    assert assignment["role_key"] == "core_ai_gpt"
    assert assignment["scope_type"] == "global"
    assert assignment["model_instance_id"] == model_id

    capability = client.get(f"/api/model-instances/{model_id}/capabilities").json()["capability_result"]
    assert capability["capabilities"]["can_read_public_core_long_term_memory"] is True
    assert capability["capabilities"]["can_decide_permissions"] is False


def test_m23_shell_and_health_expose_provider_role_status(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    shell = client.get("/api/shell/bootstrap").json()
    assert shell["shell"]["v312_provider_role_settings"] == "implemented_in_m23"
    assert shell["business_features"]["v312_model_role_assignments"] == "implemented_in_m23_identity_safe"
    assert shell["permission_status_summary"]["model_role_assignment_grants_memory"] is False
    assert len(shell["model_role_slots"]) >= 15

    health = client.get("/health").json()
    assert health["business_features"]["v312_provider_configs"] == "implemented_in_m23_no_secret_storage"
    assert health["business_features"]["v312_model_role_slots"] == "implemented_in_m23"


def test_m23_static_shell_contains_provider_role_panel() -> None:
    root = Path(__file__).resolve().parents[1]
    html = (root / "src/private_ai_terminal/web/static/index.html").read_text(encoding="utf-8")
    js = (root / "src/private_ai_terminal/web/static/app.js").read_text(encoding="utf-8")

    for marker in ["right-models", "provider-group-count", "model-role-slot-count", "model-role-assignment-count"]:
        assert marker in html
    assert "renderModelRolePanel" in js
    assert "/api/provider-role-registry/overview" in (root / "src/private_ai_terminal/api/provider_roles.py").read_text(encoding="utf-8")
