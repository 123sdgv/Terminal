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


def test_shell_bootstrap_returns_backend_owned_terminal_data(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    response = client.get("/api/shell/bootstrap")

    assert response.status_code == 200
    payload = response.json()
    assert payload["shell"]["module"] == "M10"
    assert payload["shell"]["theme"] == "mono-minimal"
    assert payload["permission_status_summary"]["frontend_direct_database_access"] is False
    assert payload["permission_status_summary"]["frontend_policy_decision"] is False
    assert payload["permission_status_summary"]["context_badge_source"] == "context_build_records"
    assert {item["core_ai_type"] for item in payload["current_core_ai_models"]} == {"gemini", "gpt", "claude", "grok"}


def test_health_exposes_m10_business_features(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    response = client.get("/health")

    assert response.status_code == 200
    features = response.json()["business_features"]
    assert features["terminal_shell"] == "implemented_in_m10"
    assert features["unified_chat_ui"] == "implemented_in_m10"
    assert features["context_badge_ui"] == "implemented_in_m10"
    assert features["context_detail_modal"] == "implemented_in_m10_m14_bridge_detail"
