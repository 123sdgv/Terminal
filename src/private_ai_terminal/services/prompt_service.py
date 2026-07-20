"""Service layer for prompts and immutable prompt versions."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError


class PromptService:
    """Creates prompts and appends versions without overwriting old content."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def create_prompt(
        self,
        *,
        prompt_key: str,
        title: str,
        content: str,
        description: str = "",
        created_by: str = "system",
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_prompt_input(prompt_key, title, content)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.prompts is not None
            prompt_id, version_id = uow.prompts.create_prompt(
                prompt_key=prompt_key.strip(),
                title=title.strip(),
                content=content,
                description=description,
                created_by=created_by,
                metadata=metadata,
            )
            prompt = uow.prompts.get(prompt_id)
            assert prompt is not None
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="prompt.create",
                actor_type=created_by,
                target_type="prompts",
                target_id=prompt_id,
                risk_level="yellow",
                after={"prompt": prompt, "version_id": version_id},
                request_id=request_id,
            )
            uow.commit()
        return prompt

    def add_version(
        self,
        *,
        prompt_key: str,
        content: str,
        change_reason: str,
        created_by: str = "system",
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not content:
            raise AppError("PTA-PROMPT-1002", "Prompt content cannot be empty.", 400)
        if not change_reason.strip():
            raise AppError("PTA-PROMPT-1003", "Prompt version change_reason is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.prompts is not None
            before = uow.prompts.get_by_key(prompt_key)
            if before is None:
                raise AppError("PTA-PROMPT-0404", "Prompt not found.", 404)
            version_id = uow.prompts.add_version(
                str(before["id"]),
                content,
                change_reason=change_reason,
                created_by=created_by,
                metadata=metadata,
            )
            after = uow.prompts.get_by_key(prompt_key)
            assert after is not None
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="prompt.version.create",
                actor_type=created_by,
                target_type="prompt_versions",
                target_id=version_id,
                risk_level="yellow",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def get_prompt(self, prompt_key: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.prompts is not None
            prompt = uow.prompts.get_by_key(prompt_key)
            uow.commit()
        if prompt is None:
            raise AppError("PTA-PROMPT-0404", "Prompt not found.", 404)
        return prompt

    def list_prompts(self) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.prompts is not None
            prompts = uow.prompts.list_prompts()
            uow.commit()
        return prompts

    def list_versions(self, prompt_key: str) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.prompts is not None
            prompt = uow.prompts.get_by_key(prompt_key)
            if prompt is None:
                raise AppError("PTA-PROMPT-0404", "Prompt not found.", 404)
            versions = uow.prompts.list_versions(str(prompt["id"]))
            uow.commit()
        return versions

    def _validate_prompt_input(self, prompt_key: str, title: str, content: str) -> None:
        if not prompt_key.strip():
            raise AppError("PTA-PROMPT-1000", "Prompt key cannot be empty.", 400)
        if not title.strip():
            raise AppError("PTA-PROMPT-1001", "Prompt title cannot be empty.", 400)
        if not content:
            raise AppError("PTA-PROMPT-1002", "Prompt content cannot be empty.", 400)
