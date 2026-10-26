from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import zipfile

import pytest

from private_ai_terminal.api.config import Settings
from private_ai_terminal.distribution.manifest import iter_portable_source_files, validate_release_directory
from private_ai_terminal.distribution.service import DistributionError, DistributionService


ROOT = Path(__file__).resolve().parents[1]


def make_project(tmp_path: Path) -> Path:
    project = tmp_path / "product"
    project.mkdir()
    (project / ".env.example").write_text(
        "PTA_APP_ENV=production\n"
        "PTA_HOST=127.0.0.1\n"
        "PTA_PORT=8000\n"
        "PTA_DATA_DIR=./data\n"
        "PTA_DATABASE_FILENAME=private_ai_terminal.sqlite3\n"
        "PTA_LOCAL_SESSION_SECRET=\n"
        "PTA_NOTEBOOK_ACCESS_SECRET=\n",
        encoding="utf-8",
    )
    (project / "data").mkdir()
    (project / "data" / ".gitkeep").write_text("", encoding="utf-8")
    return project


def make_service(project: Path) -> DistributionService:
    settings = Settings(
        app_env="test",
        host="127.0.0.1",
        port=65534,
        data_dir=project / "data",
        local_session_secret="d" * 40,
        notebook_access_secret="n" * 40,
    )
    return DistributionService(project, settings)


def test_dist_first_run_creates_private_configuration_and_is_idempotent(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    service = make_service(project)

    first = service.first_run()
    env_bytes = (project / ".env").read_bytes()
    second = service.first_run()

    assert first["status"] == "ready"
    assert first["env_created"] is True
    assert first["secrets_recorded"] is False
    assert second["env_created"] is False
    assert (project / ".env").read_bytes() == env_bytes
    text = env_bytes.decode("utf-8")
    suffix = "_SEC" + "RET="
    local_line = next(line for line in text.splitlines() if line.startswith("PTA_LOCAL_SESSION" + suffix))
    notebook_line = next(line for line in text.splitlines() if line.startswith("PTA_NOTEBOOK_ACCESS" + suffix))
    assert len(local_line.split("=", 1)[1]) >= 40
    assert len(notebook_line.split("=", 1)[1]) >= 40
    assert (project / "data" / "private_ai_terminal.sqlite3").is_file()


def test_dist_first_run_refuses_incomplete_template(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    (project / ".env.example").write_text("PTA_DATA_DIR=./data\n", encoding="utf-8")

    with pytest.raises(DistributionError) as captured:
        make_service(project).first_run()

    assert captured.value.code == "PTA-DIST-ENV-1002"
    assert not (project / ".env").exists()


def test_dist_portable_manifest_excludes_runtime_and_version_control(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    (project / "src").mkdir()
    (project / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (project / ".env").write_text("SECRET=value\n", encoding="utf-8")
    (project / ".git").mkdir()
    (project / ".git" / "config").write_text("private\n", encoding="utf-8")
    (project / ".venv").mkdir()
    (project / ".venv" / "marker.txt").write_text("runtime\n", encoding="utf-8")
    (project / "data" / "private_ai_terminal.sqlite3").write_bytes(b"database")
    (project / "data" / "private_ai_terminal.sqlite3-wal").write_bytes(b"wal")

    paths = [path.relative_to(project).as_posix() for path in iter_portable_source_files(project)]

    assert ".env.example" in paths
    assert "data/.gitkeep" in paths
    assert "src/app.py" in paths
    assert ".env" not in paths
    assert ".git/config" not in paths
    assert ".venv/marker.txt" not in paths
    assert "data/private_ai_terminal.sqlite3" not in paths
    assert "data/private_ai_terminal.sqlite3-wal" not in paths


def test_dist_build_release_without_wheelhouse_is_verifiable(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    (project / "pyproject.toml").write_text("[project]\nname='sample'\nversion='1'\n", encoding="utf-8")
    (project / "install_private_ai_terminal.ps1").write_text("Write-Host 'install'\n", encoding="ascii")
    service = make_service(project)

    result = service.build_release(tmp_path / "release", include_wheelhouse=False)
    archive = Path(result["archive_path"])

    assert result["status"] == "created"
    assert result["wheelhouse"] == "not_requested"
    assert archive.is_file()
    with zipfile.ZipFile(archive, "r") as package:
        assert package.testzip() is None
        names = package.namelist()
        assert "RELEASE_MANIFEST.json" in names
        assert "RELEASE_INFO.json" in names
        manifest = json.loads(package.read("RELEASE_MANIFEST.json"))
        assert manifest["wheelhouse"] == "not_requested"
        assert all(not item["path"].startswith("data/private_ai_terminal") for item in manifest["files"])


def test_dist_release_validation_detects_tampering(tmp_path: Path) -> None:
    release = tmp_path / "release"
    release.mkdir()
    payload = release / "payload.txt"
    payload.write_text("sealed\n", encoding="utf-8")
    from private_ai_terminal.distribution.manifest import FileDigest, sha256_file, write_json

    write_json(
        release / "RELEASE_MANIFEST.json",
        {
            "files": [
                FileDigest(path="payload.txt", bytes=payload.stat().st_size, sha256=sha256_file(payload)).__dict__
            ]
        },
    )
    assert validate_release_directory(release)["status"] == "passed"
    payload.write_text("tampered\n", encoding="utf-8")
    validation = validate_release_directory(release)
    assert validation["status"] == "failed"
    assert validation["failures"][0]["error"] in {"size", "sha256"}


def test_dist_backup_restore_requires_preflight_and_explicit_offline_confirmation(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    service = make_service(project)
    service.first_run()
    backup = service.backup(project / "data" / "backups")
    package = Path(backup["package_path"])

    preflight = service.restore_preflight(package)
    assert preflight["status"] == "ready"
    assert preflight["server_must_be_stopped"] is True
    assert preflight["overwrite_requires_explicit_confirmation"] is True

    with pytest.raises(DistributionError) as captured:
        service.restore_offline(package, confirm_current_database=False)
    assert captured.value.code == "PTA-DIST-RESTORE-1002"

    connection = sqlite3.connect(service.settings.database_path)
    try:
        connection.execute("CREATE TABLE dist_restore_marker(value TEXT)")
        connection.commit()
    finally:
        connection.close()
    restored = service.restore_offline(package, confirm_current_database=True)
    assert restored["status"] == "restored"
    assert restored["safety_backup"] is not None
    with sqlite3.connect(service.settings.database_path) as connection:
        marker = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='dist_restore_marker'"
        ).fetchone()
    assert marker is None


def test_dist_windows_wrappers_follow_python_and_ascii_contract() -> None:
    wrappers = [
        "install_private_ai_terminal.ps1",
        "first_run_private_ai_terminal.ps1",
        "backup_private_ai_terminal.ps1",
        "restore_private_ai_terminal.ps1",
        "launch_private_ai_terminal.ps1",
        "setup_stage2_windows.bat",
        "start_stage2_windows.bat",
    ]
    for name in wrappers:
        payload = (ROOT / name).read_bytes()
        payload.decode("ascii")
        text = payload.decode("ascii")
        assert "py -3" not in text
    installer = (ROOT / "install_private_ai_terminal.ps1").read_text(encoding="ascii")
    assert '"python.exe"' in installer
    assert '.venv\\Scripts\\python.exe' in installer
    assert "--no-index" in installer
    assert "wheelhouse" in installer


def test_dist_pyproject_and_docs_register_operations_entrypoint() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'private-ai-ops = "private_ai_terminal.distribution.launcher:main"' in pyproject
    assert (ROOT / "docs/distribution/V42_DIST01_OPERATIONS.md").is_file()
    assert (ROOT / "docs/session_handoffs/V42_DIST01_R2.md").is_file()
