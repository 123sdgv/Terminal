from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.audit_log_service import AuditLogService
from private_ai_terminal.services.database_service import DatabaseService

LATEST = "20260801_0039_v42_worldbook_contracts"


def make_client(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        debug=False,
        local_session_secret="reflect01-" + "local-session-material-0001",
    )
    DatabaseService(settings).upgrade()
    return settings, TestClient(create_app(settings))


def candidate_payload() -> dict:
    return {
        "title": "PowerShell Unicode path lesson",
        "lesson": "Use a shell-safe wrapper for scripts that touch non-ASCII paths.",
        "symptom": "Test-Path reports a real path as missing; token sk-12345678 appeared in the log.",
        "root_cause": "Windows PowerShell 5.1 decoded a non-BOM script with the wrong code page.",
        "correction": "Use an ASCII-only wrapper or save the script with a UTF-8 BOM.",
        "prevention": "Before delivery, scan PowerShell source for non-ASCII text and verify encoding.",
        "scope": {
            "device_id": "windows-main",
            "os_family": "windows",
            "shell_family": "windows_powershell",
            "project_id": "private-ai-terminal",
            "tool_name": "powershell",
            "path_globs": ["*.ps1", "**/*.ps1"],
        },
        "triggers": [
            {"kind": "literal", "field": "error", "value": "Test-Path"},
            {"kind": "regex", "field": "path", "value": r"\.ps1$"},
        ],
        "source_signal": "validation_failure",
        "confidence": 0.95,
        "weight": 7,
        "evidence": {"api_key": "short-secret", "exit_code": 1},
    }


def capture(client: TestClient, payload: dict | None = None) -> dict:
    response = client.post("/api/reflections/candidates", json=payload or candidate_payload())
    assert response.status_code == 200, response.text
    return response.json()


def confirm_and_apply(client: TestClient, response) -> dict:
    assert response.status_code == 200, response.text
    pending = response.json()["pending_change"]
    confirmed = client.post(f"/api/pending-changes/{pending['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending['id']}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]["reflection_lesson"]


def match_payload(*, device_id: str = "windows-main", shell_family: str = "windows_powershell") -> dict:
    return {
        "context": {
            "device_id": device_id,
            "os_family": "windows",
            "shell_family": shell_family,
            "project_id": "private-ai-terminal",
            "tool_name": "powershell",
            "path": "scripts/Run Audit.ps1",
        },
        "signals": {
            "error": "Test-Path cannot bind LiteralPath because it is null.",
            "path": "scripts/Run Audit.ps1",
            "tool": "powershell",
        },
        "limit": 5,
    }


def test_reflect01_reuses_sealed_memory_schema_and_registers_routes(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/reflections/candidates" in paths
    assert "/api/reflections/match" in paths

    connection = connect_sqlite(settings.database_path)
    try:
        tables = {
            row["name"]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    finally:
        close_quietly(connection)
    assert "reflection_lessons" not in tables
    assert {"memory_cards", "memory_links", "memory_activation_logs"} <= tables


def test_capture_redacts_evidence_and_candidate_never_auto_surfaces(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    result = capture(client)
    lesson = result["reflection_lesson"]
    assert result["auto_approved"] is False
    assert result["deduplicated"] is False
    assert lesson["lifecycle_status"] == "candidate"
    assert lesson["card_status"] == "candidate"
    assert lesson["visibility"] == "core_ai_only"
    assert lesson["permission_grant"] is False
    assert "sk-12345678" not in lesson["symptom"]
    assert "[redacted]" in lesson["symptom"]
    assert lesson["evidence"][0]["metadata"]["evidence"]["api_key"] == "[redacted]"
    assert lesson["metadata"]["auto_approved"] is False

    matched = client.post("/api/reflections/match", json=match_payload())
    assert matched.status_code == 200, matched.text
    assert matched.json()["matches"] == []
    assert matched.json()["approved_only"] is True


def test_duplicate_capture_adds_evidence_but_does_not_auto_approve(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    first = capture(client)
    second = capture(client)
    assert second["deduplicated"] is True
    assert second["reflection_lesson"]["id"] == first["reflection_lesson"]["id"]
    assert second["reflection_lesson"]["evidence_count"] == 2
    assert second["reflection_lesson"]["lifecycle_status"] == "candidate"
    assert second["auto_approved"] is False


def test_approve_requires_pending_change_then_matches_exact_scope_and_trigger(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    lesson = capture(client)["reflection_lesson"]
    proposal = client.post(f"/api/reflections/lessons/{lesson['id']}/propose-approve")
    approved = confirm_and_apply(client, proposal)
    assert approved["lifecycle_status"] == "approved"
    assert approved["card_status"] == "active"
    assert approved["metadata"]["auto_approved"] is False
    assert approved["permission_grant"] is False

    matched = client.post("/api/reflections/match", json=match_payload())
    assert matched.status_code == 200, matched.text
    body = matched.json()
    assert body["matched_count"] == 1
    assert body["matches"][0]["lesson_id"] == lesson["id"]
    assert body["matches"][0]["trigger_matches"]
    assert body["deterministic"] is True
    assert body["matching_rule"] == "all_scope_constraints_and_any_exact_trigger"

    wrong_device = client.post(
        "/api/reflections/match", json=match_payload(device_id="another-machine")
    )
    assert wrong_device.status_code == 200
    assert wrong_device.json()["matches"] == []

    wrong_shell = client.post(
        "/api/reflections/match", json=match_payload(shell_family="pwsh7")
    )
    assert wrong_shell.status_code == 200
    assert wrong_shell.json()["matches"] == []


def test_retire_is_pending_and_removes_future_matches(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    lesson = capture(client)["reflection_lesson"]
    approved = confirm_and_apply(
        client, client.post(f"/api/reflections/lessons/{lesson['id']}/propose-approve")
    )
    assert approved["lifecycle_status"] == "approved"

    retire = client.post(
        f"/api/reflections/lessons/{lesson['id']}/propose-retire",
        json={"reason": "The workstation was replaced."},
    )
    retired = confirm_and_apply(client, retire)
    assert retired["lifecycle_status"] == "retired"
    assert retired["card_status"] == "deprecated"
    assert retired["metadata"]["retired_reason"] == "The workstation was replaced."

    matched = client.post("/api/reflections/match", json=match_payload())
    assert matched.status_code == 200
    assert matched.json()["matches"] == []



def test_match_audit_redacts_secret_signals(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    lesson = capture(client)["reflection_lesson"]
    confirm_and_apply(
        client, client.post(f"/api/reflections/lessons/{lesson['id']}/propose-approve")
    )

    payload = match_payload()
    bearer_secret = "secret-token-" + "12345678abcdefgh"
    api_secret = "sk-" + "1234567890abcdefghij"
    payload["signals"]["error"] = (
        f"Test-Path failed with authorization Bearer {bearer_secret} "
        f"and api key {api_secret}."
    )
    response = client.post(
        "/api/reflections/match",
        json=payload,
        headers={"X-Request-ID": "reflect-redaction-audit"},
    )
    assert response.status_code == 200, response.text

    events = AuditLogService(settings).list_events(request_id="reflect-redaction-audit")
    assert len(events) == 1
    event_text = str(events[0])
    assert bearer_secret not in event_text
    assert api_secret not in event_text
    assert "[redacted]" in event_text


def test_retired_fingerprint_can_be_captured_as_new_candidate(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    first = capture(client)["reflection_lesson"]
    confirm_and_apply(
        client, client.post(f"/api/reflections/lessons/{first['id']}/propose-approve")
    )
    confirm_and_apply(
        client,
        client.post(
            f"/api/reflections/lessons/{first['id']}/propose-retire",
            json={"reason": "Superseded environment."},
        ),
    )

    second = capture(client)
    assert second["deduplicated"] is False
    assert second["reflection_lesson"]["id"] != first["id"]
    assert second["reflection_lesson"]["lifecycle_status"] == "candidate"


def test_invalid_scope_regex_and_extra_api_fields_fail_closed(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    invalid_scope = candidate_payload()
    invalid_scope["scope"] = {}
    response = client.post("/api/reflections/candidates", json=invalid_scope)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PTA-REFLECT-SCOPE-1005"

    invalid_regex = candidate_payload()
    invalid_regex["triggers"] = [
        {"kind": "regex", "field": "error", "value": "("},
    ]
    response = client.post("/api/reflections/candidates", json=invalid_regex)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PTA-REFLECT-TRIGGER-1006"

    extra = candidate_payload()
    extra["unexpected"] = True
    response = client.post("/api/reflections/candidates", json=extra)
    assert response.status_code == 422


def test_global_scope_is_explicit_and_cannot_mix_with_narrow_scope(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    payload = candidate_payload()
    payload["scope"] = {"global": True}
    global_lesson = capture(client, payload)["reflection_lesson"]
    assert global_lesson["scope"] == {"global": True}

    mixed = candidate_payload()
    mixed["scope"] = {"global": True, "os_family": "windows"}
    response = client.post("/api/reflections/candidates", json=mixed)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PTA-REFLECT-SCOPE-1006"
