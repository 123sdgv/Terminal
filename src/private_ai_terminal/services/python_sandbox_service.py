"""M26 user-confirmed Python sandbox execution service."""

from __future__ import annotations

import ast
import hashlib
import mimetypes
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

DENIED_IMPORT_ROOTS = {
    "ftplib",
    "http",
    "httpx",
    "imaplib",
    "os",
    "poplib",
    "requests",
    "shutil",
    "site",
    "socket",
    "socketserver",
    "subprocess",
    "telnetlib",
    "urllib",
    "webbrowser",
}
DENIED_CALL_NAMES = {"eval", "exec", "compile", "open", "input", "__import__"}
DENIED_TEXT_FRAGMENTS = (
    "pip install",
    "python -m pip",
    "conda install",
    "socket.",
    "http://",
    "https://",
    "subprocess.",
    "os.system",
    "os.popen",
    "sys.path",
    "site-packages",
)
MAX_CAPTURE_CHARS = 16_000
MAX_PREVIEW_CHARS = 2_000
MAX_OUTPUT_FILES = 25
MAX_OUTPUT_FILE_BYTES = 2_000_000


class PythonSandboxService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            jobs = uow.python_sandbox_jobs.list(limit=100)
            uow.commit()
        return {
            "python_sandbox_jobs": jobs,
            "m26_boundaries": {
                "requires_user_confirmation": True,
                "network_disabled_by_policy": True,
                "isolated_working_directory": True,
                "arbitrary_pip_install": False,
                "raw_host_environment_injected": False,
                "canvas_executes_code": False,
            },
        }

    def create_job(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        title: str,
        script_text: str,
        input_file_ids: list[str] | None = None,
        timeout_seconds: int = 10,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if project_id is None and conversation_id is None:
            raise AppError("PTA-M26-JOB-1000", "Sandbox job must belong to a project or conversation.", 400)
        if not title.strip():
            raise AppError("PTA-M26-JOB-1001", "Sandbox job title is required.", 400)
        if not script_text.strip():
            raise AppError("PTA-M26-JOB-1002", "Sandbox script text is required.", 400)
        if timeout_seconds < 1 or timeout_seconds > 60:
            raise AppError("PTA-M26-JOB-1003", "timeout_seconds must be between 1 and 60.", 400)
        safety_scan = self._scan_script(script_text)
        status = "blocked" if safety_scan["blocked"] else "pending_confirmation"
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            assert uow.project_files is not None
            assert uow.logs is not None
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(project_id) is None:
                    raise AppError("PTA-M26-PROJECT-0404", "Project not found.", 404)
            if conversation_id is not None:
                assert uow.conversations is not None
                if uow.conversations.get_conversation(conversation_id) is None:
                    raise AppError("PTA-M26-CHAT-0404", "Conversation not found.", 404)
            valid_input_ids: list[str] = []
            for file_id in input_file_ids or []:
                item = uow.project_files.get(str(file_id))
                if item is None:
                    raise AppError("PTA-M26-FILE-0404", "Input project file not found.", 404)
                valid_input_ids.append(str(file_id))
            job = uow.python_sandbox_jobs.create(
                project_id=project_id,
                conversation_id=conversation_id,
                title=title,
                script_text=script_text,
                input_file_ids=valid_input_ids,
                timeout_seconds=timeout_seconds,
                status=status,
                metadata={
                    **(metadata or {}),
                    "requires_user_confirmation": True,
                    "safety_scan": safety_scan,
                    "network_disabled_by_policy": True,
                },
            )
            if status == "blocked":
                job = uow.python_sandbox_jobs.mark_finished(
                    str(job["id"]),
                    status="blocked",
                    stdout_text="",
                    stderr_text="Sandbox job blocked by static safety scan before execution.",
                    exit_code=None,
                    safety_scan=safety_scan,
                )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="python_sandbox.job.create",
                actor_type="user",
                target_type="python_sandbox_jobs",
                target_id=str(job["id"]),
                risk_level="yellow" if status == "pending_confirmation" else "red",
                after=job,
                request_id=request_id,
                metadata={"requires_confirmation": True, "blocked": safety_scan["blocked"]},
            )
            uow.commit()
        return {"python_sandbox_job": job, "safety_scan": safety_scan}

    def list_jobs(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            jobs = uow.python_sandbox_jobs.list(project_id=project_id, conversation_id=conversation_id, status=status)
            uow.commit()
        return jobs

    def get_job(self, job_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            assert uow.python_sandbox_files is not None
            job = uow.python_sandbox_jobs.get(job_id)
            if job is None:
                raise AppError("PTA-M26-JOB-0404", "Python sandbox job not found.", 404)
            files = uow.python_sandbox_files.list_by_job(job_id)
            uow.commit()
        return {"python_sandbox_job": job, "python_sandbox_files": files}

    def reject_job(self, *, job_id: str, reason: str = "", request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            assert uow.logs is not None
            before = uow.python_sandbox_jobs.get(job_id)
            if before is None:
                raise AppError("PTA-M26-JOB-0404", "Python sandbox job not found.", 404)
            if before["status"] != "pending_confirmation":
                raise AppError("PTA-M26-JOB-1004", "Only pending sandbox jobs can be rejected.", 400)
            after = uow.python_sandbox_jobs.reject(job_id, reason=reason or "Rejected by user.")
            uow.logs.insert(
                log_type="mutation_log",
                action_type="python_sandbox.job.reject",
                actor_type="user",
                target_type="python_sandbox_jobs",
                target_id=job_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"python_sandbox_job": after}

    def confirm_and_run(self, *, job_id: str, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            assert uow.logs is not None
            job = uow.python_sandbox_jobs.get(job_id)
            if job is None:
                raise AppError("PTA-M26-JOB-0404", "Python sandbox job not found.", 404)
            if job["status"] != "pending_confirmation":
                raise AppError("PTA-M26-JOB-1005", "Only pending sandbox jobs can be confirmed and run.", 400)
            safety_scan = self._scan_script(str(job["script_text"]))
            if safety_scan["blocked"]:
                blocked = uow.python_sandbox_jobs.mark_finished(
                    job_id,
                    status="blocked",
                    stdout_text="",
                    stderr_text="Sandbox job blocked by static safety scan before execution.",
                    exit_code=None,
                    safety_scan=safety_scan,
                )
                uow.logs.insert(
                    log_type="security_log",
                    action_type="python_sandbox.job.block",
                    actor_type="system",
                    target_type="python_sandbox_jobs",
                    target_id=job_id,
                    risk_level="red",
                    before=job,
                    after=blocked,
                    request_id=request_id,
                    metadata={"violations": safety_scan["violations"]},
                )
                uow.commit()
                return {"python_sandbox_job": blocked, "python_sandbox_files": []}
            run_root = self._sandbox_root()
            run_root.mkdir(parents=True, exist_ok=True)
            work_dir = Path(tempfile.mkdtemp(prefix=f"sandbox-{job_id[:8]}-", dir=run_root))
            running = uow.python_sandbox_jobs.mark_running(
                job_id,
                working_dir_ref=str(work_dir),
                safety_scan=safety_scan,
            )
            uow.logs.insert(
                log_type="security_log",
                action_type="python_sandbox.job.confirm_run",
                actor_type="user",
                target_type="python_sandbox_jobs",
                target_id=job_id,
                risk_level="yellow",
                before=job,
                after=running,
                request_id=request_id,
                metadata={"isolated_working_directory": True, "network_disabled_by_policy": True},
            )
            uow.commit()
        stdout_text, stderr_text, exit_code, timed_out = self._run_subprocess(job=job, work_dir=work_dir)
        final_status = "timeout" if timed_out else ("succeeded" if exit_code == 0 else "failed")
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            assert uow.python_sandbox_files is not None
            assert uow.project_files is not None
            assert uow.canvas_states is not None
            assert uow.canvas_tabs is not None
            assert uow.logs is not None
            finished = uow.python_sandbox_jobs.mark_finished(
                job_id,
                status=final_status,
                stdout_text=stdout_text,
                stderr_text=stderr_text,
                exit_code=exit_code,
                safety_scan=safety_scan,
            )
            output_files = self._register_output_files(uow=uow, job=finished, work_dir=work_dir)
            self._upsert_canvas_result(uow=uow, job=finished, files=output_files)
            uow.logs.insert(
                log_type="execution_log",
                action_type="python_sandbox.job.finish",
                actor_type="system",
                target_type="python_sandbox_jobs",
                target_id=job_id,
                risk_level="green" if final_status == "succeeded" else "yellow",
                after={"job": finished, "files": output_files},
                request_id=request_id,
                metadata={"exit_code": exit_code, "timeout": timed_out, "output_file_count": len(output_files)},
            )
            uow.commit()
        return {"python_sandbox_job": finished, "python_sandbox_files": output_files}

    def _scan_script(self, script_text: str) -> dict[str, Any]:
        violations: list[str] = []
        lowered = script_text.lower()
        for fragment in DENIED_TEXT_FRAGMENTS:
            if fragment in lowered:
                violations.append(f"Denied text fragment: {fragment}")
        try:
            tree = ast.parse(script_text)
        except SyntaxError as exc:
            violations.append(f"SyntaxError: {exc.msg}")
            return {"blocked": True, "violations": violations, "policy": "m26_static_ast_and_text_scan"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in DENIED_IMPORT_ROOTS:
                        violations.append(f"Denied import: {root}")
            if isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                if root in DENIED_IMPORT_ROOTS:
                    violations.append(f"Denied import: {root}")
            if isinstance(node, ast.Call):
                name = self._call_name(node.func)
                if name in DENIED_CALL_NAMES:
                    violations.append(f"Denied call: {name}")
        return {"blocked": bool(violations), "violations": violations, "policy": "m26_static_ast_and_text_scan"}

    def _call_name(self, node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            parent = self._call_name(node.value)
            return f"{parent}.{node.attr}" if parent else node.attr
        return ""

    def _sandbox_root(self) -> Path:
        return self._settings.data_dir / "sandbox_runs"

    def _run_subprocess(self, *, job: dict[str, Any], work_dir: Path) -> tuple[str, str, int | None, bool]:
        script_path = work_dir / "main.py"
        script_path.write_text(str(job["script_text"]), encoding="utf-8")
        input_dir = work_dir / "inputs"
        input_dir.mkdir(exist_ok=True)
        (input_dir / "README.txt").write_text(
            "Input files are represented by registered project file metadata in M26. Raw uploaded binaries are not copied by this minimal sandbox.\n",
            encoding="utf-8",
        )
        timeout_seconds = int(job.get("timeout_seconds") or 10)
        env = {"PYTHONIOENCODING": "utf-8", "PYTHONNOUSERSITE": "1"}
        try:
            completed = subprocess.run(
                [sys.executable, "-I", str(script_path)],
                cwd=work_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            return (
                self._clip(completed.stdout),
                self._clip(completed.stderr),
                int(completed.returncode),
                False,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout if isinstance(exc.stdout, str) else ""
            stderr = exc.stderr if isinstance(exc.stderr, str) else ""
            return (self._clip(stdout), self._clip(stderr + "\nSandbox execution timed out."), None, True)

    def _register_output_files(
        self,
        *,
        uow: Any,
        job: dict[str, Any],
        work_dir: Path,
    ) -> list[dict[str, Any]]:
        output_files: list[dict[str, Any]] = []
        for path in sorted(work_dir.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(work_dir).as_posix()
            if relative == "main.py" or relative.startswith("inputs/"):
                continue
            if len(output_files) >= MAX_OUTPUT_FILES:
                break
            size = path.stat().st_size
            checksum = self._sha256(path)
            mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            role = self._file_role(path, mime_type)
            preview = self._preview(path)
            project_file = uow.project_files.create(
                project_id=job.get("project_id"),
                conversation_id=job.get("conversation_id"),
                display_name=path.name,
                original_filename=path.name,
                file_kind="sandbox_output",
                mime_type=mime_type,
                size_bytes=size,
                checksum_sha256=checksum,
                storage_ref=f"sandbox://{job['id']}/{relative}",
                storage_status="stored",
                content_summary=f"Python sandbox generated {path.name} for job {job['title']}.",
                text_excerpt=preview,
                context_enabled=False,
                metadata={"raw_binary_stored_in_db": False, "python_sandbox_job_id": job["id"], "relative_path": relative},
            )
            output_file = uow.python_sandbox_files.create(
                job_id=str(job["id"]),
                project_file_id=str(project_file["id"]),
                file_role=role,
                display_name=path.name,
                relative_path=relative,
                mime_type=mime_type,
                size_bytes=size,
                checksum_sha256=checksum,
                content_preview=preview,
                metadata={"project_file_id": project_file["id"], "storage_ref": project_file["storage_ref"]},
            )
            output_files.append(output_file)
        return output_files

    def _upsert_canvas_result(self, *, uow: Any, job: dict[str, Any], files: list[dict[str, Any]]) -> None:
        owner_type = "project" if job.get("project_id") else "conversation"
        owner_id = str(job.get("project_id") or job.get("conversation_id"))
        state = uow.canvas_states.ensure(owner_type=owner_type, owner_id=owner_id, metadata={"created_by": "m26_python_sandbox"})
        content = (
            f"Python sandbox: {job['title']}\n"
            f"Status: {job['status']}\n"
            f"Exit code: {job.get('exit_code')}\n"
            f"Stdout:\n{job.get('stdout_text') or ''}\n"
            f"Stderr:\n{job.get('stderr_text') or ''}\n"
            f"Generated files: {len(files)}"
        )
        tab_key = f"sandbox-{str(job['id'])[:8]}"
        uow.canvas_tabs.upsert(
            canvas_state_id=str(state["id"]),
            tab_key=tab_key,
            title=f"Sandbox {str(job['id'])[:8]}",
            tab_kind="python_result",
            source_type="python_sandbox_job",
            source_id=str(job["id"]),
            content_snapshot=self._clip(content),
            sort_order=30,
            is_pinned=False,
            metadata={"status": job["status"], "output_file_count": len(files)},
        )
        uow.canvas_states.set_active_tab(str(state["id"]), active_tab_key=tab_key)

    def _file_role(self, path: Path, mime_type: str) -> str:
        suffix = path.suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".svg", ".webp"}:
            return "chart"
        if suffix in {".csv", ".tsv", ".xlsx"}:
            return "table"
        if mime_type.startswith("text/") or suffix in {".json", ".md", ".txt"}:
            return "output"
        return "artifact"

    def _preview(self, path: Path) -> str:
        if path.stat().st_size > MAX_OUTPUT_FILE_BYTES:
            return "Output file is larger than preview limit."
        try:
            return self._clip(path.read_text(encoding="utf-8", errors="replace"), limit=MAX_PREVIEW_CHARS)
        except OSError:
            return "Output file preview unavailable."

    def _sha256(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _clip(self, text: str, *, limit: int = MAX_CAPTURE_CHARS) -> str:
        if len(text) <= limit:
            return text
        return text[:limit] + "\n...[truncated]"

    def cleanup_old_work_dirs(self, *, keep_latest: int = 50) -> int:
        root = self._sandbox_root()
        if not root.exists():
            return 0
        dirs = sorted([path for path in root.iterdir() if path.is_dir()], key=lambda item: item.stat().st_mtime, reverse=True)
        removed = 0
        for item in dirs[max(0, keep_latest):]:
            shutil.rmtree(item, ignore_errors=True)
            removed += 1
        return removed
