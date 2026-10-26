from __future__ import annotations

import json
from pathlib import Path

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.database_service import DatabaseService


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return settings


def test_perm01_formal_write_routes_require_idempotency_header(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    contract = json.loads((root / "docs/architecture/PERM01_WRITE_ROUTE_CONTRACT.json").read_text(encoding="utf-8"))
    schema = create_app(_settings(tmp_path)).openapi()
    for method, path in contract["formal_pending_routes"]:
        operation = schema["paths"][path][method.lower()]
        headers = {
            parameter["name"].lower()
            for parameter in operation.get("parameters", [])
            if parameter.get("in") == "header"
        }
        assert "x-idempotency-key" in headers, f"{method} {path} lacks scoped idempotency"


def test_perm01_contract_names_only_existing_routes(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    contract = json.loads((root / "docs/architecture/PERM01_WRITE_ROUTE_CONTRACT.json").read_text(encoding="utf-8"))
    schema = create_app(_settings(tmp_path)).openapi()
    for method, path in contract["formal_pending_routes"]:
        assert path in schema["paths"], path
        assert method.lower() in schema["paths"][path], f"{method} {path}"


def test_perm01_protected_router_modules_declare_pending_gateway() -> None:
    root = Path(__file__).resolve().parents[1]
    modules = [
        "api_keys.py",
        "provider_roles.py",
        "project_workspace.py",
        "search_workspace.py",
        "media_workspace.py",
        "mcp_workspace.py",
        "core_ai.py",
        "compression_workers.py",
        "backup_transfer.py",
        "external_api_configs.py",
        "model_instances.py",
        "spaces.py",
        "settings_routes.py",
        "prompts.py",
        "memory_recall.py",
    ]
    for module in modules:
        text = (root / "src/private_ai_terminal/api" / module).read_text(encoding="utf-8")
        assert ("PendingChangeService" in text or "propose_" in text), module
        assert "X-Idempotency-Key" in text, module


def test_perm01_backup_external_execution_and_live_restore_boundary_are_explicit() -> None:
    root = Path(__file__).resolve().parents[1]
    migration = (root / "src/private_ai_terminal/db/migrations/v42_0029_permission_kernel.py").read_text(encoding="utf-8")
    service = (root / "src/private_ai_terminal/services/backup_transfer_permission_service.py").read_text(encoding="utf-8")
    assert "pending_external_executions" in migration
    assert "PTA-BACKUP-OFFLINE-0409" in service
    assert "record=False" in service
    assert "review_kind\": \"external_side_effect" in service
