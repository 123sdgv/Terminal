from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings, load_settings
from private_ai_terminal.domain.errors import AppError


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def test_health_is_structured_and_starts_without_optional_ai_keys(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"]["environment"] == "test"
    assert payload["components"]["configuration"]["optional_ai_keys_configured"] is False
    assert payload["components"]["database"]["database_schema"] == "not_initialized"
    assert payload["business_features"]["model_invocation"] == "provider_gateway_implemented_in_m05"
    assert payload["request_id"] == response.headers["x-request-id"]


def test_request_id_is_generated_and_client_value_is_preserved(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    generated = client.get("/health")
    provided = client.get("/health", headers={"X-Request-ID": "local-test-123"})

    assert generated.headers["x-request-id"]
    assert generated.json()["request_id"] == generated.headers["x-request-id"]
    assert provided.headers["x-request-id"] == "local-test-123"
    assert provided.json()["request_id"] == "local-test-123"


def test_static_index_page_is_available(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "M06" in response.text
    assert "data-frontend-version=\"rewrite-stage2\"" in response.text
    assert "/static/app.js" in response.text


def test_404_uses_uniform_error_shape(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    response = client.get("/missing", headers={"X-Request-ID": "rid-404"})

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "PTA-HTTP-0404",
            "message": "Not Found",
            "request_id": "rid-404",
        }
    }
    assert response.headers["x-request-id"] == "rid-404"


def test_app_error_uses_uniform_error_shape(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))

    @app.get("/test/app-error")
    def app_error() -> None:
        raise AppError(
            code="PTA-CONFIG-0001",
            public_message="Safe configuration error.",
            status_code=400,
        )

    client = TestClient(app)
    response = client.get("/test/app-error", headers={"X-Request-ID": "rid-app"})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PTA-CONFIG-0001"
    assert response.json()["error"]["message"] == "Safe configuration error."
    assert response.json()["error"]["request_id"] == "rid-app"


def test_validation_error_hides_raw_validation_details(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))

    @app.get("/test/items/{item_id}")
    def read_item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    client = TestClient(app)
    response = client.get("/test/items/not-an-int", headers={"X-Request-ID": "rid-422"})

    assert response.status_code == 422
    payload = response.json()
    assert payload["error"]["code"] == "PTA-VALIDATION-0422"
    assert payload["error"]["request_id"] == "rid-422"
    assert payload["error"]["details"] == {"field_errors": 1}
    assert "not-an-int" not in response.text


def test_unexpected_error_does_not_leak_secret_or_path(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))

    @app.get("/test/boom")
    def boom() -> None:
        raise RuntimeError("Bearer abcdefghi leaked at /mnt/data/private-file")

    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/test/boom", headers={"X-Request-ID": "rid-500"})

    assert response.status_code == 500
    body = response.text
    assert "PTA-INTERNAL-0500" in body
    assert "rid-500" in body
    assert "Bearer abcdefghi" not in body
    assert "/mnt/data" not in body
    assert "Internal server error." in body


def test_environment_loading_can_be_changed_by_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PTA_APP_ENV", "production")
    monkeypatch.setenv("PTA_DEBUG", "false")
    monkeypatch.setenv("PTA_DATA_DIR", str(tmp_path))
    load_settings.cache_clear()

    settings = load_settings()

    assert settings.app_env == "production"
    assert settings.debug is False
    assert settings.data_dir == tmp_path
    assert settings.optional_ai_keys_configured is False
    load_settings.cache_clear()
