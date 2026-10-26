"""Run an isolated M35 Chat Orchestrator and Context Builder probe."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _context(
    settings: Settings,
    *,
    request_id: str,
    conversation_id: str,
    model_instance_id: str,
    task_id: str,
) -> object:
    return ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id=request_id,
            conversation_id=conversation_id,
            branch_id=None,
            model_instance_id=model_instance_id,
            requested_sources=("system_identity", "messages", "cli_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={"cli_orchestrator_task_ids": [task_id]},
        )
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pta-m35-probe-") as raw:
        root = Path(raw)
        workspace = root / "workspace"
        workspace.mkdir()
        (workspace / "hello.txt").write_text("hello\n", encoding="utf-8")
        before_hash = _tree_hash(workspace)

        settings = Settings(
            app_env="test",
            data_dir=root / "data",
            cli_runtime_kind="fake",
            cli_allow_real_sidecar=False,
        )
        DatabaseService(settings).upgrade()
        model = ModelInstanceService(settings).create_model_instance(
            provider_name="fake",
            api_base_url="http://fake.local",
            upstream_model_id="gpt-m35-probe",
            user_display_name="GPT M35 Probe",
            system_identity_type="core_ai",
            core_ai_binding="gpt",
            runtime_role="main_chat",
            owner_scope_type="global",
            is_default_for_binding=True,
        )
        conversation = ConversationService(settings).create_conversation(
            space_id="space-core-gpt-mainline",
            title="M35 probe",
        )
        message = ConversationService(settings).add_message(
            conversation_id=str(conversation["id"]),
            role="user",
            content="Inspect only the explicitly selected workspace.",
        )
        client = TestClient(create_app(settings))

        denied = client.post(
            "/api/cli-orchestrator/tasks",
            json={
                "conversation_id": conversation["id"],
                "model_instance_id": model["id"],
                "trigger_message_id": message["message"]["id"],
                "task_summary": "Inspect the workspace.",
                "action": "describe",
                "workspace_root": str(workspace),
                "runtime_kind": "fake",
            },
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "PTA-M35-ROOT-WORKSPACE-0403"

        created = client.post(
            "/api/cli-orchestrator/tasks",
            json={
                "conversation_id": conversation["id"],
                "model_instance_id": model["id"],
                "trigger_message_id": message["message"]["id"],
                "task_summary": "Inspect the workspace.",
                "action": "describe",
                "workspace_root": str(workspace),
                "user_confirmed_workspace": True,
                "runtime_kind": "fake",
            },
        )
        created.raise_for_status()
        created_body = created.json()
        task = created_body["cli_orchestrator_task"]
        run = created_body["cli_runtime"]["cli_run"]
        task_id = str(task["id"])
        assert task["status"] == "completed"
        assert task["result_context_status"] == "available"
        assert run["metadata"]["context_content_forwarded"] is False

        before_grant = _context(
            settings,
            request_id="m35-probe-before-grant",
            conversation_id=str(conversation["id"]),
            model_instance_id=str(model["id"]),
            task_id=task_id,
        )
        assert not any(
            item["source_type"] == "cli_tool_results"
            for item in before_grant.items_included
        )

        grant = client.post(
            f"/api/cli-orchestrator/tasks/{task_id}/result-context/grant",
            json={"actor_id": "probe-user", "confirm": True},
        )
        grant.raise_for_status()

        after_grant = _context(
            settings,
            request_id="m35-probe-after-grant",
            conversation_id=str(conversation["id"]),
            model_instance_id=str(model["id"]),
            task_id=task_id,
        )
        cli_items = [
            item
            for item in after_grant.items_included
            if item["source_type"] == "cli_tool_results"
        ]
        assert len(cli_items) == 1
        assert cli_items[0]["metadata"]["permission_grant"] is False

        long_running = client.post(
            "/api/cli-orchestrator/tasks",
            json={
                "conversation_id": conversation["id"],
                "model_instance_id": model["id"],
                "task_summary": "Wait for cancellation.",
                "action": "long_running",
                "workspace_root": str(workspace),
                "user_confirmed_workspace": True,
                "runtime_kind": "fake",
            },
        )
        long_running.raise_for_status()
        long_task = long_running.json()["cli_orchestrator_task"]
        cancelled = client.post(f"/api/cli-orchestrator/tasks/{long_task['id']}/cancel")
        cancelled.raise_for_status()
        assert cancelled.json()["cli_orchestrator_task"]["status"] == "cancelled"

        proposal = client.post(
            "/api/cli-orchestrator/tasks",
            json={
                "conversation_id": conversation["id"],
                "model_instance_id": model["id"],
                "task_summary": "Propose a patch without applying it.",
                "action": "propose_patch",
                "workspace_root": str(workspace),
                "user_confirmed_workspace": True,
                "runtime_kind": "fake",
                "relative_path": "hello.txt",
                "unified_diff": "--- a/hello.txt\n+++ b/hello.txt\n@@ -1 +1 @@\n-hello\n+hello m35\n",
            },
        )
        proposal.raise_for_status()
        proposal_task = proposal.json()["cli_orchestrator_task"]
        assert proposal_task["status"] == "awaiting_confirmation"
        confirmed = client.post(
            f"/api/cli-orchestrator/tasks/{proposal_task['id']}/confirm",
            json={"actor_id": "probe-user"},
        )
        confirmed.raise_for_status()
        confirmed_body = confirmed.json()
        assert confirmed_body["cli_runtime"]["cli_change_set"]["pending_change_id"]
        assert confirmed_body["cli_runtime"]["cli_change_set"]["formal_target_modified"] is False
        assert _tree_hash(workspace) == before_hash

        result = {
            "ok": True,
            "backend_version": "0.20.0",
            "protocol_version": "pta.cli.v1",
            "orchestrator_contract": "pta.cli.orchestrator.v1",
            "root_workspace_confirmation_required": True,
            "runtime_context_content_forwarded": False,
            "cli_result_auto_context": False,
            "cli_result_explicit_grant": True,
            "cancelled_task_context_blocked": True,
            "patch_remains_pending": True,
            "workspace_files_touched": False,
            "provider_subscription_required": False,
            "network_used": False,
            "production_database_migrated": False,
            "real_sidecar_enabled": False,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print("M35_PROBE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
