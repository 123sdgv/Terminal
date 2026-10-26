"""V42 SKILL-01 trusted, contract-only Skill workflow preparation."""

from __future__ import annotations

import hashlib
import json
import re
import string
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.capability_runtime_bridge_service import CapabilityRuntimeBridgeService
from private_ai_terminal.services.capability_service import CapabilityService
from private_ai_terminal.services.request_scope_service import RequestScopeService

_KEY_RE = re.compile(r"^[a-z][a-z0-9._-]{0,99}$")
_INPUT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_STEP_KINDS = {"instruction", "capability"}
_MAX_STEPS = 32
_MAX_INPUTS = 32
_MAX_TEMPLATE_CHARS = 65_536
_MAX_INPUT_VALUE_CHARS = 32_768


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _safe_input_summary(inputs: dict[str, str]) -> dict[str, Any]:
    return {
        "keys": sorted(inputs),
        "field_types": {key: "string" for key in sorted(inputs)},
        "sizes": {key: len(value) for key, value in sorted(inputs.items())},
    }


class SkillService:
    """Owns Skill definitions, explicit Space mounts, and frozen plans.

    SKILL-01 deliberately prepares a workflow contract only. It never invokes a
    capability mentioned by a Skill step and never accepts arbitrary commands.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._scope = RequestScopeService(settings)
        self._capabilities = CapabilityService(settings)
        self._bridge = CapabilityRuntimeBridgeService(settings)

    def preflight_create(
        self,
        payload: dict[str, Any],
        *,
        request_context: RequestContext,
    ) -> dict[str, Any]:
        self._require_root(request_context)
        normalized = self._normalize_contract(payload)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            if uow.skills.get_definition_by_key(str(normalized["skill_key"])) is not None:
                raise AppError("PTA-SKILL-0409", "Skill key already exists.", 409)
            self._validate_step_capabilities(uow, normalized["steps"])
            uow.commit()
        return normalized

    def preflight_add_version(
        self,
        skill_key: str,
        payload: dict[str, Any],
        *,
        request_context: RequestContext,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self._require_root(request_context)
        normalized = self._normalize_contract({"skill_key": skill_key, **payload}, require_identity=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            current = uow.skills.get_definition_by_key(skill_key)
            if current is None:
                raise AppError("PTA-SKILL-0404", "Skill definition not found.", 404)
            self._validate_step_capabilities(uow, normalized["steps"])
            uow.commit()
        proposed = {
            **current,
            "active_version": {
                **normalized,
                "version_number": int(current["active_version"]["version_number"]) + 1,
            },
        }
        return current, proposed

    def list_definitions(self, *, request_context: RequestContext) -> list[dict[str, Any]]:
        self._require_root(request_context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            values = uow.skills.list_definitions()
            uow.commit()
        return values

    def get_definition(self, skill_key: str, *, request_context: RequestContext) -> dict[str, Any]:
        self._require_root(request_context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            value = uow.skills.get_definition_by_key(skill_key)
            uow.commit()
        if value is None:
            raise AppError("PTA-SKILL-0404", "Skill definition not found.", 404)
        return value

    def preflight_binding(
        self,
        *,
        space_id: str,
        skill_key: str,
        enabled: bool,
        version_number: int | None,
        binding_policy: dict[str, Any] | None,
        metadata: dict[str, Any] | None,
        request_context: RequestContext,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        self._scope.assert_space_access(request_context, space_id, mutation=True)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            skill = uow.skills.get_definition_by_key(skill_key)
            if skill is None:
                raise AppError("PTA-SKILL-0404", "Skill definition not found.", 404)
            if enabled and not skill["enabled"]:
                raise AppError("PTA-SKILL-1004", "Disabled Skills cannot be mounted.", 400)
            version = None
            if version_number is not None:
                version = uow.skills.get_version_number(str(skill["id"]), version_number)
                if version is None:
                    raise AppError("PTA-SKILL-VERSION-0404", "Skill version not found.", 404)
            before = uow.skills.get_binding(space_id=space_id, skill_id=str(skill["id"]))
            uow.commit()
        proposed = {
            "space_id": space_id,
            "skill_id": skill["id"],
            "skill_key": skill_key,
            "skill_version_id": version["id"] if version else None,
            "version_number": version_number,
            "enabled": bool(enabled),
            "binding_policy": dict(binding_policy or {}),
            "metadata": dict(metadata or {}),
        }
        return before, proposed

    def list_bindings(
        self,
        *,
        space_id: str,
        request_context: RequestContext,
        enabled: bool | None = None,
    ) -> list[dict[str, Any]]:
        self._scope.assert_space_access(request_context, space_id, mutation=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            values = uow.skills.list_bindings(space_id=space_id, enabled=enabled)
            uow.commit()
        return values

    def prepare_run(
        self,
        *,
        skill_key: str,
        space_id: str,
        turn_id: str,
        model_instance_id: str,
        inputs: dict[str, Any],
        request_context: RequestContext,
    ) -> dict[str, Any]:
        if not turn_id.strip():
            raise AppError("PTA-SKILL-RUN-1000", "turn_id is required.", 400)
        self._scope.assert_space_access(request_context, space_id, mutation=True)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            binding = uow.skills.get_binding_by_key(space_id=space_id, skill_key=skill_key)
            uow.commit()
        if binding is None or not binding["enabled"] or not binding["skill_enabled"]:
            raise AppError(
                "PTA-SKILL-BINDING-0403",
                "Skill preparation requires an enabled binding in the same Space.",
                403,
                details={"skill_key": skill_key, "space_id": space_id, "inheritance": "none"},
            )

        normalized_inputs = self._validate_inputs(dict(binding["input_schema"]), inputs)
        effective = self._capabilities.calculate_effective(
            space_id=space_id,
            turn_id=turn_id,
            model_instance_id=model_instance_id,
            persist_snapshot=True,
        )
        effective_by_key = {str(item["capability_key"]): item for item in effective["capabilities"]}
        runtime = effective_by_key.get("skill_runtime")
        if runtime is None or not runtime["effective"]:
            raise AppError(
                "PTA-SKILL-RUNTIME-0409",
                "Skill preparation requires skill_runtime to be mounted and enabled for this turn and model.",
                409,
                details={
                    "capability_key": "skill_runtime",
                    "denial_reasons": list(runtime["denial_reasons"]) if runtime else ["not_mounted"],
                },
            )

        rendered_prompt = self._render_template(str(binding["prompt_template"]), normalized_inputs)
        blocked_steps: list[dict[str, Any]] = []
        step_plan: list[dict[str, Any]] = []
        for step in list(binding["steps"]):
            rendered_instruction = self._render_template(str(step["instruction_template"]), normalized_inputs)
            plan = {
                "step_key": step["step_key"],
                "step_kind": step["step_kind"],
                "capability_key": step.get("capability_key"),
                "instruction_text": rendered_instruction,
                "required": bool(step.get("required", True)),
                "status": "ready",
                "invocation_id": None,
                "execution_mode": "not_executed",
            }
            if step["step_kind"] == "capability":
                key = str(step["capability_key"])
                entry = effective_by_key.get(key)
                if entry is None or not entry["effective"]:
                    denial_reasons = list(entry["denial_reasons"]) if entry else ["not_mounted"]
                    plan["status"] = "blocked"
                    blocked_steps.append(
                        {
                            "step_key": step["step_key"],
                            "capability_key": key,
                            "required": bool(step.get("required", True)),
                            "denial_reasons": denial_reasons,
                        }
                    )
            step_plan.append(plan)
        required_blocked = [item for item in blocked_steps if item["required"]]
        if required_blocked:
            raise AppError(
                "PTA-SKILL-STEP-0409",
                "One or more required Skill steps are not currently authorized.",
                409,
                details={"blocked_steps": required_blocked, "tool_execution_count": 0},
            )

        invocation = self._bridge.start(
            capability_key="skill_runtime",
            space_id=space_id,
            turn_id=turn_id,
            model_instance_id=model_instance_id,
            actor_type=request_context.actor_type,
            actor_id=request_context.actor_id,
            input_data={
                "operation": "prepare_skill_contract",
                "skill_key": skill_key,
                "version_number": binding["version_number"],
                "input_keys": sorted(normalized_inputs),
                "step_count": len(step_plan),
            },
            metadata={
                "stage": "V42-BE-SKILL-01-R1",
                "contract_only": True,
                "tool_execution_count": 0,
                "effective_snapshot_hash": effective["snapshot_hash"],
            },
        )
        input_hash = _canonical_hash(normalized_inputs)
        prompt_hash = hashlib.sha256(rendered_prompt.encode("utf-8")).hexdigest()
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            run = uow.skills.create_run(
                skill_id=str(binding["skill_id"]),
                skill_version_id=str(binding["resolved_version_id"]),
                binding_id=str(binding["id"]),
                space_id=space_id,
                turn_id=turn_id,
                model_instance_id=model_instance_id,
                capability_invocation_id=str(invocation["id"]),
                input_summary=_safe_input_summary(normalized_inputs),
                input_hash=input_hash,
                rendered_prompt_text=rendered_prompt,
                rendered_prompt_hash=prompt_hash,
                step_plan=step_plan,
                contract_hash=str(binding["contract_hash"]),
                metadata={
                    "stage": "V42-BE-SKILL-01-R1",
                    "capability_snapshot_id": effective.get("snapshot_id"),
                    "capability_snapshot_hash": effective["snapshot_hash"],
                    "step_capabilities_revalidated": True,
                    "arbitrary_command_execution": False,
                    "skill_is_permission_principal": False,
                },
            )
            uow.commit()

        context_text = self._build_context_text(
            skill_key=skill_key,
            version_number=int(binding["version_number"]),
            rendered_prompt=rendered_prompt,
            step_plan=step_plan,
        )
        closed = self._bridge.finish(
            invocation_id=str(invocation["id"]),
            status="succeeded",
            output_data={
                "operation": "prepare_skill_contract",
                "status": "prepared",
                "result_count": 1,
                "step_count": len(step_plan),
                "tool_execution_count": 0,
            },
            source_type="skill_run",
            source_id=str(run["id"]),
            source_version_id=str(binding["resolved_version_id"]),
            context_text=context_text,
            context={
                "skill_key": skill_key,
                "version_number": int(binding["version_number"]),
                "contract_hash": binding["contract_hash"],
                "execution_mode": "contract_only",
                "tool_execution_count": 0,
                "step_plan": step_plan,
            },
            metadata={
                "stage": "V42-BE-SKILL-01-R1",
                "workflow_contract_not_tool_output": True,
                "step_invocations_created": 0,
            },
        )
        result = closed["capability_context_result"]
        assert result is not None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            run = uow.skills.link_context_result(str(run["id"]), str(result["id"]))
            uow.commit()
        return {
            "skill_run": run,
            "capability_invocation": closed["capability_invocation"],
            "capability_context_result": result,
        }

    def get_run(self, run_id: str, *, request_context: RequestContext) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.skills is not None
            value = uow.skills.get_run(run_id)
            uow.commit()
        if value is None:
            raise AppError("PTA-SKILL-RUN-0404", "Skill run not found.", 404)
        self._scope.assert_space_access(request_context, str(value["space_id"]), mutation=False)
        return value

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        assert uow.skills is not None
        assert uow.audit_logs is not None
        action_type = str(item["action_type"])
        payload = dict(item.get("apply_payload") or {})
        if action_type == "skill_definition.create":
            skill = uow.skills.create_definition(
                skill_key=str(payload["skill_key"]),
                display_name=str(payload["display_name"]),
                description=str(payload.get("description") or ""),
                prompt_template=str(payload["prompt_template"]),
                input_schema=dict(payload["input_schema"]),
                steps=list(payload["steps"]),
                contract_hash=str(payload["contract_hash"]),
                actor_type=str(pending.get("proposed_by_actor_type") or "system"),
                actor_id=pending.get("proposed_by_actor_id"),
                metadata=dict(payload.get("metadata") or {}),
            )
            result = {"skill_definition": skill}
        elif action_type == "skill_definition.add_version":
            skill = uow.skills.get_definition_by_key(str(payload["skill_key"]))
            if skill is None:
                raise AppError("PTA-SKILL-0404", "Skill definition not found.", 404)
            updated = uow.skills.add_version(
                skill_id=str(skill["id"]),
                prompt_template=str(payload["prompt_template"]),
                input_schema=dict(payload["input_schema"]),
                steps=list(payload["steps"]),
                contract_hash=str(payload["contract_hash"]),
                actor_type=str(pending.get("proposed_by_actor_type") or "system"),
                actor_id=pending.get("proposed_by_actor_id"),
                metadata=dict(payload.get("metadata") or {}),
            )
            result = {"skill_definition": updated}
        elif action_type in {"skill_binding.mount", "skill_binding.unmount"}:
            skill = uow.skills.get_definition_by_key(str(payload["skill_key"]))
            if skill is None:
                raise AppError("PTA-SKILL-0404", "Skill definition not found.", 404)
            version_id = None
            if payload.get("version_number") is not None:
                version = uow.skills.get_version_number(str(skill["id"]), int(payload["version_number"]))
                if version is None:
                    raise AppError("PTA-SKILL-VERSION-0404", "Skill version not found.", 404)
                version_id = str(version["id"])
            binding = uow.skills.upsert_binding(
                space_id=str(payload["space_id"]),
                skill_id=str(skill["id"]),
                skill_version_id=version_id,
                enabled=action_type == "skill_binding.mount",
                binding_policy=dict(payload.get("binding_policy") or {}),
                mounted_by_pending_change_id=str(pending["id"]),
                metadata=dict(payload.get("metadata") or {}),
            )
            result = {"skill_binding": binding}
        else:
            raise AppError("PTA-SKILL-APPLY-0501", "Unsupported Skill pending action.", 501)
        uow.audit_logs.insert_event(
            log_type="mutation_log",
            action_type=action_type,
            event_name=f"{action_type}.applied.v1",
            actor_type=str(pending.get("proposed_by_actor_type") or "system"),
            actor_id=pending.get("proposed_by_actor_id"),
            target_type=str(item.get("target_type") or "skills"),
            target_id=item.get("target_id"),
            scope_space_id=pending.get("scope_space_id"),
            risk_level=str(pending.get("risk_level") or "yellow"),
            decision="confirm",
            privacy_level="redacted_snapshot",
            status="success",
            user_confirmed=True,
            before=item.get("before") or {},
            after=result,
            metadata={
                "pending_change_id": pending["id"],
                "pending_action_item_id": item["id"],
                "skill_is_permission_principal": False,
            },
        )
        return {"applied": True, "framework": action_type, **result}

    @staticmethod
    def _require_root(context: RequestContext) -> None:
        if not context.is_root_scope or not context.can_manage_root:
            raise AppError("PTA-SKILL-SCOPE-0403", "Only Root Chat may manage global Skill definitions.", 403)

    def _normalize_contract(self, payload: dict[str, Any], *, require_identity: bool = True) -> dict[str, Any]:
        skill_key = str(payload.get("skill_key") or "").strip()
        if require_identity and not _KEY_RE.fullmatch(skill_key):
            raise AppError("PTA-SKILL-1000", "skill_key is invalid.", 400)
        display_name = str(payload.get("display_name") or "").strip()
        if require_identity and not display_name:
            raise AppError("PTA-SKILL-1001", "display_name is required.", 400)
        description = str(payload.get("description") or "")
        prompt_template = str(payload.get("prompt_template") or "")
        if not prompt_template or len(prompt_template) > _MAX_TEMPLATE_CHARS:
            raise AppError("PTA-SKILL-TEMPLATE-1000", "prompt_template is required and must be bounded.", 400)
        input_schema = self._normalize_input_schema(dict(payload.get("input_schema") or {}))
        declared = set(input_schema["required"]) | set(input_schema["optional"])
        self._validate_template(prompt_template, declared)
        steps = self._normalize_steps(list(payload.get("steps") or []), declared)
        contract = {
            "prompt_template": prompt_template,
            "input_schema": input_schema,
            "steps": steps,
        }
        result = {
            "prompt_template": prompt_template,
            "input_schema": input_schema,
            "steps": steps,
            "contract_hash": _canonical_hash(contract),
            "metadata": dict(payload.get("metadata") or {}),
        }
        if require_identity:
            result.update(
                {
                    "skill_key": skill_key,
                    "display_name": display_name,
                    "description": description,
                }
            )
        else:
            result["skill_key"] = skill_key
        return result

    @staticmethod
    def _normalize_input_schema(raw: dict[str, Any]) -> dict[str, Any]:
        required = list(raw.get("required") or [])
        optional = list(raw.get("optional") or [])
        if len(required) + len(optional) > _MAX_INPUTS:
            raise AppError("PTA-SKILL-INPUT-1000", "Skill input schema has too many fields.", 400)
        if len(set(required)) != len(required) or len(set(optional)) != len(optional):
            raise AppError("PTA-SKILL-INPUT-1001", "Skill input fields must be unique.", 400)
        if set(required) & set(optional):
            raise AppError("PTA-SKILL-INPUT-1002", "Required and optional Skill inputs must be disjoint.", 400)
        for name in [*required, *optional]:
            if not isinstance(name, str) or not _INPUT_RE.fullmatch(name):
                raise AppError("PTA-SKILL-INPUT-1003", "Skill input field names are invalid.", 400)
        if raw.get("additional_properties", False) is not False:
            raise AppError("PTA-SKILL-INPUT-1004", "Skill inputs cannot allow additional properties.", 400)
        unknown = set(raw) - {"required", "optional", "additional_properties"}
        if unknown:
            raise AppError("PTA-SKILL-INPUT-1005", "Unsupported Skill input schema fields.", 400)
        return {"required": required, "optional": optional, "additional_properties": False}

    def _normalize_steps(self, raw_steps: list[Any], declared: set[str]) -> list[dict[str, Any]]:
        if len(raw_steps) > _MAX_STEPS:
            raise AppError("PTA-SKILL-STEP-1000", "Skill has too many steps.", 400)
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        allowed_fields = {"step_key", "step_kind", "capability_key", "instruction_template", "required"}
        for raw in raw_steps:
            if not isinstance(raw, dict):
                raise AppError("PTA-SKILL-STEP-1001", "Each Skill step must be an object.", 400)
            if set(raw) - allowed_fields:
                raise AppError("PTA-SKILL-STEP-1002", "Unsupported Skill step fields.", 400)
            step_key = str(raw.get("step_key") or "").strip()
            if not _KEY_RE.fullmatch(step_key) or step_key in seen:
                raise AppError("PTA-SKILL-STEP-1003", "Skill step keys must be unique and valid.", 400)
            seen.add(step_key)
            kind = str(raw.get("step_kind") or "")
            if kind not in _STEP_KINDS:
                raise AppError("PTA-SKILL-STEP-1004", "Invalid Skill step kind.", 400)
            capability_key = raw.get("capability_key")
            if kind == "capability":
                capability_key = str(capability_key or "").strip()
                if not _KEY_RE.fullmatch(capability_key):
                    raise AppError("PTA-SKILL-STEP-1005", "Capability steps require a valid capability_key.", 400)
                if capability_key == "skill_runtime":
                    raise AppError("PTA-SKILL-STEP-1006", "Skill Runtime cannot recursively invoke itself.", 400)
            elif capability_key not in {None, ""}:
                raise AppError("PTA-SKILL-STEP-1007", "Instruction steps cannot declare a capability.", 400)
            instruction = str(raw.get("instruction_template") or "")
            if not instruction or len(instruction) > _MAX_TEMPLATE_CHARS:
                raise AppError("PTA-SKILL-STEP-1008", "Step instruction_template is required and bounded.", 400)
            self._validate_template(instruction, declared)
            normalized.append(
                {
                    "step_key": step_key,
                    "step_kind": kind,
                    "capability_key": capability_key if kind == "capability" else None,
                    "instruction_template": instruction,
                    "required": bool(raw.get("required", True)),
                }
            )
        return normalized

    @staticmethod
    def _validate_template(template: str, declared: set[str]) -> None:
        try:
            parsed = list(string.Formatter().parse(template))
        except ValueError as exc:
            raise AppError("PTA-SKILL-TEMPLATE-1001", "Skill template syntax is unsafe or invalid.", 400) from exc
        for _, field_name, format_spec, conversion in parsed:
            if field_name is None:
                continue
            if not _INPUT_RE.fullmatch(field_name) or field_name not in declared or format_spec or conversion:
                raise AppError("PTA-SKILL-TEMPLATE-1001", "Skill template syntax is unsafe or invalid.", 400)

    @staticmethod
    def _validate_step_capabilities(uow: SQLiteUnitOfWork, steps: list[dict[str, Any]]) -> None:
        assert uow.capabilities is not None
        for step in steps:
            if step["step_kind"] != "capability":
                continue
            capability = uow.capabilities.get_by_key(str(step["capability_key"]))
            if capability is None:
                raise AppError("PTA-SKILL-STEP-0404", "A Skill step references an unknown capability.", 404)
            if capability["capability_kind"] == "skill":
                raise AppError("PTA-SKILL-STEP-1006", "Skill steps cannot recursively invoke another Skill principal.", 400)

    @staticmethod
    def _validate_inputs(schema: dict[str, Any], raw_inputs: dict[str, Any]) -> dict[str, str]:
        required = set(schema.get("required") or [])
        optional = set(schema.get("optional") or [])
        allowed = required | optional
        missing = sorted(required - set(raw_inputs))
        extras = sorted(set(raw_inputs) - allowed)
        if missing or extras:
            raise AppError(
                "PTA-SKILL-INPUT-1006",
                "Skill run inputs do not match the versioned contract.",
                400,
                details={"missing": missing, "additional": extras},
            )
        normalized: dict[str, str] = {}
        for key, value in raw_inputs.items():
            if not isinstance(value, (str, int, float, bool)) or value is None:
                raise AppError("PTA-SKILL-INPUT-1007", "Skill inputs must be scalar values.", 400)
            text = str(value)
            if len(text) > _MAX_INPUT_VALUE_CHARS:
                raise AppError("PTA-SKILL-INPUT-1008", "Skill input value is too large.", 400)
            normalized[key] = text
        return normalized

    @staticmethod
    def _render_template(template: str, inputs: dict[str, str]) -> str:
        try:
            return template.format_map(inputs)
        except (KeyError, ValueError) as exc:
            raise AppError("PTA-SKILL-TEMPLATE-1002", "Skill template could not be rendered.", 400) from exc

    @staticmethod
    def _build_context_text(
        *,
        skill_key: str,
        version_number: int,
        rendered_prompt: str,
        step_plan: list[dict[str, Any]],
    ) -> str:
        lines = [
            "Skill workflow contract (not tool output; no step was executed).",
            f"Skill: {skill_key} v{version_number}",
            "Execution mode: contract_only; tool_execution_count=0.",
            f"Rendered prompt: {rendered_prompt}",
            "Prepared steps:",
        ]
        for step in step_plan:
            capability = f" capability={step['capability_key']}" if step.get("capability_key") else ""
            lines.append(
                f"- {step['step_key']} [{step['step_kind']}] status={step['status']}{capability}: {step['instruction_text']}"
            )
        lines.append("Each future capability call must independently revalidate its current Space, turn, model, and permission scope.")
        return "\n".join(lines)
