from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.gui.launcher import build_parser, is_loopback_host
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/private_ai_terminal/web/static"


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        debug=False,
        cli_runtime_kind="fake",
    )
    DatabaseService(settings).upgrade()
    return settings


def make_client(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = make_settings(tmp_path)
    return settings, TestClient(create_app(settings))


def create_model(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gui-final-model",
        user_display_name="GUI Final Model",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def test_gui_final_entry_exposes_command_center_and_keeps_stage2_contract(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    response = client.get("/")
    soup = BeautifulSoup(response.text, "lxml")

    assert response.status_code == 200
    assert soup.select_one('[data-frontend-version="rewrite-stage2"]') is not None
    assert soup.select_one('[data-product-stage="gui-final01"]') is not None
    assert soup.select_one("#terminal-view") is not None
    assert soup.select_one('[data-action="open-terminal"]') is not None
    assert soup.select_one("#command-palette") is not None
    assert soup.find("script", {"src": "/static/app.js", "type": "module"}) is not None


def test_gui_final_uses_one_shared_frontend_network_boundary() -> None:
    api_js = (STATIC / "modules/api.js").read_text(encoding="utf-8")
    terminal_js = (STATIC / "modules/terminal.js").read_text(encoding="utf-8")
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")

    assert "fetch(" in api_js
    assert "fetch(" not in terminal_js
    assert "XMLHttpRequest" not in terminal_js
    assert "WebSocket(" not in terminal_js
    assert 'from "./api.js"' in terminal_js
    assert 'from "./modules/api.js"' in app_js
    for route in [
        "/api/cli/doctor",
        "/api/cli/readiness/check",
        "/api/cli-orchestrator/tasks",
        "/api/cli/change-sets/",
        "/api/session/context",
    ]:
        assert route in api_js


def test_gui_final_exposes_only_structured_cli_actions() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    terminal_js = (STATIC / "modules/terminal.js").read_text(encoding="utf-8")

    for action in ["describe", "list_workspace", "read_file", "propose_patch", "long_running"]:
        assert f'data-terminal-action-choice="{action}"' in html
        assert action in terminal_js
    assert 'data-terminal-action-choice="shell"' not in html
    assert "arbitrary_shell" not in terminal_js.lower()
    assert "user_confirmed_workspace: true" in terminal_js
    assert "authority_grant: false" in terminal_js


def test_gui_final_renders_permission_change_and_reflection_boundaries() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    terminal_js = (STATIC / "modules/terminal.js").read_text(encoding="utf-8")

    for marker in [
        'id="terminal-manifest-hash"',
        'id="terminal-reflection-summary"',
        'id="terminal-change-files"',
        'data-terminal-action="review-change"',
        'data-terminal-action="apply-change"',
        'id="terminal-result-context-status"',
    ]:
        assert marker in html
    assert "approved-only" in terminal_js
    assert "permission_grant" in terminal_js
    assert "content_forwarded_to_runtime" not in html
    assert "CLI 结果不会自动进入模型上下文" in html


def test_gui_final_has_accessible_theme_and_command_palette() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    assert 'aria-modal="true"' in html
    assert 'id="command-palette-input"' in html
    assert 'data-action="toggle-theme"' in html
    assert "Ctrl+K" in html
    assert "prefers-color-scheme: dark" in app_js
    assert ':root[data-theme="dark"]' in css
    assert "@media (max-width: 680px)" in css


def test_gui_package_import_has_no_launcher_side_effect() -> None:
    package = (ROOT / "src/private_ai_terminal/gui/__init__.py").read_text(encoding="utf-8")
    assert "from private_ai_terminal.gui.launcher import" not in package


def test_gui_launcher_is_loopback_only_and_has_no_reload_mode() -> None:
    assert is_loopback_host("127.0.0.1") is True
    assert is_loopback_host("::1") is True
    assert is_loopback_host("localhost") is True
    assert is_loopback_host("0.0.0.0") is False
    assert is_loopback_host("192.168.1.20") is False
    assert is_loopback_host("example.com") is False

    parser = build_parser("127.0.0.1", 8000)
    args = parser.parse_args(["--no-browser", "--port", "8012"])
    assert args.host == "127.0.0.1"
    assert args.port == 8012
    assert args.no_browser is True

    launcher = (ROOT / "src/private_ai_terminal/gui/launcher.py").read_text(encoding="utf-8")
    wrapper = (ROOT / "start_gui.ps1").read_text(encoding="utf-8")
    assert "reload=False" in launcher
    assert "webbrowser.open_new_tab" in launcher
    assert ".venv\\Scripts\\python.exe" in wrapper
    assert "py -3" not in wrapper


def test_gui_package_data_includes_nested_static_modules() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"web/static/modules/*.js"' in pyproject
    assert 'private-ai-gui = "private_ai_terminal.gui.launcher:main"' in pyproject
    assert 'private-ai-tui = "private_ai_terminal.tui.launcher:main"' in pyproject


def test_gui_bootstrap_issues_local_session_and_protected_context_is_available(tmp_path: Path) -> None:
    settings = Settings(
        app_env="production",
        data_dir=tmp_path / "data",
        debug=False,
        cli_runtime_kind="fake",
        local_session_secret="g" * 40,
    )
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))

    denied = client.get("/api/session/context")
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "PTA-AUTH-0401"

    root = client.get("/")
    assert root.status_code == 200
    assert client.cookies

    context = client.get("/api/session/context")
    assert context.status_code == 200
    payload = context.json()["request_context"]
    assert payload["auth_source"] == "local_session"
    assert payload["scope_type"] == "root_chat"
    assert "session_id" in payload


def test_gui_doctor_remains_non_authoritative(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)

    response = client.get("/api/cli/doctor")
    assert response.status_code == 200
    payload = response.json()["cli_doctor"]
    assert payload["authority_grant"] is False
    assert payload["formal_write_performed"] is False


def test_gui_structured_task_and_change_review_workflow(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    model = create_model(settings)
    conversation = ConversationService(settings).create_conversation(
        space_id="space-core-gpt-mainline",
        title="GUI final workflow",
    )
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]),
        role="user",
        content="Review a controlled workspace change.",
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "sample.txt"
    target.write_bytes(b"return a - b\n")

    created = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Propose a reviewed patch.",
            "action": "propose_patch",
            "workspace_root": str(workspace),
            "user_confirmed_workspace": True,
            "runtime_kind": "fake",
            "relative_path": "sample.txt",
            "unified_diff": "--- a/sample.txt\n+++ b/sample.txt\n@@ -1 +1 @@\n-before\n+after\n",
            "requested_sources": ["system_identity", "messages"],
            "required_sources": ["system_identity", "messages"],
            "context_metadata": {"frontend_surface": "gui-final01", "authority_grant": False},
        },
    )
    assert created.status_code == 200, created.text
    task = created.json()["cli_orchestrator_task"]
    assert task["status"] == "awaiting_confirmation"
    assert target.read_bytes() == b"return a - b\n"

    confirmed = client.post(f"/api/cli-orchestrator/tasks/{task['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    confirmed_task = confirmed.json()["cli_orchestrator_task"]
    assert confirmed_task["status"] == "completed"
    assert confirmed_task["change_set_id"]

    change = client.get(f"/api/cli/change-sets/{confirmed_task['change_set_id']}")
    assert change.status_code == 200
    file_ids = [item["id"] for item in change.json()["cli_change_files"]]
    assert file_ids
    assert target.read_bytes() == b"return a - b\n"

    reviewed = client.post(
        f"/api/cli/change-sets/{confirmed_task['change_set_id']}/review",
        json={"approved_file_ids": file_ids, "confirm": True},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["cli_change_set"]["status"] == "approved"

    applied = client.post(
        f"/api/cli/change-sets/{confirmed_task['change_set_id']}/apply",
        json={},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["cli_change_set"]["status"] == "applied"
    assert target.read_bytes() == b"return a + b\n"


def test_gui_static_layer_has_no_direct_storage_or_external_capability() -> None:
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in [
            STATIC / "app.js",
            STATIC / "modules/terminal.js",
            STATIC / "modules/state.js",
        ]
    ).lower()
    assert "sqlite" not in source
    assert "database_path" not in source
    assert "https://api." not in source
    assert "window.open(" not in source
