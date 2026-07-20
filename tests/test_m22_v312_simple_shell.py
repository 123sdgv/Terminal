from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.database_service import DatabaseService

ROOT = Path(__file__).resolve().parents[1]


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def test_m22_static_shell_exposes_v312_simple_entries() -> None:
    html = (ROOT / "src/private_ai_terminal/web/static/index.html").read_text(encoding="utf-8")
    css = (ROOT / "src/private_ai_terminal/web/static/styles.css").read_text(encoding="utf-8")
    js = (ROOT / "src/private_ai_terminal/web/static/app.js").read_text(encoding="utf-8")

    for label in ["设置", "新聊天", "搜索", "聊天记录", "MCP", "Project"]:
        assert label in html
    for label in ["工具", "语音", "生图", "沙盒", "上传文件", "上传图片"]:
        assert label in html
    for marker in ["right-files", "right-sandbox", "right-changes", "canvas-toggle-button"]:
        assert marker in html

    assert ".primary-nav" in css
    assert ".tool-grid" in css
    assert ".canvas-panel.is-collapsed" in css
    assert "bindSimpleShellEvents" in js
    assert "enabledTools" in js
    assert "canvasOpen" in js


def test_m22_shell_bootstrap_keeps_m10_contract_and_adds_v312_flags(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    response = client.get("/api/shell/bootstrap")

    assert response.status_code == 200
    payload = response.json()
    assert payload["shell"]["module"] == "M10"
    assert payload["shell"]["v312_simple_shell"] == "implemented_in_m22"
    assert payload["shell"]["layout"] == "left-navigation center-chat right-canvas"
    assert payload["business_features"]["v312_simple_ui_shell"] == "implemented_in_m22"
    assert payload["business_features"]["v312_tool_grid_placeholder"] == "implemented_in_m22_no_provider_execution"
    assert payload["permission_status_summary"]["frontend_direct_database_access"] is False
    assert payload["permission_status_summary"]["frontend_policy_decision"] is False


def test_m22_health_exposes_simple_shell_without_claiming_full_tool_execution(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    response = client.get("/health")

    assert response.status_code == 200
    features = response.json()["business_features"]
    assert features["terminal_shell"] == "implemented_in_m10"
    assert features["v312_simple_ui_shell"] == "implemented_in_m22"
    assert features["v312_canvas_placeholder"] == "implemented_in_m22"
    assert features["v312_tool_grid_placeholder"] == "implemented_in_m22_no_provider_execution"
