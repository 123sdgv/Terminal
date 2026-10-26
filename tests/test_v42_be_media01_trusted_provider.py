from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.media.contracts import MediaProviderRequest, MediaProviderResponse
from private_ai_terminal.media.http_json import HttpJsonMediaProvider
from private_ai_terminal.media.registry import MediaProviderRegistry
from private_ai_terminal.providers.contracts import ProviderError
from private_ai_terminal.services.api_key_service import ApiKeyService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.media_service import MediaService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST = "20260801_0039_v42_worldbook_contracts"
SKILL01 = "20260801_0038_v42_skill_contracts"
MEDIA01 = "20260731_0037_v42_trusted_media_provider"
MCP01 = "20260731_0036_v42_trusted_mcp_runner"


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        cli_runtime_kind="fake",
        media_allow_insecure_local_http=True,
    )
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings, *, upstream: str = "media01-core") -> dict[str, Any]:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name="MEDIA01 Core",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def root_context() -> RequestContext:
    return RequestContext(
        actor_type="user",
        actor_id="test-local-user",
        session_id="media01-test-session",
        scope_type="root_chat",
        active_space_id="space-root",
        owning_room_id=None,
        can_manage_root=True,
        auth_source="test_fixture",
        issued_at=0,
        expires_at=2_147_483_647,
    )


def apply_pending(client: TestClient, response, *, result_key: str) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def mount_and_select(client: TestClient, *, turn_id: str) -> None:
    proposal = client.post(
        "/api/capabilities/spaces/space-root/bindings",
        headers={"X-Idempotency-Key": f"media01:media-assets:{turn_id}"},
        json={"capability_key": "media_assets", "binding_policy": {"source": "media01-test"}},
    )
    apply_pending(client, proposal, result_key="binding")
    selected = client.put(
        f"/api/capabilities/turns/{turn_id}/selection",
        json={"space_id": "space-root", "capability_keys": ["media_assets"]},
    )
    assert selected.status_code == 200, selected.text


class FakeMediaProvider:
    provider_name = "fake_media"

    def __init__(self, *, fail: bool = False, binary: bool = False) -> None:
        self.fail = fail
        self.binary = binary
        self.calls: list[dict[str, Any]] = []

    def execute(self, request: MediaProviderRequest, *, api_key: str) -> MediaProviderResponse:
        self.calls.append({"request": request, "api_key": api_key})
        if self.fail:
            raise ProviderError("PTA-MEDIA-PROVIDER-TEST", "Media Provider test failure.", retryable=True, status_code=502)
        if self.binary:
            return MediaProviderResponse(
                provider_name=self.provider_name,
                result_text="Generated media output.",
                output_bytes=b"generated-binary",
                output_mime_type="image/png",
                output_filename="generated.png",
                request_metadata={"raw_secret_stored": False},
                response_metadata={"raw_response_stored": False},
            )
        return MediaProviderResponse(
            provider_name=self.provider_name,
            result_text="Trusted OCR text from server-owned Provider.",
            result={"language": "en"},
            request_metadata={"raw_secret_stored": False},
            response_metadata={"raw_response_stored": False},
        )


def fake_registry(provider: FakeMediaProvider) -> MediaProviderRegistry:
    return MediaProviderRegistry({"fake_media": lambda endpoint, allow_insecure: provider})


def build_context(
    settings: Settings,
    *,
    conversation_id: str,
    model_id: str,
    turn_id: str,
    task_ids: list[str] | None,
) -> Any:
    metadata: dict[str, Any] = {}
    if task_ids is not None:
        metadata["media_task_ids"] = task_ids
    return ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id=f"media01-build:{turn_id}:{','.join(task_ids or [])}",
            conversation_id=conversation_id,
            branch_id=None,
            model_instance_id=model_id,
            space_id="space-root",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "media_assets"),
            required_sources=("system_identity", "messages"),
            metadata=metadata,
        )
    )


def test_media01_migration_is_latest_reversible_and_marks_registry_available(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(media_tasks)").fetchall()}
        indexes = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        registry = connection.execute(
            "SELECT lifecycle_state, metadata_json FROM capability_registry WHERE capability_key = 'media_assets'"
        ).fetchone()
    finally:
        close_quietly(connection)
    assert {
        "execution_mode",
        "provider_name",
        "space_id",
        "turn_id",
        "model_instance_id",
        "capability_invocation_id",
        "capability_context_result_id",
        "provider_request_hash",
        "provider_response_hash",
        "provider_started_at",
        "provider_finished_at",
    } <= columns
    assert "media_tasks_capability_invocation_uidx" in indexes
    assert "media_tasks_capability_result_uidx" in indexes
    assert registry["lifecycle_state"] == "available"
    metadata = json.loads(registry["metadata_json"])
    assert metadata["trusted_provider_names"] == ["http_json_media"]
    assert metadata["client_result_body_trusted"] == 0
    assert metadata["binary_stored_in_database"] == 0

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == LATEST
    assert runner.status()["current_version"] == SKILL01
    assert runner.downgrade_latest_for_restore_drill() == SKILL01
    assert runner.status()["current_version"] == MEDIA01
    assert runner.downgrade_latest_for_restore_drill() == MEDIA01
    assert runner.status()["current_version"] == MCP01
    assert runner.upgrade() == [MEDIA01, SKILL01, LATEST]


def test_server_owned_upload_stores_binary_outside_sqlite_and_verifies_hash(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="media upload")
    payload = b"\x89PNG\r\ntrusted-media-input"
    uploaded = MediaService(settings).upload_asset_content(
        project_id=None,
        conversation_id=str(conversation["id"]),
        asset_kind="image",
        display_name="input.png",
        original_filename="input.png",
        mime_type="image/png",
        content=payload,
        request_id="media01-upload",
    )["media_asset"]
    assert uploaded["storage_ref"].startswith(f"media://{uploaded['id']}/")
    assert uploaded["checksum_sha256"]
    assert uploaded["size_bytes"] == len(payload)
    assert uploaded["storage_status"] == "available"
    assert payload not in settings.database_path.read_bytes()
    stored = list((settings.media_storage_path / str(uploaded["id"])).iterdir())
    assert len(stored) == 1
    assert stored[0].read_bytes() == payload


def test_trusted_media_provider_freezes_result_requires_grant_and_explicit_selection(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="trusted media")
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]), role="user", content="Use only explicitly granted trusted media output."
    )
    turn_id = "media01-turn"
    mount_and_select(client, turn_id=turn_id)
    key = ApiKeyService(settings).create_api_key_ref(
        provider_name="fake_media", key_alias="media01-test-key", secret_value="media01-super-secret"
    )
    provider = FakeMediaProvider()
    service = MediaService(settings, provider_registry=fake_registry(provider))
    config = service.create_config(
        project_id=None,
        tool_kind="ocr",
        name="Fake media provider",
        provider_name="fake_media",
        api_base_url="https://media.example.test/v1/execute",
        api_key_ref=str(key["id"]),
    )["media_tool_config"]
    uploaded = service.upload_asset_content(
        project_id=None,
        conversation_id=str(conversation["id"]),
        asset_kind="image",
        display_name="input.png",
        original_filename="input.png",
        mime_type="image/png",
        content=b"fake-image-binary",
    )["media_asset"]
    executed = service.execute_trusted_task(
        space_id="space-root",
        turn_id=turn_id,
        model_instance_id=str(model["id"]),
        project_id=None,
        conversation_id=str(conversation["id"]),
        task_kind="ocr",
        provider_config_id=str(config["id"]),
        input_asset_id=str(uploaded["id"]),
        prompt_text="Read the visible text.",
        request_context=root_context(),
        request_id="media01-execute",
    )
    task = executed["media_task"]
    frozen = executed["capability_context_result"]
    assert executed["receipt_mode"] == "unified"
    assert task["execution_mode"] == "trusted_provider"
    assert task["provider_name"] == "fake_media"
    assert task["status"] == "pending_confirmation"
    assert len(task["provider_request_hash"]) == 64
    assert len(task["provider_response_hash"]) == 64
    assert task["capability_invocation_id"] == executed["capability_invocation"]["id"]
    assert task["capability_context_result_id"] == frozen["id"]
    assert frozen["context_status"] == "available"
    assert frozen["capability_key"] == "media_assets"
    assert provider.calls[0]["api_key"] == "media01-super-secret"
    assert provider.calls[0]["request"].input_bytes == b"fake-image-binary"
    assert executed["output_asset"]["context_enabled"] is False
    assert "media01-super-secret".encode() not in settings.database_path.read_bytes()

    before = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        task_ids=[str(task["id"])],
    )
    assert before.context_badge_summary["media_asset_count"] == 0

    confirmed = service.confirm_task(
        task_id=str(task["id"]),
        request_context=root_context(),
        request_id="media01-confirm",
    )
    assert confirmed["capability_context_result"]["context_status"] == "granted"
    assert confirmed["output_asset"]["context_enabled"] is True

    after = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        task_ids=[str(task["id"])],
    )
    media_items = [item for item in after.items_included if item["source_type"] == "media_assets"]
    assert len(media_items) == 1
    assert "Trusted media result" in media_items[0]["content_snapshot"]
    assert media_items[0]["metadata"]["execution_mode"] == "trusted_provider"
    assert media_items[0]["metadata"]["raw_binary_sent"] is False

    wrong_turn = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id="another-turn",
        task_ids=[str(task["id"])],
    )
    assert not [item for item in wrong_turn.items_included if item["source_type"] == "media_assets"]


def test_legacy_client_result_is_labeled_untrusted_in_context(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    model = create_core(settings, upstream="media01-legacy-core")
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="legacy media")
    ConversationService(settings).add_message(conversation_id=str(conversation["id"]), role="user", content="legacy")
    service = MediaService(settings)
    task = service.create_task(
        conversation_id=str(conversation["id"]),
        task_kind="speech_to_text",
        result_text="Client supplied transcript.",
    )["media_task"]
    service.confirm_task(task_id=str(task["id"]), request_context=root_context())
    result = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id="legacy-turn",
        task_ids=[str(task["id"])],
    )
    items = [item for item in result.items_included if item["source_type"] == "media_assets"]
    assert len(items) == 1
    assert "not a trusted Provider receipt" in items[0]["content_snapshot"]
    assert items[0]["metadata"]["execution_mode"] == "legacy_untrusted_or_user_selected"
    assert items[0]["metadata"]["client_result_body_trusted"] is False


def test_provider_failure_closes_invocation_without_context_result(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings, upstream="media01-failure-core")
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="media failure")
    turn_id = "media01-failure-turn"
    mount_and_select(client, turn_id=turn_id)
    key = ApiKeyService(settings).create_api_key_ref(
        provider_name="fake_media", key_alias="media01-failure-key", secret_value="hidden-media-secret"
    )
    service = MediaService(settings, provider_registry=fake_registry(FakeMediaProvider(fail=True)))
    config = service.create_config(
        project_id=None,
        tool_kind="image_generation",
        name="Failing media provider",
        provider_name="fake_media",
        api_base_url="https://media.example.test/v1/execute",
        api_key_ref=str(key["id"]),
    )["media_tool_config"]
    with pytest.raises(AppError) as exc_info:
        service.execute_trusted_task(
            space_id="space-root",
            turn_id=turn_id,
            model_instance_id=str(model["id"]),
            project_id=None,
            conversation_id=str(conversation["id"]),
            task_kind="image_generation",
            provider_config_id=str(config["id"]),
            input_asset_id=None,
            prompt_text="Generate an image.",
            request_context=root_context(),
        )
    assert exc_info.value.code == "PTA-MEDIA-PROVIDER-TEST"
    connection = connect_sqlite(settings.database_path)
    try:
        invocation = connection.execute(
            """
            SELECT ci.status, ci.error_code
            FROM capability_invocations ci
            JOIN capability_registry cr ON cr.id = ci.capability_id
            WHERE cr.capability_key = 'media_assets'
            ORDER BY ci.started_at DESC LIMIT 1
            """
        ).fetchone()
        result_count = connection.execute(
            "SELECT COUNT(*) AS value FROM capability_context_results WHERE capability_key = 'media_assets'"
        ).fetchone()["value"]
        task_count = connection.execute(
            "SELECT COUNT(*) AS value FROM media_tasks WHERE execution_mode = 'trusted_provider'"
        ).fetchone()["value"]
    finally:
        close_quietly(connection)
    assert invocation["status"] == "failed"
    assert invocation["error_code"] == "PTA-MEDIA-PROVIDER-TEST"
    assert result_count == 0
    assert task_count == 0


def test_media_overview_exposes_trusted_boundaries(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    boundaries = MediaService(settings).overview()["m28_boundaries"]
    assert boundaries["provider_execution"] == "media01_server_owned_adapter"
    assert boundaries["trusted_provider_names"] == ["http_json_media"]
    assert boundaries["client_result_body_trusted"] is False
    assert boundaries["trusted_result_auto_granted"] is False

class _FakeHttpResponse:
    def __init__(self, payload: dict[str, Any], *, status: int = 200) -> None:
        self._body = json.dumps(payload).encode("utf-8")
        self.status = status

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        return False

    def read(self, limit: int = -1) -> bytes:
        return self._body if limit < 0 else self._body[:limit]


class _RecordingOpener:
    def __init__(self, response: _FakeHttpResponse) -> None:
        self.response = response
        self.requests: list[dict[str, Any]] = []

    def open(self, request, timeout: float):  # type: ignore[no-untyped-def]
        self.requests.append(
            {
                "url": request.full_url,
                "headers": {key.lower(): value for key, value in request.header_items()},
                "body": json.loads(request.data.decode("utf-8")),
                "timeout": timeout,
            }
        )
        return self.response


def test_http_json_media_provider_owns_https_request_and_parses_binary() -> None:
    output = b"generated-media"
    opener = _RecordingOpener(
        _FakeHttpResponse(
            {
                "provider_name": "http_json_media",
                "result_text": "Generated image.",
                "output_base64": base64.b64encode(output).decode("ascii"),
                "output_mime_type": "image/png",
                "output_filename": "generated.png",
                "result": {"seed": 42},
            }
        )
    )
    provider = HttpJsonMediaProvider(endpoint="https://media.example.test/v1/execute", opener=opener)
    test_secret = "server-" + "owned-secret"
    response = provider.execute(
        MediaProviderRequest(
            task_kind="image_generation",
            prompt_text="Generate a small image.",
            input_bytes=b"input-bytes",
            input_mime_type="image/png",
            input_filename="input.png",
            request_id="media-http-test",
            timeout_seconds=12.5,
            max_output_bytes=1024,
        ),
        api_key=test_secret,
    )
    assert response.provider_name == "http_json_media"
    assert response.output_bytes == output
    assert response.output_mime_type == "image/png"
    assert response.result == {"seed": 42}
    recorded = opener.requests[0]
    assert recorded["url"] == "https://media.example.test/v1/execute"
    assert recorded["headers"]["authorization"] == f"Bearer {test_secret}"
    assert recorded["body"]["input_base64"] == base64.b64encode(b"input-bytes").decode("ascii")
    assert recorded["timeout"] == 12.5


def test_http_json_media_provider_rejects_insecure_remote_endpoint() -> None:
    with pytest.raises(ValueError, match="must use HTTPS"):
        HttpJsonMediaProvider(endpoint="http://media.example.test/v1/execute")
    provider = HttpJsonMediaProvider(
        endpoint="http://127.0.0.1:8765/v1/execute",
        allow_insecure_local_http=True,
        opener=_RecordingOpener(
            _FakeHttpResponse(
                {
                    "provider_name": "http_json_media",
                    "result_text": "Local OCR result.",
                }
            )
        ),
    )
    response = provider.execute(
        MediaProviderRequest(task_kind="ocr", prompt_text="", request_id="local-http-test"),
        api_key="local-secret",
    )
    assert response.result_text == "Local OCR result."

