from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal import __version__

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.database_service import DatabaseService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def test_health_reports_database_not_initialized_before_upgrade(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["service"]["version"] == __version__
    database = response.json()["components"]["database"]
    assert database["database_schema"] == "not_initialized"
    assert database["is_latest"] is False
    assert response.json()["business_features"]["chat"] == "data_model_implemented_in_m06_no_real_ai"


def test_health_reports_latest_database_after_upgrade(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    app = create_app(settings)
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    database = response.json()["components"]["database"]
    assert database["database_schema"] == "20260801_0039_v42_worldbook_contracts"
    assert database["is_latest"] is True
