from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.database_service import DatabaseService

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/private_ai_terminal/web/static"


def make_client(tmp_path: Path) -> TestClient:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return TestClient(create_app(settings))


def test_stage2_has_one_formal_frontend_entry_and_no_round5_runtime_files(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    response = client.get("/")
    soup = BeautifulSoup(response.text, "lxml")

    assert response.status_code == 200
    assert soup.select_one('[data-frontend-version="rewrite-stage2"]') is not None
    assert soup.find("script", {"src": "/static/app.js", "type": "module"}) is not None
    assert client.get("/static/v4_frontend_backend_adapter.html").status_code == 404
    assert client.get("/static/backend_adapter_v15.js").status_code == 404
    assert not (STATIC / "v4_frontend_backend_adapter.html").exists()
    assert not (STATIC / "backend_adapter_v15.js").exists()


def test_stage2_keeps_requested_visual_entries_and_public_memory_add_button() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")

    for marker in [
        'data-action="open-bridge"',
        'data-action="open-notebook"',
        'data-action="open-canvas"',
        'data-action="open-settings"',
        'data-settings-tab="public-memory"',
        'data-settings-tab="backup"',
        'id="context-modal"',
        'id="bulk-panel"',
    ]:
        assert marker in html

    assert 'data-action="public-memory-add"' in js
    assert 'title="新增公共记忆"' in js
    assert "openNotebookDrawer" in js
    assert "openCanvasDrawer" in js
    assert "openBridgePanel" in js
    assert "renderMcpSettings" in js


def test_stage2_notebook_and_public_memory_backend_smoke(tmp_path: Path) -> None:
    client = make_client(tmp_path)

    notebooks = client.get("/api/private-notebooks")
    assert notebooks.status_code == 200
    assert {item["core_ai_type"] for item in notebooks.json()["private_notebooks"]} == {
        "gemini",
        "gpt",
        "claude",
        "grok",
    }

    created = client.post(
        "/api/public-memory/cards/candidates",
        json={
            "title": "Stage2 test memory",
            "summary": "Public memory add button backend smoke test",
            "content": "stage2",
            "tags": ["stage2"],
            "created_by_actor_type": "user",
        },
    )
    assert created.status_code == 200

    listed = client.get("/api/public-memory/cards")
    assert listed.status_code == 200
    assert any(item["title"] == "Stage2 test memory" for item in listed.json()["memory_cards"])
