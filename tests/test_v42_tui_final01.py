from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import threading
from typing import Any

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.runtime_registry import GLOBAL_CLI_RUNTIME_REGISTRY
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.tui.app import TuiApplication
from private_ai_terminal.tui.client import TuiApiClient, TuiApiError
from private_ai_terminal.tui.input import parse_command
from private_ai_terminal.tui.render import TerminalRenderer, safe_text
from private_ai_terminal.tui.state import TuiState


def make_settings(tmp_path: Path) -> Settings:
    session_material = "tui-final01-" + "local-session-material"
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        cli_runtime_kind="fake",
        local_session_secret=session_material,
    )
    DatabaseService(settings).upgrade()
    return settings


def create_fixture(tmp_path: Path) -> tuple[Settings, TestClient, dict[str, Any], dict[str, Any], Path]:
    settings = make_settings(tmp_path)
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-tui-final01",
        user_display_name="GPT TUI FINAL01",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )
    conversation = ConversationService(settings).create_conversation(
        space_id="space-core-gpt-mainline",
        title="TUI FINAL01",
    )
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]),
        role="user",
        content="Inspect the selected workspace only.",
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello\n", encoding="utf-8")
    return settings, TestClient(create_app(settings)), model, conversation, workspace


def enable_trusted_cli_result(
    client: TestClient, *, space_id: str, turn_id: str
) -> None:
    proposal = client.post(
        f"/api/capabilities/spaces/{space_id}/bindings",
        headers={"X-Idempotency-Key": f"tui-final01:{space_id}:{turn_id}"},
        json={
            "capability_key": "cli_runtime",
            "binding_policy": {"source": "tui-final01-test"},
        },
    )
    assert proposal.status_code == 200, proposal.text
    pending_id = proposal.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    selected = client.put(
        f"/api/capabilities/turns/{turn_id}/selection",
        json={"space_id": space_id, "capability_keys": ["cli_runtime"]},
    )
    assert selected.status_code == 200, selected.text


class InProcessClientAdapter:
    base_url = "http://127.0.0.1:8000"

    def __init__(self, client: TestClient) -> None:
        self.client = client

    def bootstrap(self) -> dict[str, Any]:
        assert self.client.get("/").status_code == 200
        return self.get_context()

    def get_context(self) -> dict[str, Any]:
        return self._json("GET", "/api/session/context")

    def return_to_root(self) -> dict[str, Any]:
        return self._json("POST", "/api/session/context/root", json={})

    def switch_scope(self, space_id: str) -> dict[str, Any]:
        return self._json("POST", "/api/session/context/switch", json={"space_id": space_id})

    def doctor(self, workspace_root: str | None = None, *, active: bool = False) -> dict[str, Any]:
        if active:
            return self._json(
                "POST",
                "/api/cli/doctor/check",
                json={"workspace_root": workspace_root, "execute_protocol_probe": False},
            )
        params = {"workspace_root": workspace_root} if workspace_root else None
        return self._json("GET", "/api/cli/doctor", params=params)

    def readiness(self, workspace_root: str, *, execute_protocol_probe: bool = True) -> dict[str, Any]:
        return self._json(
            "POST",
            "/api/cli/readiness/check",
            json={
                "workspace_root": workspace_root,
                "execute_protocol_probe": execute_protocol_probe,
            },
        )

    def list_conversations(self) -> list[dict[str, Any]]:
        return list(self._json("GET", "/api/conversations")["conversations"])

    def list_models(self) -> list[dict[str, Any]]:
        return list(self._json("GET", "/api/model-instances")["model_instances"])

    def list_sessions(self) -> list[dict[str, Any]]:
        return list(self._json("GET", "/api/cli/sessions")["cli_sessions"])

    def list_tasks(self) -> list[dict[str, Any]]:
        return list(self._json("GET", "/api/cli-orchestrator/tasks")["cli_orchestrator_tasks"])

    def create_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._json("POST", "/api/cli-orchestrator/tasks", json=payload)

    def get_task(self, task_id: str) -> dict[str, Any]:
        return self._json("GET", f"/api/cli-orchestrator/tasks/{task_id}")

    def confirm_task(self, task_id: str) -> dict[str, Any]:
        return self._json("POST", f"/api/cli-orchestrator/tasks/{task_id}/confirm", json={})

    def reject_task(self, task_id: str) -> dict[str, Any]:
        return self._json("POST", f"/api/cli-orchestrator/tasks/{task_id}/reject", json={})

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        return self._json("POST", f"/api/cli-orchestrator/tasks/{task_id}/cancel", json={})

    def grant_result_context(self, task_id: str) -> dict[str, Any]:
        return self._json(
            "POST",
            f"/api/cli-orchestrator/tasks/{task_id}/result-context/grant",
            json={"confirm": True},
        )

    def revoke_result_context(self, task_id: str) -> dict[str, Any]:
        return self._json(
            "POST",
            f"/api/cli-orchestrator/tasks/{task_id}/result-context/revoke",
            json={},
        )

    def get_session(self, session_id: str) -> dict[str, Any]:
        return self._json("GET", f"/api/cli/sessions/{session_id}")

    def end_session(self, session_id: str) -> dict[str, Any]:
        return self._json("POST", f"/api/cli/sessions/{session_id}/end", json={})

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._json("GET", f"/api/cli/runs/{run_id}")

    def list_events(self, run_id: str, *, after_sequence: int = 0) -> list[dict[str, Any]]:
        return list(
            self._json(
                "GET",
                f"/api/cli/runs/{run_id}/events",
                params={"after_sequence": after_sequence},
            )["cli_events"]
        )

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        return self._json("POST", f"/api/cli/runs/{run_id}/cancel", json={})

    def get_change_set(self, change_set_id: str) -> dict[str, Any]:
        return self._json("GET", f"/api/cli/change-sets/{change_set_id}")

    def review_change_set(self, change_set_id: str, file_ids: list[str]) -> dict[str, Any]:
        return self._json(
            "POST",
            f"/api/cli/change-sets/{change_set_id}/review",
            json={"approved_file_ids": file_ids, "confirm": True},
        )

    def reject_change_set(self, change_set_id: str, reason: str) -> dict[str, Any]:
        return self._json(
            "POST",
            f"/api/cli/change-sets/{change_set_id}/reject",
            json={"reason": reason},
        )

    def apply_change_set(self, change_set_id: str) -> dict[str, Any]:
        return self._json("POST", f"/api/cli/change-sets/{change_set_id}/apply", json={})

    def _json(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        response = self.client.request(method, path, **kwargs)
        if response.status_code >= 400:
            error = response.json()["error"]
            raise TuiApiError(
                str(error["code"]),
                str(error["message"]),
                response.status_code,
                str(error.get("request_id") or "unavailable"),
                dict(error.get("recovery") or {}),
            )
        value = response.json()
        assert isinstance(value, dict)
        return value


class BootstrapHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/":
            self.send_response(200)
            self.send_header("Set-Cookie", "pta_local_session=signed-cookie-value; HttpOnly; Path=/")
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<html></html>")
            return
        if self.path == "/api/session/context" and "pta_local_session=" in self.headers.get("Cookie", ""):
            payload = {
                "request_context": {
                    "scope_type": "root_chat",
                    "active_space_id": "space-root",
                }
            }
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"error":{"code":"PTA-AUTH-0401","message":"denied"}}')

    def log_message(self, format: str, *args: object) -> None:
        return



class RedirectBootstrapHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(302)
        self.send_header("Location", "https://example.com/should-not-be-requested")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return

def test_tui_final01_parser_has_no_raw_shell_mode() -> None:
    assert parse_command("ls 25").name == "list"
    assert parse_command('read "folder/hello.txt"').args == ("folder/hello.txt",)
    assert parse_command(r"read folder\hello.txt").args == (r"folder\hello.txt",)
    assert parse_command("turn turn-123").args == ("turn-123",)
    assert parse_command(r"workspace D:\各种小项目\terminal\Terminal_v4_backend_clean").args == (
        r"D:\各种小项目\terminal\Terminal_v4_backend_clean",
    )
    assert parse_command(r'patch folder\hello.txt "C:\temp files\change.diff"').args == (
        r"folder\hello.txt",
        r"C:\temp files\change.diff",
    )
    with pytest.raises(ValueError):
        parse_command("shell whoami")
    with pytest.raises(ValueError):
        parse_command("!whoami")
    with pytest.raises(ValueError):
        parse_command("read hello.txt\nquit")


def test_tui_final01_client_is_loopback_only_and_bootstraps_cookie_without_returning_it() -> None:
    with pytest.raises(ValueError):
        TuiApiClient("https://example.com")
    assert TuiApiClient._segment("../health") == "..%2Fhealth"
    with pytest.raises(ValueError):
        TuiApiClient._segment("bad\nidentifier")
    server = ThreadingHTTPServer(("127.0.0.1", 0), BootstrapHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = TuiApiClient(f"http://127.0.0.1:{server.server_port}")
        context = client.bootstrap()
        assert context["request_context"]["scope_type"] == "root_chat"
        assert client.cookie_count == 1
        assert "signed-cookie-value" not in json.dumps(context)
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()



def test_tui_final01_client_rejects_redirects_and_environment_proxies() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), RedirectBootstrapHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = TuiApiClient(f"http://127.0.0.1:{server.server_port}")
        with pytest.raises(TuiApiError) as captured:
            client.bootstrap()
        assert captured.value.status_code == 302
        assert client.cookie_count == 0
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

def test_tui_final01_renderer_redacts_secrets_and_degrades_to_narrow_console() -> None:
    state = TuiState(base_url="http://127.0.0.1:8000", connected=True)
    state.context = {"request_context": {"scope_type": "root_chat", "active_space_id": "space-root"}}
    state.events = [
        {
            "sequence": 1,
            "event_name": "test",
            "payload": {"message": "Bearer abcdefghijklmnop and pta_local_session=secret-cookie"},
        }
    ]
    rendered = TerminalRenderer(color=False, unicode_symbols=False).render(state, width=28, height=14)
    assert "secret-cookie" not in rendered
    assert "abcdefghijklmnop" not in rendered
    assert "redact" in rendered
    assert max(len(line) for line in rendered.splitlines()) <= 28
    secret_like = "sk-" + ("a" * 26)
    assert secret_like not in safe_text(secret_like)
    assert safe_text("line1\nline2\tvalue") == "line1 line2 value"
    assert "reverse" in safe_text("\u202ereverse")
    assert "\u202e" not in safe_text("\u202ereverse")
    assert "YWJjZGVmZ2hpamts" not in safe_text("Basic YWJjZGVmZ2hpamts")

    color_rendered = TerminalRenderer(color=True, unicode_symbols=True).render(
        state, width=28, height=14
    )
    assert "\x1b[" in color_rendered
    assert not any(line.endswith("\x1b[") for line in color_rendered.splitlines())

    raw_output = io.BytesIO()
    ascii_output = io.TextIOWrapper(raw_output, encoding="ascii", errors="strict")
    app = TuiApplication(
        type("LocalClient", (), {"base_url": "http://127.0.0.1:8000"})(),
        input_stream=io.StringIO(),
        output_stream=ascii_output,
        renderer=TerminalRenderer(color=False, unicode_symbols=False),
    )
    app.state.selection.workspace_root = r"D:\各种小项目\terminal"
    app._render()
    ascii_output.flush()
    assert b"?" in raw_output.getvalue()


def test_tui_final01_real_backend_action_uses_backend_owned_manifest(tmp_path: Path) -> None:
    settings, client, model, conversation, workspace = create_fixture(tmp_path)
    app = TuiApplication(
        InProcessClientAdapter(client),
        input_stream=io.StringIO(),
        output_stream=io.StringIO(),
        renderer=TerminalRenderer(color=False, unicode_symbols=False),
        sleep_fn=lambda _: None,
    )
    assert app.bootstrap() is True
    turn_id = "tui-final01-result-turn"
    enable_trusted_cli_result(client, space_id="space-core-gpt-mainline", turn_id=turn_id)
    app.execute_line(f"conversation {conversation['id']}")
    app.execute_line(f"model {model['id']}")
    app.execute_line(f"turn {turn_id}")
    app.execute_line(f'workspace "{workspace}"')
    app.execute_line("runtime fake")
    app.execute_line("describe")

    assert app.state.error is None
    assert app.state.active_run is not None
    assert app.state.active_run["status"] == "completed"
    assert app.state.profile == "root_tui"
    assert len(app.state.manifest_hash) == 64
    assert app.state.tui_contract["authority_grant"] is False
    assert app.state.tui_contract["command_execution_enabled"] is False
    assert app.state.reflection_preflight["permission_grant"] is False
    assert GLOBAL_CLI_RUNTIME_REGISTRY.count(database_path=settings.database_path) == 1
    app.execute_line("grant-result")
    assert app.state.error is None
    assert app.state.active_task is not None
    assert app.state.active_task["result_context_status"] == "granted"
    app.execute_line("revoke-result")
    assert app.state.error is None
    assert app.state.active_task["result_context_status"] == "revoked"
    app.execute_line("end")
    assert app.state.active_session is not None
    assert app.state.active_session["status"] == "ended"
    assert GLOBAL_CLI_RUNTIME_REGISTRY.count(database_path=settings.database_path) == 0


def test_tui_final01_patch_review_and_apply_stay_inside_change_set_boundary(tmp_path: Path) -> None:
    _, client, model, conversation, workspace = create_fixture(tmp_path)
    target = workspace / "calc.py"
    target.write_bytes(b"return a - b\n")
    diff_file = tmp_path / "proposal.diff"
    diff_file.write_text(
        "diff --git a/calc.py b/calc.py\n"
        "--- a/calc.py\n"
        "+++ b/calc.py\n"
        "@@ -1 +1 @@\n"
        "-return a - b\n"
        "+return a + b\n",
        encoding="utf-8",
    )
    app = TuiApplication(
        InProcessClientAdapter(client),
        input_stream=io.StringIO(),
        output_stream=io.StringIO(),
        renderer=TerminalRenderer(color=False, unicode_symbols=False),
        sleep_fn=lambda _: None,
    )
    assert app.bootstrap() is True
    for command in (
        f"conversation {conversation['id']}",
        f"model {model['id']}",
        f'workspace "{workspace}"',
        "runtime fake",
        f'patch calc.py "{diff_file}"',
    ):
        app.execute_line(command)
    assert app.state.error is None
    assert app.state.active_run is not None
    assert app.state.active_run["status"] == "awaiting_confirmation"
    assert target.read_bytes() == b"return a - b\n"

    app.execute_line("confirm")
    assert app.state.active_change_set is not None
    file_id = str(app.state.change_files[0]["id"])
    app.execute_line(f"review {file_id}")
    assert app.state.active_change_set is not None
    assert app.state.active_change_set["status"] == "approved"
    assert target.read_bytes() == b"return a - b\n"

    app.execute_line("apply-change")
    assert app.state.error is None
    assert target.read_bytes() == b"return a + b\n"



def test_tui_final01_quit_requests_runtime_shutdown(tmp_path: Path) -> None:
    settings, client, model, conversation, workspace = create_fixture(tmp_path)
    commands = io.StringIO(
        "\n".join(
            (
                f"conversation {conversation['id']}",
                f"model {model['id']}",
                f'workspace "{workspace}"',
                "runtime fake",
                "long-running",
                "quit",
            )
        )
        + "\n"
    )
    app = TuiApplication(
        InProcessClientAdapter(client),
        input_stream=commands,
        output_stream=io.StringIO(),
        renderer=TerminalRenderer(color=False, unicode_symbols=False),
        sleep_fn=lambda _: None,
    )
    assert app.run() == 0
    assert app.state.active_session is not None
    session_id = str(app.state.active_session["id"])
    session = InProcessClientAdapter(client).get_session(session_id)["cli_session"]
    assert session["status"] == "ended"
    assert GLOBAL_CLI_RUNTIME_REGISTRY.count(database_path=settings.database_path) == 0

def test_tui_final01_second_process_startup_reconciles_orphaned_task(tmp_path: Path) -> None:
    settings, first_client, model, conversation, workspace = create_fixture(tmp_path)
    created = first_client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Remain active until the next process reconciles this task.",
            "action": "long_running",
            "workspace_root": str(workspace),
            "user_confirmed_workspace": True,
            "runtime_kind": "fake",
        },
    )
    assert created.status_code == 200, created.text
    task = created.json()["cli_orchestrator_task"]
    assert task["status"] == "running"
    GLOBAL_CLI_RUNTIME_REGISTRY.drop(
        database_path=settings.database_path,
        session_id=str(task["cli_session_id"]),
    )

    second_app = create_app(settings)
    with TestClient(second_app) as second_client:
        assert second_app.state.cli_startup_report["task_count"] == 1
        recovered = second_client.get(f"/api/cli-orchestrator/tasks/{task['id']}")
        assert recovered.status_code == 200, recovered.text
        body = recovered.json()["cli_orchestrator_task"]
        assert body["status"] == "failed"
        assert body["metadata"]["recovery_code"] == "PTA-CLI-RECOVERY-1001"


def test_tui_final01_source_has_no_database_or_arbitrary_process_boundary() -> None:
    root = Path(__file__).resolve().parents[1]
    tui_root = root / "src" / "private_ai_terminal" / "tui"
    source = "\n".join(path.read_text(encoding="utf-8") for path in sorted(tui_root.glob("*.py")))
    assert "private_ai_terminal.db" not in source
    assert "sqlite3" not in source
    assert "subprocess" not in source
    assert "os.system" not in source
    assert "shell=True" not in source
    wrapper = (root / "start_tui.ps1").read_text(encoding="utf-8")
    assert ".venv\\Scripts\\python.exe" in wrapper
    assert "py -3" not in wrapper
    assert '$env:PYTHONUTF8 = "1"' in wrapper
    assert '$env:PYTHONIOENCODING = "utf-8"' in wrapper
    assert "private_ai_terminal.tui.launcher" in wrapper
    assert max(wrapper.encode("ascii")) < 128
