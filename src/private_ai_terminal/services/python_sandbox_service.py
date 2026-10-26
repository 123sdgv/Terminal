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
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.capability_runtime_bridge_service import CapabilityRuntimeBridgeService
from private_ai_terminal.services.request_scope_service import RequestScopeService
from private_ai_terminal.sandbox.contracts import (
    CPU_LIMIT_SECONDS, MEMORY_LIMIT_BYTES, MAX_OUTPUT_FILE_BYTES, MAX_OUTPUT_FILES,
    MAX_TOTAL_OUTPUT_BYTES, SANDBOX_POLICY_VERSION, build_execution_plan, public_contract,
    runner_source_sha256, verify_execution_plan,
)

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
            "sandbox01_contract": public_contract(),
            "m26_boundaries": {
                "requires_user_confirmation": True,
                "network_disabled_by_policy": True,
                "isolated_working_directory": True,
                "arbitrary_pip_install": False,
                "raw_host_environment_injected": False,
                "canvas_executes_code": False,
                "trusted_context_receipt": "run01_space_turn_model_bound",
                "successful_result_auto_granted": False,
                "legacy_execution_context_eligible": False,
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
            input_records: list[dict[str, Any]] = []
            for file_id in input_file_ids or []:
                item = uow.project_files.get(str(file_id))
                if item is None:
                    raise AppError("PTA-M26-FILE-0404", "Input project file not found.", 404)
                valid_input_ids.append(str(file_id))
                input_records.append(item)
            owner = {"project_id": project_id, "conversation_id": conversation_id}
            execution_plan = build_execution_plan(
                script_text=script_text,
                timeout_seconds=timeout_seconds,
                owner=owner,
                inputs=input_records,
                safety_scan=safety_scan,
            )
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
                    "sandbox_policy_version": SANDBOX_POLICY_VERSION,
                    "sandbox_execution_plan": execution_plan,
                    "execution_plan_sha256": execution_plan["execution_plan_sha256"],
                    "script_sha256": execution_plan["script_sha256"],
                    "runner_source_sha256": execution_plan["runner_source_sha256"],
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

    def confirm_and_run(
        self,
        *,
        job_id: str,
        space_id: str | None = None,
        turn_id: str | None = None,
        model_instance_id: str | None = None,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        receipt_values = (space_id, turn_id, model_instance_id)
        receipt_requested = any(value is not None for value in receipt_values)
        if receipt_requested and not all(value and str(value).strip() for value in receipt_values):
            raise AppError(
                "PTA-RUN01-SANDBOX-1000",
                "space_id, turn_id, and model_instance_id must be supplied together.",
                400,
            )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            job = uow.python_sandbox_jobs.get(job_id)
            uow.commit()
        if job is None:
            raise AppError("PTA-M26-JOB-0404", "Python sandbox job not found.", 404)
        if job["status"] != "pending_confirmation":
            raise AppError("PTA-M26-JOB-1005", "Only pending sandbox jobs can be confirmed and run.", 400)

        plan = dict((job.get("metadata") or {}).get("sandbox_execution_plan") or {})
        input_records = self._load_input_records(job)
        owner = {"project_id": job.get("project_id"), "conversation_id": job.get("conversation_id")}
        current_scan = self._scan_script(str(job["script_text"]))
        plan_ok, plan_receipt = verify_execution_plan(
            plan=plan,
            script_text=str(job["script_text"]),
            timeout_seconds=int(job.get("timeout_seconds") or 10),
            owner=owner,
            inputs=input_records,
            safety_scan=current_scan,
        )
        if not plan_ok:
            raise AppError(
                "PTA-SANDBOX01-PLAN-0409",
                "Sandbox execution plan no longer matches the prepared code, inputs, owner, policy, or runner.",
                409,
                details=plan_receipt,
            )

        invocation: dict[str, Any] | None = None
        if receipt_requested:
            assert space_id is not None and turn_id is not None and model_instance_id is not None
            if request_context is None:
                raise AppError("PTA-RUN01-SANDBOX-0401", "Trusted request context is required.", 401)
            RequestScopeService(self._settings).assert_space_access(request_context, space_id, mutation=True)
            owner_space_id = self._resolve_job_space(job)
            if owner_space_id is None:
                raise AppError(
                    "PTA-RUN01-SANDBOX-0403",
                    "Trusted sandbox execution requires the job owner to be bound to a Space.",
                    403,
                )
            if owner_space_id != space_id:
                raise AppError(
                    "PTA-RUN01-SANDBOX-0403",
                    "Sandbox execution Space does not match the job owner Space.",
                    403,
                    details={"owner_space_id": owner_space_id, "requested_space_id": space_id},
                )
            invocation = CapabilityRuntimeBridgeService(self._settings).start(
                capability_key="python_sandbox",
                space_id=space_id,
                turn_id=turn_id,
                model_instance_id=model_instance_id,
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                input_data={
                    "operation": "python_sandbox.execute",
                    "job_id": job_id,
                    "script_sha256": hashlib.sha256(str(job["script_text"]).encode("utf-8")).hexdigest(),
                    "input_file_count": len(job.get("input_file_ids") or []),
                    "timeout_seconds": int(job.get("timeout_seconds") or 10),
                },
                metadata={"source_type": "python_sandbox_job", "source_id": job_id},
            )
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.python_sandbox_jobs is not None
                job = uow.python_sandbox_jobs.link_capability_receipt(
                    job_id, invocation_id=str(invocation["id"])
                )
                uow.commit()

        safety_scan = current_scan
        if safety_scan["blocked"]:
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.python_sandbox_jobs is not None
                assert uow.logs is not None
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
            receipt_bundle = None
            if invocation is not None:
                receipt_bundle = CapabilityRuntimeBridgeService(self._settings).finish(
                    invocation_id=str(invocation["id"]),
                    status="blocked",
                    output_data={"status": "blocked", "violation_count": len(safety_scan["violations"])},
                    error_code="PTA-M26-SAFETY-0403",
                    error_message="Sandbox job was blocked by the static safety scan.",
                )
            return {
                "python_sandbox_job": blocked,
                "python_sandbox_files": [],
                "capability_invocation": receipt_bundle["capability_invocation"] if receipt_bundle else None,
                "capability_context_result": None,
                "receipt_mode": "unified" if invocation is not None else "legacy_untrusted",
            }

        work_dir: Path | None = None
        try:
            run_root = self._sandbox_root()
            run_root.mkdir(parents=True, exist_ok=True)
            work_dir = Path(tempfile.mkdtemp(prefix=f"sandbox-{job_id[:8]}-", dir=run_root))
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.python_sandbox_jobs is not None
                assert uow.logs is not None
                running = uow.python_sandbox_jobs.mark_running(
                    job_id,
                    working_dir_ref=str(work_dir),
                    safety_scan=safety_scan,
                )
                uow.logs.insert(
                    log_type="security_log",
                    action_type="python_sandbox.job.confirm_run",
                    actor_type=request_context.actor_type if request_context else "user",
                    target_type="python_sandbox_jobs",
                    target_id=job_id,
                    risk_level="yellow",
                    before=job,
                    after=running,
                    request_id=request_id,
                    metadata={
                        "isolated_working_directory": True,
                        "network_disabled_by_policy": True,
                        "receipt_mode": "unified" if invocation is not None else "legacy_untrusted",
                        "sandbox_policy_version": SANDBOX_POLICY_VERSION,
                        "execution_plan_sha256": plan["execution_plan_sha256"],
                        "runner_source_sha256": runner_source_sha256(),
                    },
                )
                uow.commit()
            stdout_text, stderr_text, exit_code, timed_out = self._run_subprocess(job=job, work_dir=work_dir)
            final_status = "timeout" if timed_out else ("succeeded" if exit_code == 0 else "failed")
            runtime_error: Exception | None = None
        except Exception as exc:  # defensive finalization of the durable receipt
            stdout_text = ""
            stderr_text = self._clip(f"Sandbox runtime failed before completion: {type(exc).__name__}: {exc}")
            exit_code = None
            timed_out = False
            final_status = "failed"
            runtime_error = exc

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
            output_files = (
                self._register_output_files(uow=uow, job=finished, work_dir=work_dir)
                if work_dir is not None
                else []
            )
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
                metadata={
                    "exit_code": exit_code,
                    "timeout": timed_out,
                    "output_file_count": len(output_files),
                    "receipt_mode": "unified" if invocation is not None else "legacy_untrusted",
                },
            )
            uow.commit()

        receipt_bundle = None
        if invocation is not None:
            bridge_status = "succeeded" if final_status == "succeeded" else "failed"
            receipt_bundle = CapabilityRuntimeBridgeService(self._settings).finish(
                invocation_id=str(invocation["id"]),
                status=bridge_status,
                output_data={
                    "status": final_status,
                    "exit_code": exit_code,
                    "timeout": timed_out,
                    "output_file_count": len(output_files),
                    "stdout_chars": len(stdout_text),
                    "stderr_chars": len(stderr_text),
                },
                error_code=("PTA-M26-TIMEOUT-0408" if timed_out else "PTA-M26-RUNTIME-0500")
                if bridge_status == "failed"
                else None,
                error_message=stderr_text[:500] if bridge_status == "failed" else None,
                source_type="python_sandbox_job" if bridge_status == "succeeded" else None,
                source_id=job_id if bridge_status == "succeeded" else None,
                source_version_id=str(finished.get("finished_at") or finished.get("updated_at") or "executed"),
                context_text=self._build_capability_context_text(finished, output_files)
                if bridge_status == "succeeded"
                else None,
                context={
                    "job_id": job_id,
                    "title": finished["title"],
                    "status": finished["status"],
                    "exit_code": finished.get("exit_code"),
                    "output_files": [
                        {
                            "id": item["id"],
                            "display_name": item["display_name"],
                            "checksum_sha256": item["checksum_sha256"],
                            "size_bytes": item["size_bytes"],
                        }
                        for item in output_files
                    ],
                }
                if bridge_status == "succeeded"
                else None,
                metadata={
                    "adapter": "PythonSandboxService",
                    "sandbox_policy_version": SANDBOX_POLICY_VERSION,
                    "execution_plan_sha256": plan["execution_plan_sha256"],
                    "runner_source_sha256": runner_source_sha256(),
                    "os_grade_isolation_complete": False,
                    "network_disabled_by_policy": True,
                    "hard_resource_limits": public_contract()["platform_attestation"]["hard_resource_limits"],
                },
            )
            result = receipt_bundle.get("capability_context_result")
            if result is not None:
                with SQLiteUnitOfWork(self._settings.database_path) as uow:
                    assert uow.python_sandbox_jobs is not None
                    finished = uow.python_sandbox_jobs.link_context_result(job_id, str(result["id"]))
                    uow.commit()

        response = {
            "python_sandbox_job": finished,
            "python_sandbox_files": output_files,
            "capability_invocation": receipt_bundle["capability_invocation"] if receipt_bundle else None,
            "capability_context_result": receipt_bundle.get("capability_context_result") if receipt_bundle else None,
            "receipt_mode": "unified" if invocation is not None else "legacy_untrusted",
        }
        if runtime_error is not None:
            return response
        return response

    def _load_input_records(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.project_files is not None
            for file_id in job.get("input_file_ids") or []:
                item = uow.project_files.get(str(file_id))
                if item is None:
                    raise AppError("PTA-SANDBOX01-INPUT-0409", "Prepared sandbox input file is missing.", 409)
                records.append(item)
            uow.commit()
        return records

    def _resolve_job_space(self, job: dict[str, Any]) -> str | None:
        conversation_space: str | None = None
        project_space: str | None = None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            if job.get("conversation_id"):
                assert uow.conversations is not None
                conversation = uow.conversations.get_conversation(str(job["conversation_id"]))
                if conversation is None:
                    raise AppError("PTA-M26-CHAT-0404", "Conversation not found.", 404)
                conversation_space = str(conversation["space_id"])
            if job.get("project_id"):
                assert uow.projects is not None
                project = uow.projects.get(str(job["project_id"]))
                if project is None:
                    raise AppError("PTA-M26-PROJECT-0404", "Project not found.", 404)
                project_space = str(project["default_space_id"]) if project.get("default_space_id") else None
            uow.commit()
        if conversation_space and project_space and conversation_space != project_space:
            raise AppError(
                "PTA-RUN01-SANDBOX-0403",
                "Sandbox project and conversation belong to different Spaces.",
                403,
            )
        return conversation_space or project_space

    def _build_capability_context_text(
        self, job: dict[str, Any], files: list[dict[str, Any]]
    ) -> str:
        output_names = ", ".join(str(item.get("display_name")) for item in files[:20]) or "none"
        return (
            f"Python sandbox result: {job['title']}\n"
            f"Status: {job['status']}; exit_code={job.get('exit_code')}.\n"
            "Boundary: this is a frozen result from a succeeded, explicitly selected Python Sandbox "
            "capability invocation. It does not grant file, network, memory, Notebook, Room, Project, "
            "shell, or operating-system permissions.\n"
            f"Stdout: {job.get('stdout_text') or 'empty'}\n"
            f"Stderr: {job.get('stderr_text') or 'empty'}\n"
            f"Generated files: {output_names}"
        )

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
        env = {
            "PYTHONIOENCODING": "utf-8",
            "PYTHONNOUSERSITE": "1",
            "PYTHONUTF8": "1",
            "PATH": str(Path(sys.executable).resolve().parent),
        }
        runner_path = Path(__file__).resolve().parents[1] / "sandbox" / "runner.py"
        try:
            completed = subprocess.run(
                [
                    sys.executable, "-I", str(runner_path), str(script_path), str(work_dir),
                    str(min(timeout_seconds, CPU_LIMIT_SECONDS)), str(MEMORY_LIMIT_BYTES), str(MAX_TOTAL_OUTPUT_BYTES),
                ],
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
        total_output_bytes = 0
        resolved_root = work_dir.resolve()
        for path in sorted(work_dir.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                path.resolve().relative_to(resolved_root)
            except ValueError:
                continue
            relative = path.relative_to(work_dir).as_posix()
            if relative == "main.py" or relative.startswith("inputs/"):
                continue
            if len(output_files) >= MAX_OUTPUT_FILES:
                break
            size = path.stat().st_size
            if size > MAX_OUTPUT_FILE_BYTES or total_output_bytes + size > MAX_TOTAL_OUTPUT_BYTES:
                continue
            total_output_bytes += size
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
