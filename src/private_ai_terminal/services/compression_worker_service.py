"""M16 compression worker orchestration with safe validation and downgrade."""

from __future__ import annotations

import concurrent.futures
import json
from collections.abc import Callable
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.compression_downgrade_service import CompressionDowngradeService
from private_ai_terminal.services.compression_schema_service import (
    COMPRESSION_RUNTIME_ROLES,
    COMPRESSION_TASK_TYPES,
    CompressionSchemaService,
)


class CompressionWorkerService:
    """Configures and runs compression_worker slots without granting core permissions."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._schema = CompressionSchemaService()
        self._downgrade = CompressionDowngradeService()

    def create_config(
        self,
        *,
        model_instance_id: str,
        config_key: str,
        name: str,
        runtime_role: str,
        task_type: str,
        prompt_template: str = "",
        output_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 600,
        timeout_seconds: float = 25.0,
        fallback_strategy: str = "skip_compression",
        enabled: bool = True,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_config_input(
            config_key=config_key,
            name=name,
            runtime_role=runtime_role,
            task_type=task_type,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            assert uow.compression_configs is not None
            assert uow.audit_logs is not None
            model = uow.model_instances.get(model_instance_id)
            if model is None:
                raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
            self._require_compression_worker(model)
            config = uow.compression_configs.create(
                model_instance_id=model_instance_id,
                config_key=config_key.strip(),
                name=name.strip(),
                runtime_role=runtime_role,
                task_type=task_type,
                provider_name=str(model["provider_name"]),
                upstream_model_id=str(model["upstream_model_id"]),
                prompt_template=prompt_template,
                output_schema=output_schema or self.default_output_schema(task_type),
                temperature=temperature,
                max_tokens=max_tokens,
                timeout_seconds=timeout_seconds,
                json_repair_limit=1,
                fallback_strategy=fallback_strategy,
                enabled=enabled,
                metadata=metadata or {"non_thinking_prompt": True},
            )
            uow.audit_logs.insert_event(
                log_type="local_compression_call_log",
                action_type="compression_config_create",
                event_name="compression.config.created.v1",
                actor_type="system",
                target_type="local_compression_configs",
                target_id=str(config["id"]),
                risk_level="green",
                status="success",
                request_id=request_id,
                after=config,
            )
            uow.commit()
        return config

    def list_configs(
        self,
        *,
        include_disabled: bool = False,
        runtime_role: str | None = None,
        task_type: str | None = None,
        model_instance_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.compression_configs is not None
            configs = uow.compression_configs.list(
                include_disabled=include_disabled,
                runtime_role=runtime_role,
                task_type=task_type,
                model_instance_id=model_instance_id,
            )
            uow.commit()
        return {"compression_configs": configs}

    def get_config(self, config_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.compression_configs is not None
            config = uow.compression_configs.get(config_id)
            uow.commit()
        if config is None:
            raise AppError("PTA-M16-CONFIG-0404", "Compression config not found.", 404)
        return config

    def update_config(self, config_id: str, patch: dict[str, Any], *, request_id: str | None = None) -> dict[str, Any]:
        safe_patch = {key: value for key, value in patch.items() if value is not None}
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.compression_configs is not None
            assert uow.audit_logs is not None
            before = uow.compression_configs.require(config_id)
            after = uow.compression_configs.update(
                config_id,
                name=safe_patch.get("name"),
                prompt_template=safe_patch.get("prompt_template"),
                output_schema=safe_patch.get("output_schema"),
                temperature=safe_patch.get("temperature"),
                max_tokens=safe_patch.get("max_tokens"),
                timeout_seconds=safe_patch.get("timeout_seconds"),
                fallback_strategy=safe_patch.get("fallback_strategy"),
                enabled=safe_patch.get("enabled"),
                metadata=safe_patch.get("metadata"),
            )
            uow.audit_logs.insert_event(
                log_type="local_compression_call_log",
                action_type="compression_config_update",
                event_name="compression.config.updated.v1",
                actor_type="system",
                target_type="local_compression_configs",
                target_id=config_id,
                risk_level="green",
                status="success",
                request_id=request_id,
                before=before,
                after=after,
            )
            uow.commit()
        return after

    def preflight_config_create(
        self,
        *,
        model_instance_id: str,
        config_key: str,
        name: str,
        runtime_role: str,
        task_type: str,
        prompt_template: str = "",
        output_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 600,
        timeout_seconds: float = 25.0,
        fallback_strategy: str = "skip_compression",
        enabled: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_config_input(
            config_key=config_key,
            name=name,
            runtime_role=runtime_role,
            task_type=task_type,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            model = uow.model_instances.get(model_instance_id)
            uow.commit()
        if model is None:
            raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
        self._require_compression_worker(model)
        return {
            "model_instance_id": model_instance_id,
            "config_key": config_key.strip(),
            "name": name.strip(),
            "runtime_role": runtime_role,
            "task_type": task_type,
            "prompt_template": prompt_template,
            "output_schema": output_schema or self.default_output_schema(task_type),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout_seconds": timeout_seconds,
            "fallback_strategy": fallback_strategy,
            "enabled": bool(enabled),
            "metadata": metadata or {"non_thinking_prompt": True},
        }

    def preflight_config_update(self, config_id: str, patch: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        before = self.get_config(config_id)
        safe_patch = {key: value for key, value in patch.items() if value is not None}
        merged = {**before, **safe_patch}
        self._validate_config_input(
            config_key=str(before["config_key"]),
            name=str(merged["name"]),
            runtime_role=str(before["runtime_role"]),
            task_type=str(before["task_type"]),
            temperature=float(merged["temperature"]),
            max_tokens=int(merged["max_tokens"]),
            timeout_seconds=float(merged["timeout_seconds"]),
        )
        return before, safe_patch

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        action_type = str(item.get("action_type") or "")
        payload = dict(item.get("apply_payload") or {})
        actor_type = str(pending.get("proposed_by_actor_type") or "system")
        actor_id = pending.get("proposed_by_actor_id")
        assert uow.compression_configs is not None
        assert uow.model_instances is not None
        assert uow.audit_logs is not None
        if action_type == "compression_config.create":
            self._validate_config_input(
                config_key=str(payload.get("config_key") or ""),
                name=str(payload.get("name") or ""),
                runtime_role=str(payload.get("runtime_role") or ""),
                task_type=str(payload.get("task_type") or ""),
                temperature=float(payload.get("temperature", 0.0)),
                max_tokens=int(payload.get("max_tokens", 600)),
                timeout_seconds=float(payload.get("timeout_seconds", 25.0)),
            )
            model_instance_id = str(payload.get("model_instance_id") or "")
            model = uow.model_instances.get(model_instance_id)
            if model is None:
                raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
            self._require_compression_worker(model)
            config = uow.compression_configs.create(
                model_instance_id=model_instance_id,
                config_key=str(payload["config_key"]).strip(),
                name=str(payload["name"]).strip(),
                runtime_role=str(payload["runtime_role"]),
                task_type=str(payload["task_type"]),
                provider_name=str(model["provider_name"]),
                upstream_model_id=str(model["upstream_model_id"]),
                prompt_template=str(payload.get("prompt_template") or ""),
                output_schema=dict(payload.get("output_schema") or self.default_output_schema(str(payload["task_type"]))),
                temperature=float(payload.get("temperature", 0.0)),
                max_tokens=int(payload.get("max_tokens", 600)),
                timeout_seconds=float(payload.get("timeout_seconds", 25.0)),
                json_repair_limit=1,
                fallback_strategy=str(payload.get("fallback_strategy") or "skip_compression"),
                enabled=bool(payload.get("enabled", True)),
                metadata=dict(payload.get("metadata") or {"non_thinking_prompt": True}),
            )
            uow.audit_logs.insert_event(
                log_type="local_compression_call_log",
                action_type="compression_config_create",
                event_name="compression.config.created.v2",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="local_compression_configs",
                target_id=str(config["id"]),
                risk_level="yellow",
                status="success",
                request_id=pending.get("request_id"),
                after=config,
                metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"},
            )
            return {"applied": True, "framework": action_type, "compression_config": config}
        if action_type == "compression_config.update":
            config_id = str(payload.get("config_id") or item.get("target_id") or "")
            before = uow.compression_configs.get(config_id)
            if before is None:
                raise AppError("PTA-M16-CONFIG-0404", "Compression config not found.", 404)
            if dict(item.get("before") or {}) != before:
                raise AppError("PTA-PENDING-STALE-0409", "Compression configuration changed after proposal.", 409)
            patch = dict(payload.get("patch") or {})
            safe_patch = {key: value for key, value in patch.items() if value is not None}
            merged = {**before, **safe_patch}
            self._validate_config_input(
                config_key=str(before["config_key"]),
                name=str(merged["name"]),
                runtime_role=str(before["runtime_role"]),
                task_type=str(before["task_type"]),
                temperature=float(merged["temperature"]),
                max_tokens=int(merged["max_tokens"]),
                timeout_seconds=float(merged["timeout_seconds"]),
            )
            after = uow.compression_configs.update(
                config_id,
                name=safe_patch.get("name"),
                prompt_template=safe_patch.get("prompt_template"),
                output_schema=safe_patch.get("output_schema"),
                temperature=safe_patch.get("temperature"),
                max_tokens=safe_patch.get("max_tokens"),
                timeout_seconds=safe_patch.get("timeout_seconds"),
                fallback_strategy=safe_patch.get("fallback_strategy"),
                enabled=safe_patch.get("enabled"),
                metadata=safe_patch.get("metadata"),
            )
            uow.audit_logs.insert_event(
                log_type="local_compression_call_log",
                action_type="compression_config_update",
                event_name="compression.config.updated.v2",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="local_compression_configs",
                target_id=config_id,
                risk_level="yellow",
                status="success",
                request_id=pending.get("request_id"),
                before=before,
                after=after,
                metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"},
            )
            return {"applied": True, "framework": action_type, "compression_config": after}
        raise AppError("PTA-PENDING-1004", "No compression configuration applier exists for this change type.", 501)

    def run_task(
        self,
        *,
        config_id: str,
        input_payload: dict[str, Any],
        source_refs: list[str] | None = None,
        raw_output_text: str | None = None,
        provider_call: Callable[[], str] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        config = self.get_config(config_id)
        if not config["enabled"]:
            raise AppError("PTA-M16-CONFIG-1001", "Compression config is disabled.", 409)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            model = uow.model_instances.get(str(config["model_instance_id"]))
            uow.commit()
        if model is None:
            raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
        self._require_compression_worker(model)
        input_token_estimate = self._estimate_tokens(json.dumps(input_payload, ensure_ascii=False))
        task = self._create_started_task(
            config=config,
            input_payload=input_payload,
            source_refs=source_refs or [],
            input_token_estimate=input_token_estimate,
            request_id=request_id,
        )
        raw, timeout = self._obtain_output(
            raw_output_text=raw_output_text,
            provider_call=provider_call,
            timeout_seconds=float(config["timeout_seconds"]),
        )
        if timeout:
            return self._finish_downgraded(
                task=task,
                config=config,
                reason="timeout",
                validation_report={"reject_reason": "timeout", "reliable": False},
                output={},
                repair_attempts=0,
                request_id=request_id,
                action_type="compression_timeout",
            )
        if raw is None:
            raw = "{}"
        parsed, repairs, parse_error = self._schema.parse_with_single_repair(raw, repair_limit=int(config["json_repair_limit"]))
        if repairs:
            self._log_event(
                action_type="compression_json_repair",
                task_id=str(task["id"]),
                config=config,
                status="success" if parsed is not None else "failure",
                request_id=request_id,
                output_data={"repair_attempts": repairs, "parse_error": parse_error},
            )
        if parse_error is not None or parsed is None:
            reason = "think_output_forbidden" if parse_error == "think_output_forbidden" else parse_error or "invalid_json"
            return self._finish_downgraded(
                task=task,
                config=config,
                reason=reason,
                validation_report={"reject_reason": reason, "reliable": False},
                output={},
                repair_attempts=repairs,
                request_id=request_id,
                action_type="compression_schema_reject",
            )
        output, report = self._schema.validate(
            task_type=str(config["task_type"]),
            parsed_output=parsed,
            source_refs=source_refs or [],
        )
        if not report.get("schema_valid"):
            return self._finish_downgraded(
                task=task,
                config=config,
                reason=str(report.get("reject_reason") or "schema_reject"),
                validation_report=report,
                output={},
                repair_attempts=repairs,
                request_id=request_id,
                action_type="compression_schema_reject",
            )
        output_tokens = self._estimate_tokens(json.dumps(output, ensure_ascii=False))
        saved_tokens = max(0, input_token_estimate - output_tokens)
        status = "repaired" if repairs else "success"
        finished = self._finish_task(
            task_id=str(task["id"]),
            config=config,
            status=status,
            repair_attempts=repairs,
            downgraded=False,
            downgrade_reason="",
            output=output,
            validation_report=report,
            output_token_estimate=output_tokens,
            saved_token_estimate=saved_tokens,
            metadata={"entered_final_context": True},
        )
        self._log_event(
            action_type="compression_task_output",
            task_id=str(finished["id"]),
            config=config,
            status="success",
            request_id=request_id,
            output_data={
                "status": finished["status"],
                "repair_attempts": finished["repair_attempts"],
                "downgraded": finished["downgraded"],
                "input_token_estimate": finished["input_token_estimate"],
                "output_token_estimate": finished["output_token_estimate"],
                "saved_token_estimate": finished["saved_token_estimate"],
            },
        )
        self._log_event(
            action_type="compression_context_include",
            task_id=str(finished["id"]),
            config=config,
            status="success",
            request_id=request_id,
            output_data={"entered_final_context": True},
        )
        return {"compression_task": finished, "output": output, "validation_report": report}

    def default_output_schema(self, task_type: str) -> dict[str, Any]:
        return {"task_type": task_type, "json_only": True, "no_think": True, "repair_limit": 1}

    def _create_started_task(
        self,
        *,
        config: dict[str, Any],
        input_payload: dict[str, Any],
        source_refs: list[str],
        input_token_estimate: int,
        request_id: str | None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.compression_tasks is not None
            assert uow.audit_logs is not None
            task = uow.compression_tasks.create(
                config_id=str(config["id"]),
                model_instance_id=str(config["model_instance_id"]),
                runtime_role=str(config["runtime_role"]),
                task_type=str(config["task_type"]),
                input_payload=input_payload,
                input_token_estimate=input_token_estimate,
                source_refs=source_refs,
                fallback_strategy=str(config["fallback_strategy"]),
                status="started",
                metadata={"non_thinking_prompt": True},
            )
            uow.audit_logs.insert_event(
                log_type="local_compression_call_log",
                action_type="compression_task_start",
                event_name="compression.task.started.v1",
                actor_type="system",
                target_type="compression_task_records",
                target_id=str(task["id"]),
                risk_level="green",
                status="success",
                request_id=request_id,
                input_data={"config_id": config["id"], "task_type": config["task_type"], "source_refs": source_refs},
            )
            uow.commit()
        return task

    def _finish_downgraded(
        self,
        *,
        task: dict[str, Any],
        config: dict[str, Any],
        reason: str,
        validation_report: dict[str, Any],
        output: dict[str, Any],
        repair_attempts: int,
        request_id: str | None,
        action_type: str,
    ) -> dict[str, Any]:
        decision = self._downgrade.choose(reason=reason, configured_strategy=str(config["fallback_strategy"]), details=validation_report)
        status = "timeout" if reason == "timeout" else "downgraded"
        output_tokens = self._estimate_tokens(json.dumps(output, ensure_ascii=False)) if output else 0
        finished = self._finish_task(
            task_id=str(task["id"]),
            config=config,
            status=status,
            repair_attempts=repair_attempts,
            downgraded=True,
            downgrade_reason=str(decision["downgrade_reason"]),
            output=output,
            validation_report={**validation_report, "reliable": False, "downgrade": decision},
            output_token_estimate=output_tokens,
            saved_token_estimate=0,
            metadata={"entered_final_context": False},
        )
        self._log_event(
            action_type=action_type,
            task_id=str(finished["id"]),
            config=config,
            status="failure",
            request_id=request_id,
            error_code=str(decision["downgrade_reason"]),
            output_data={"validation_report": validation_report, "downgrade": decision},
        )
        self._log_event(
            action_type="compression_downgrade",
            task_id=str(finished["id"]),
            config=config,
            status="success",
            request_id=request_id,
            output_data=decision,
        )
        self._log_event(
            action_type="compression_context_exclude",
            task_id=str(finished["id"]),
            config=config,
            status="success",
            request_id=request_id,
            output_data={"entered_final_context": False, "downgrade_reason": decision["downgrade_reason"]},
        )
        return {"compression_task": finished, "output": output, "validation_report": finished["validation_report_json"]}

    def _finish_task(
        self,
        *,
        task_id: str,
        config: dict[str, Any],
        status: str,
        repair_attempts: int,
        downgraded: bool,
        downgrade_reason: str,
        output: dict[str, Any],
        validation_report: dict[str, Any],
        output_token_estimate: int,
        saved_token_estimate: int,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.compression_tasks is not None
            finished = uow.compression_tasks.finish(
                task_id,
                status=status,
                repair_attempts=repair_attempts,
                downgraded=downgraded,
                downgrade_reason=downgrade_reason,
                fallback_strategy=str(config["fallback_strategy"]),
                output=output,
                validation_report=validation_report,
                output_token_estimate=output_token_estimate,
                saved_token_estimate=saved_token_estimate,
                metadata=metadata,
            )
            uow.commit()
        return finished

    def _obtain_output(
        self,
        *,
        raw_output_text: str | None,
        provider_call: Callable[[], str] | None,
        timeout_seconds: float,
    ) -> tuple[str | None, bool]:
        if raw_output_text is not None:
            return raw_output_text, False
        if provider_call is None:
            return "{}", False
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(provider_call)
        try:
            return str(future.result(timeout=timeout_seconds)), False
        except concurrent.futures.TimeoutError:
            future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            return None, True
        finally:
            if not future.cancelled() and future.done():
                executor.shutdown(wait=False, cancel_futures=True)

    def _log_event(
        self,
        *,
        action_type: str,
        task_id: str,
        config: dict[str, Any],
        status: str,
        request_id: str | None,
        output_data: dict[str, Any] | None = None,
        error_code: str | None = None,
    ) -> None:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="local_compression_call_log",
                action_type=action_type,
                event_name=f"compression.{action_type}.v1",
                actor_type="system",
                target_type="compression_task_records",
                target_id=task_id,
                provider=str(config.get("provider_name") or ""),
                risk_level="green",
                status=status,
                error_code=error_code,
                request_id=request_id,
                output_data=output_data or {},
            )
            uow.commit()

    def _require_compression_worker(self, model: dict[str, Any]) -> None:
        if str(model.get("system_identity_type")) != "compression_worker":
            raise AppError("PTA-M16-MODEL-1001", "Compression configs require system_identity_type=compression_worker.", 400)
        if model.get("core_ai_binding") is not None:
            raise AppError("PTA-M16-MODEL-1002", "Compression workers cannot carry core_ai_binding.", 400)

    def _validate_config_input(
        self,
        *,
        config_key: str,
        name: str,
        runtime_role: str,
        task_type: str,
        temperature: float,
        max_tokens: int,
        timeout_seconds: float,
    ) -> None:
        if not config_key.strip() or not name.strip():
            raise AppError("PTA-M16-CONFIG-1000", "Config key and name are required.", 400)
        if runtime_role not in COMPRESSION_RUNTIME_ROLES:
            raise AppError("PTA-M16-CONFIG-1002", "Invalid compression runtime_role.", 400)
        if task_type not in COMPRESSION_TASK_TYPES:
            raise AppError("PTA-M16-CONFIG-1003", "Invalid compression task_type.", 400)
        if temperature < 0 or max_tokens <= 0 or timeout_seconds <= 0:
            raise AppError("PTA-M16-CONFIG-1004", "Invalid compression numeric settings.", 400)

    def _estimate_tokens(self, content: str) -> int:
        if not content:
            return 0
        return max(1, (len(content) + 3) // 4)
