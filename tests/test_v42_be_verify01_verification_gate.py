from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import check_format, static_check
from scripts.verification_gate import (
    FileState,
    compare_fingerprints,
    ensure_report_outside_root,
    fingerprint_digest,
    repository_fingerprint,
    run_compile_step,
    write_report,
)


def test_format_check_skips_archived_handoffs_but_checks_active_files(tmp_path: Path) -> None:
    archived = tmp_path / "docs" / "session_handoffs" / "PRE_CLI_HANDOFF_20260720.md"
    archived.parent.mkdir(parents=True)
    archived.write_text("archived  \n", encoding="utf-8")
    active = tmp_path / "docs" / "active.md"
    active.write_text("active  \n", encoding="utf-8")

    violations = check_format.check_repository(tmp_path)

    assert violations == ["docs/active.md:1 has trailing whitespace"]


def test_static_check_allows_direct_except_cleanup_pass(tmp_path: Path) -> None:
    module = tmp_path / "cleanup.py"
    module.write_text("try:\n    value = 1\nexcept OSError:\n    pass\n", encoding="utf-8")

    assert static_check.check_repository(tmp_path) == []


def test_static_check_rejects_non_cleanup_pass(tmp_path: Path) -> None:
    module = tmp_path / "placeholder.py"
    module.write_text("def unfinished():\n    pass\n", encoding="utf-8")

    assert static_check.check_repository(tmp_path) == [
        "placeholder.py contains pass statement outside an exception cleanup handler"
    ]


def test_static_check_requires_single_shared_frontend_network_boundary(tmp_path: Path) -> None:
    web = tmp_path / "src" / "private_ai_terminal" / "web" / "static"
    modules = web / "modules"
    modules.mkdir(parents=True)
    (modules / "api.js").write_text(
        'export const api = { health: () => fetch("/api/health") };\n',
        encoding="utf-8",
    )
    (web / "app.js").write_text(
        'import { api } from "./modules/api.js";\nvoid api;\n',
        encoding="utf-8",
    )
    (modules / "state.js").write_text("export const state = {};\n", encoding="utf-8")

    assert static_check.check_repository(tmp_path) == []

    (modules / "state.js").write_text('fetch("/api/bypass");\n', encoding="utf-8")
    assert static_check.check_repository(tmp_path) == [
        "src/private_ai_terminal/web/static/modules/state.js bypasses the shared frontend API module"
    ]


def test_compile_step_compiles_in_memory_without_creating_bytecode(tmp_path: Path) -> None:
    source = tmp_path / "src" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("VALUE = 42\n", encoding="utf-8")

    result = run_compile_step(tmp_path)

    assert result["status"] == "passed"
    assert result["compiled_files"] == 1
    assert not list(tmp_path.rglob("*.pyc"))
    assert not list(tmp_path.rglob("__pycache__"))


def test_fingerprint_comparison_reports_exact_mutations(tmp_path: Path) -> None:
    first = tmp_path / "first.txt"
    removed = tmp_path / "removed.txt"
    first.write_text("before\n", encoding="utf-8")
    removed.write_text("gone\n", encoding="utf-8")
    before = repository_fingerprint(tmp_path)

    first.write_text("after\n", encoding="utf-8")
    removed.unlink()
    (tmp_path / "added.txt").write_text("new\n", encoding="utf-8")
    after = repository_fingerprint(tmp_path)

    assert compare_fingerprints(before, after) == {
        "added": ["added.txt"],
        "removed": ["removed.txt"],
        "changed": ["first.txt"],
    }


def test_report_must_be_outside_project_root(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside the project root"):
        ensure_report_outside_root(tmp_path / "report.json", tmp_path)


def test_report_is_written_as_utf8_json_outside_root(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    report_path = tmp_path / "reports" / "result.json"
    report = {"status": "passed", "message": "验证通过"}

    write_report(report, report_path, root=root)

    assert json.loads(report_path.read_text(encoding="utf-8")) == report
    assert not list(report_path.parent.glob("*.tmp-*"))


def test_file_state_equality_includes_size_and_hash() -> None:
    assert FileState(size=1, sha256="a") == FileState(size=1, sha256="a")
    assert FileState(size=1, sha256="a") != FileState(size=2, sha256="a")


def test_cli_entrypoint_runs_as_a_direct_script(tmp_path: Path) -> None:
    import subprocess
    import sys

    project_root = Path(__file__).resolve().parents[1]
    report_path = tmp_path / "quick-report.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(project_root / "scripts" / "run_verification.py"),
            "--root",
            str(project_root),
            "--steps",
            "format,static,compile",
            "--report",
            str(report_path),
        ],
        cwd=project_root,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "passed"
    assert [step["name"] for step in report["steps"]] == [
        "format",
        "static",
        "compile",
        "read_only_guard",
    ]


def test_command_runner_does_not_wait_for_descendant_pipe_eof(tmp_path: Path) -> None:
    import os
    import sys
    import time

    from scripts.verification_gate import run_command_step

    child_code = (
        "import subprocess, sys; "
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(2)']); "
        "print('parent-finished')"
    )
    started = time.monotonic()
    result = run_command_step(
        "descendant",
        [sys.executable, "-c", child_code],
        root=tmp_path,
        environment=os.environ.copy(),
    )
    elapsed = time.monotonic() - started

    assert result["status"] == "passed"
    assert "parent-finished" in result["stdout"]
    assert elapsed < 1.5


def test_other_handoff_files_are_still_format_checked(tmp_path: Path) -> None:
    handoff = tmp_path / "docs" / "session_handoffs" / "current.md"
    handoff.parent.mkdir(parents=True)
    handoff.write_text("current  \n", encoding="utf-8")

    assert check_format.check_repository(tmp_path) == [
        "docs/session_handoffs/current.md:1 has trailing whitespace"
    ]


def test_fingerprint_digest_is_deterministic_and_content_bound() -> None:
    first = {
        "b.txt": FileState(size=2, sha256="b"),
        "a.txt": FileState(size=1, sha256="a"),
    }
    reordered = {
        "a.txt": FileState(size=1, sha256="a"),
        "b.txt": FileState(size=2, sha256="b"),
    }
    changed = {
        "a.txt": FileState(size=1, sha256="x"),
        "b.txt": FileState(size=2, sha256="b"),
    }

    assert fingerprint_digest(first) == fingerprint_digest(reordered)
    assert fingerprint_digest(first) != fingerprint_digest(changed)


def test_verify01_stage_keeps_runtime_and_database_contract_unchanged() -> None:
    project_root = Path(__file__).resolve().parents[1]
    pyproject = (project_root / "pyproject.toml").read_text(encoding="utf-8")
    registry = (project_root / "docs" / "module_registry.md").read_text(encoding="utf-8")
    tests_entry = (project_root / "run_backend_tests.ps1").read_text(encoding="utf-8-sig")
    verifier_entry = (project_root / "run_backend_verification.ps1").read_text(encoding="utf-8-sig")
    makefile = (project_root / "Makefile").read_text(encoding="utf-8")

    assert 'version = "0.39.0"' in pyproject
    assert "20260801_0039_v42_worldbook_contracts" in registry
    assert "run_backend_verification.ps1" in tests_entry
    assert "pip install" not in tests_entry.lower()
    assert "D:\\Documents\\Downloads" in verifier_entry
    assert "check: verify" in makefile
