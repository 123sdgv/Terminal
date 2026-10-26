"""Backend-owned provenance evidence for the provider-neutral Grok Build fork.

The original Grok Build tree is not trusted merely because a binary responds over
stdio.  V42-BE-GROK-01 binds the controlled engine to its fork policy, source
revision, upstream baseline and exact executable hash before the generic ACP
runtime readiness report may authorize it.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Protocol

from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.contracts import (
    CLI_ORCHESTRATOR_PROTOCOL_VERSION,
    CLI_PROTOCOL_VERSION,
    CliOrchestratorAction,
)
from private_ai_terminal.cli.wsl_bridge import WslEngineLaunchPlan

GROK_BUILD_ATTESTATION_POLICY_VERSION = "v42-grok01-v1"
GROK_BUILD_ENGINE_ID = "terminal_cli_engine"
GROK_BUILD_PROVIDER_MODE = "external_orchestrator"
GROK_BUILD_BINARY_NAME = "terminal-cli-engine-stdio"
GROK_BUILD_POLICY_RELATIVE_PATH = ".private-ai/engine-policy.json"
GROK_BUILD_BASELINE_RELATIVE_PATH = ".private-ai/upstream-baseline.json"
GROK_BUILD_SOURCE_REV_RELATIVE_PATH = "SOURCE_REV"
GROK_BUILD_ALLOWED_ACTIONS = tuple(action.value for action in CliOrchestratorAction)
GROK_BUILD_REQUIRED_FALSE_FIELDS = (
    "direct_model_calls",
    "upstream_auth",
    "telemetry",
    "auto_update",
    "cloud_sessions",
    "remote_settings_fetch",
    "real_sidecar_enabled",
    "production_workspace_writes",
    "arbitrary_shell_execution",
    "network_access",
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_REV_RE = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True, slots=True)
class GrokBuildEvidence:
    engine_root: str
    engine_path: str
    binary_size_bytes: int
    binary_sha256: str
    source_rev: str
    source_rev_sha256: str
    engine_policy_sha256: str
    upstream_baseline_sha256: str
    baseline_source_rev: str
    baseline_upstream_binary_sha256: str | None
    policy: dict[str, Any]

    def __post_init__(self) -> None:
        root = PurePosixPath(self.engine_root)
        engine = PurePosixPath(self.engine_path)
        if not root.is_absolute() or not engine.is_absolute():
            raise ValueError("Grok Build evidence paths must be absolute WSL paths.")
        if ".." in root.parts or ".." in engine.parts:
            raise ValueError("Grok Build evidence paths must not contain parent traversal.")
        if self.binary_size_bytes < 1:
            raise ValueError("Grok Build engine binary must not be empty.")
        for label, value in (
            ("binary_sha256", self.binary_sha256),
            ("source_rev_sha256", self.source_rev_sha256),
            ("engine_policy_sha256", self.engine_policy_sha256),
            ("upstream_baseline_sha256", self.upstream_baseline_sha256),
        ):
            if not _SHA256_RE.fullmatch(value):
                raise ValueError(f"{label} must be a lowercase SHA256 value.")
        if not _SOURCE_REV_RE.fullmatch(self.source_rev):
            raise ValueError("source_rev must be a lowercase 40-character Git revision.")
        if not _SOURCE_REV_RE.fullmatch(self.baseline_source_rev):
            raise ValueError("baseline_source_rev must be a lowercase 40-character Git revision.")
        if self.baseline_upstream_binary_sha256 is not None and not _SHA256_RE.fullmatch(
            self.baseline_upstream_binary_sha256
        ):
            raise ValueError("baseline_upstream_binary_sha256 must be a lowercase SHA256 value.")

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "engine_root": self.engine_root,
            "engine_path": self.engine_path,
            "binary_name": PurePosixPath(self.engine_path).name,
            "binary_size_bytes": self.binary_size_bytes,
            "binary_sha256": self.binary_sha256,
            "source_rev": self.source_rev,
            "source_rev_sha256": self.source_rev_sha256,
            "engine_policy_sha256": self.engine_policy_sha256,
            "upstream_baseline_sha256": self.upstream_baseline_sha256,
            "baseline_source_rev": self.baseline_source_rev,
            "baseline_upstream_binary_sha256": self.baseline_upstream_binary_sha256,
            "policy": self.policy,
        }


class GrokBuildEvidenceReader(Protocol):
    def read(self, plan: WslEngineLaunchPlan) -> GrokBuildEvidence:
        """Read immutable fork evidence without invoking a shell."""


class WslGrokBuildEvidenceReader:
    """Collect fork policy and hashes through one bounded, no-shell WSL process."""

    _SCRIPT = r"""
import hashlib
import json
import sys
from pathlib import Path

MAX_JSON_BYTES = 1024 * 1024
engine = Path(sys.argv[1])
if not engine.is_absolute() or '..' in engine.parts:
    raise SystemExit('unsafe engine path')
if engine.name != 'terminal-cli-engine-stdio':
    raise SystemExit('unexpected engine binary name')
try:
    root = engine.parents[2]
except IndexError as exc:
    raise SystemExit('engine path is not inside target/<profile>') from exc
policy_path = root / '.private-ai' / 'engine-policy.json'
baseline_path = root / '.private-ai' / 'upstream-baseline.json'
source_rev_path = root / 'SOURCE_REV'
for path in (engine, policy_path, baseline_path, source_rev_path):
    if not path.is_file() or path.is_symlink():
        raise SystemExit(f'missing or symlinked evidence file: {path.name}')

def read_bytes(path):
    data = path.read_bytes()
    if len(data) > MAX_JSON_BYTES and path != engine:
        raise SystemExit(f'evidence file too large: {path.name}')
    return data

def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()

def digest_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

policy_bytes = read_bytes(policy_path)
baseline_bytes = read_bytes(baseline_path)
source_rev_bytes = read_bytes(source_rev_path)
policy = json.loads(policy_bytes.decode('utf-8'))
baseline = json.loads(baseline_bytes.decode('utf-8'))
if not isinstance(policy, dict) or not isinstance(baseline, dict):
    raise SystemExit('evidence JSON root must be an object')
allowed_policy_keys = {
    'engine_id', 'protocol_version', 'provider_mode', 'direct_model_calls',
    'upstream_auth', 'telemetry', 'auto_update', 'cloud_sessions',
    'remote_settings_fetch', 'real_sidecar_enabled', 'production_workspace_writes',
    'upstream_compatibility_requires_explicit_test_grant',
    'orchestrator_prompt_schema', 'external_orchestrator_entry',
    'provider_neutral_stdio_binary', 'accepted_orchestrator_actions',
    'arbitrary_shell_execution', 'network_access'
}
public_policy = {key: policy.get(key) for key in sorted(allowed_policy_keys)}
output = {
    'engine_root': str(root),
    'engine_path': str(engine),
    'binary_size_bytes': engine.stat().st_size,
    'binary_sha256': digest_file(engine),
    'source_rev': source_rev_bytes.decode('utf-8').strip(),
    'source_rev_sha256': digest_bytes(source_rev_bytes),
    'engine_policy_sha256': digest_bytes(policy_bytes),
    'upstream_baseline_sha256': digest_bytes(baseline_bytes),
    'baseline_source_rev': str(baseline.get('source_rev') or '').strip(),
    'baseline_upstream_binary_sha256': baseline.get('upstream_binary_sha256'),
    'policy': public_policy,
}
print(json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
"""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def read(self, plan: WslEngineLaunchPlan) -> GrokBuildEvidence:
        if plan.transport != "wsl_stdio" or not plan.distribution or not plan.user:
            raise RuntimeError("Grok Build fork evidence is available only for the managed WSL runtime.")
        executable = plan.command[0]
        command = (
            executable,
            "-d",
            plan.distribution,
            "-u",
            plan.user,
            "--",
            "/usr/bin/env",
            "-i",
            f"HOME=/home/{plan.user}",
            f"USER={plan.user}",
            f"LOGNAME={plan.user}",
            f"PATH={self._settings.cli_wsl_path}",
            "/usr/bin/python3",
            "-I",
            "-c",
            self._SCRIPT,
            plan.engine_path,
        )
        completed = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self._settings.cli_grok_attestation_timeout_seconds,
            check=False,
            shell=False,
        )
        if completed.returncode != 0:
            error = completed.stderr.strip() or completed.stdout.strip() or "unknown WSL evidence error"
            raise RuntimeError(f"Grok Build evidence collection failed: {error[:500]}")
        lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
        if len(lines) != 1:
            raise RuntimeError("Grok Build evidence collector must return exactly one JSON object.")
        try:
            value = json.loads(lines[0])
        except json.JSONDecodeError as exc:
            raise RuntimeError("Grok Build evidence collector returned invalid JSON.") from exc
        if not isinstance(value, dict):
            raise RuntimeError("Grok Build evidence collector returned a non-object JSON value.")
        policy = value.get("policy")
        if not isinstance(policy, dict):
            raise RuntimeError("Grok Build evidence did not include a policy object.")
        return GrokBuildEvidence(
            engine_root=str(value.get("engine_root") or ""),
            engine_path=str(value.get("engine_path") or ""),
            binary_size_bytes=int(value.get("binary_size_bytes") or 0),
            binary_sha256=str(value.get("binary_sha256") or ""),
            source_rev=str(value.get("source_rev") or ""),
            source_rev_sha256=str(value.get("source_rev_sha256") or ""),
            engine_policy_sha256=str(value.get("engine_policy_sha256") or ""),
            upstream_baseline_sha256=str(value.get("upstream_baseline_sha256") or ""),
            baseline_source_rev=str(value.get("baseline_source_rev") or ""),
            baseline_upstream_binary_sha256=(
                str(value["baseline_upstream_binary_sha256"])
                if value.get("baseline_upstream_binary_sha256") is not None
                else None
            ),
            policy=dict(policy),
        )


def hash_json(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
