"""SANDBOX01 immutable policy and execution-plan helpers."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

SANDBOX_POLICY_VERSION = "v42-sandbox01-v1"
MAX_TIMEOUT_SECONDS = 60
MAX_OUTPUT_FILES = 25
MAX_OUTPUT_FILE_BYTES = 2_000_000
MAX_TOTAL_OUTPUT_BYTES = 8_000_000
MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
CPU_LIMIT_SECONDS = 60


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def runner_source_sha256() -> str:
    path = Path(__file__).with_name("runner.py")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def public_contract() -> dict[str, Any]:
    hard_resource_limits = os.name != "nt"
    return {
        "policy_version": SANDBOX_POLICY_VERSION,
        "runner": "python_audit_hook_subprocess",
        "authority_grant": False,
        "requires_user_confirmation": True,
        "network_allowed": False,
        "host_environment_inherited": False,
        "arbitrary_dependency_install": False,
        "shell_allowed": False,
        "subprocess_allowed": False,
        "host_path_access_allowed": False,
        "working_directory_write_only": True,
        "input_files_read_only": True,
        "limits": {
            "max_timeout_seconds": MAX_TIMEOUT_SECONDS,
            "cpu_seconds": CPU_LIMIT_SECONDS,
            "memory_bytes": MEMORY_LIMIT_BYTES,
            "max_output_files": MAX_OUTPUT_FILES,
            "max_output_file_bytes": MAX_OUTPUT_FILE_BYTES,
            "max_total_output_bytes": MAX_TOTAL_OUTPUT_BYTES,
        },
        "platform_attestation": {
            "platform": sys.platform,
            "hard_resource_limits": hard_resource_limits,
            "degradation": None if hard_resource_limits else "windows_process_uses_timeout_and_audit_hook_without_job_object_limits",
        },
        "context_rule": "successful_result_requires_unified_receipt_explicit_grant_and_context_builder_selection",
        "does_not_grant": [
            "file_access_outside_run_root", "network", "shell", "subprocess", "memory", "private_notebook",
            "other_space", "room_governance", "project_governance", "operating_system_permission",
        ],
    }


def build_execution_plan(*, script_text: str, timeout_seconds: int, owner: dict[str, Any], inputs: list[dict[str, Any]], safety_scan: dict[str, Any]) -> dict[str, Any]:
    input_manifest = [
        {
            "id": str(item.get("id") or ""),
            "display_name": str(item.get("display_name") or ""),
            "size_bytes": int(item.get("size_bytes") or 0),
            "checksum_sha256": str(item.get("checksum_sha256") or ""),
        }
        for item in inputs
    ]
    input_manifest.sort(key=lambda item: item["id"])
    contract = public_contract()
    plan = {
        "policy_version": SANDBOX_POLICY_VERSION,
        "runner_source_sha256": runner_source_sha256(),
        "script_sha256": sha256_text(script_text),
        "input_manifest": input_manifest,
        "input_manifest_sha256": sha256_text(canonical_json(input_manifest)),
        "owner": owner,
        "timeout_seconds": timeout_seconds,
        "limits": contract["limits"],
        "platform_attestation": contract["platform_attestation"],
        "safety_scan_sha256": sha256_text(canonical_json(safety_scan)),
        "authority_grant": False,
    }
    plan["execution_plan_sha256"] = sha256_text(canonical_json(plan))
    return plan


def verify_execution_plan(*, plan: dict[str, Any], script_text: str, timeout_seconds: int, owner: dict[str, Any], inputs: list[dict[str, Any]], safety_scan: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    expected = build_execution_plan(script_text=script_text, timeout_seconds=timeout_seconds, owner=owner, inputs=inputs, safety_scan=safety_scan)
    checks = {
        "policy_version": plan.get("policy_version") == SANDBOX_POLICY_VERSION,
        "runner_source_sha256": plan.get("runner_source_sha256") == runner_source_sha256(),
        "script_sha256": plan.get("script_sha256") == expected["script_sha256"],
        "input_manifest_sha256": plan.get("input_manifest_sha256") == expected["input_manifest_sha256"],
        "owner": plan.get("owner") == expected["owner"],
        "timeout_seconds": plan.get("timeout_seconds") == expected["timeout_seconds"],
        "safety_scan_sha256": plan.get("safety_scan_sha256") == expected["safety_scan_sha256"],
        "execution_plan_sha256": plan.get("execution_plan_sha256") == expected["execution_plan_sha256"],
        "authority_grant": plan.get("authority_grant") is False,
    }
    return all(checks.values()), {"checks": checks, "expected_plan_sha256": expected["execution_plan_sha256"]}
