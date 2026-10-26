"""M13 Core AI private Notebook service."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.policy_service import PolicyService

CORE_AI_TYPES = {"gemini", "gpt", "claude", "grok"}
NON_CORE_IDENTITIES = {"room_external_model", "compression_worker", "tool_model", "none"}
GREEN_DECORATION_OPERATION = "private_notebook.decoration.update"
CONTENT_EDIT_OPERATION = "private_notebook.content.edit"
DELETE_IMPORTANT_OPERATION = "private_notebook.page.delete_important"
PROMOTE_OPERATION = "private_notebook.promote_to_public_core"
IMPORTANT_JUDGMENT_OPERATION = "private_notebook.important_judgment"


class PrivateNotebookService:
    """Coordinates Notebook permission, mutations, pending changes, and context snippets."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._policy = PolicyService(settings)

    def list_notebooks(
        self,
        *,
        actor_type: str = "user",
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        self._require_core_actor(actor)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            uow.private_notebooks.ensure_core_notebooks()
            notebooks = uow.private_notebooks.list_notebooks(core_ai_type=str(actor["core_ai_binding"]))
            uow.commit()
        return {"private_notebooks": notebooks}

    def get_notebook(
        self,
        *,
        notebook_id: str,
        actor_type: str = "user",
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            notebook = self._require_notebook(uow, notebook_id)
            uow.commit()
        self._decide_notebook_read(actor=actor, notebook=notebook, request_id=request_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            notebook = self._require_notebook(uow, notebook_id)
            databases = uow.private_notebooks.list_databases(notebook_id)
            pages = uow.private_notebooks.list_pages(notebook_id)
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="notebook_access",
                action_type="private_notebook.read",
                event_name="private_notebook.access.read.v1",
                actor_type=actor_type,
                actor_id=model_instance_id,
                target_type="private_notebook",
                target_id=notebook_id,
                scope_space_id=notebook.get("space_id"),
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                metadata={"m13": True, "actor_model_instance_id": model_instance_id},
            )
            uow.commit()
        return {"private_notebook": notebook, "databases": databases, "pages": pages}

    def list_pages(
        self,
        *,
        notebook_id: str,
        actor_type: str = "user",
        model_instance_id: str | None = None,
        include_blocks: bool = False,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        payload = self.get_notebook(
            notebook_id=notebook_id,
            actor_type=actor_type,
            model_instance_id=model_instance_id,
            request_id=request_id,
        )
        pages = payload["pages"]
        if include_blocks:
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.private_notebooks is not None
                for page in pages:
                    page["blocks"] = uow.private_notebooks.list_blocks(str(page["id"]))
                uow.commit()
        return {"private_notebook": payload["private_notebook"], "pages": pages}

    def get_page(
        self,
        *,
        page_id: str,
        actor_type: str = "user",
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            page = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(page["notebook_id"]))
            uow.commit()
        self._decide_notebook_read(actor=actor, notebook=notebook, request_id=request_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            page = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(page["notebook_id"]))
            blocks = uow.private_notebooks.list_blocks(page_id)
            decorations = uow.private_notebooks.list_decorations(target_type="page", target_id=page_id)
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="notebook_access",
                action_type="private_notebook.page.read",
                event_name="private_notebook.page.read.v1",
                actor_type=actor_type,
                actor_id=model_instance_id,
                target_type="private_notebook_page",
                target_id=page_id,
                scope_space_id=notebook.get("space_id"),
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                metadata={"notebook_id": notebook["id"], "send_full_to_ai": False},
            )
            uow.commit()
        return {"private_notebook": notebook, "page": page, "blocks": blocks, "decorations": decorations}

    def create_page(
        self,
        *,
        notebook_id: str,
        title: str,
        summary: str = "",
        page_type: str = "note",
        parent_page_id: str | None = None,
        database_id: str | None = None,
        importance: str = "normal",
        icon: str = "",
        cover: str = "",
        actor_type: str = "user",
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            notebook = self._require_notebook(uow, notebook_id)
            self._require_same_core_actor(actor, notebook)
            page = uow.private_notebooks.create_page(
                notebook_id=notebook_id,
                database_id=database_id,
                parent_page_id=parent_page_id,
                page_type=page_type,
                title=title,
                summary=summary,
                importance=importance,
                icon=icon,
                cover=cover,
                created_by_actor_type=actor_type,
                created_by_model_instance_id=model_instance_id,
                metadata={"created_via": "private_notebook_service"},
            )
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="notebook_content_edit",
                action_type="private_notebook.page.create",
                event_name="private_notebook.page.created.v1",
                actor_type=actor_type,
                actor_id=model_instance_id,
                target_type="private_notebook_page",
                target_id=str(page["id"]),
                scope_space_id=notebook.get("space_id"),
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                metadata={
                    "notebook_id": notebook_id,
                    "page_id": page["id"],
                    "page_type": page["page_type"],
                    "importance": page["importance"],
                    "content_redacted": True,
                },
            )
            uow.commit()
        return {"private_notebook": notebook, "page": page}

    def update_page_content(
        self,
        *,
        page_id: str,
        title: str | None = None,
        summary: str | None = None,
        importance: str | None = None,
        actor_type: str = "user",
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            before = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(before["notebook_id"]))
            self._require_same_core_actor(actor, notebook)
            after = uow.private_notebooks.update_page_content(
                page_id,
                title=title,
                summary=summary,
                importance=importance,
                last_modified_by_actor_type=actor_type,
                last_modified_by_model_instance_id=model_instance_id,
            )
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="notebook_content_edit",
                action_type=CONTENT_EDIT_OPERATION,
                event_name="private_notebook.content.edited.v1",
                actor_type=actor_type,
                actor_id=model_instance_id,
                target_type="private_notebook_page",
                target_id=page_id,
                scope_space_id=notebook.get("space_id"),
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                metadata={
                    "notebook_id": notebook["id"],
                    "page_id": page_id,
                    "changed_fields": [
                        name for name, value in (("title", title), ("summary", summary), ("importance", importance))
                        if value is not None
                    ],
                    "content_redacted": True,
                },
            )
            uow.commit()
        return {"private_notebook": notebook, "page": after}

    def update_page_decoration(
        self,
        *,
        page_id: str,
        icon: str | None = None,
        cover: str | None = None,
        sort_order: int | None = None,
        is_collapsed: bool | None = None,
        layout: dict[str, Any] | None = None,
        decoration: dict[str, Any] | None = None,
        actor_type: str = "user",
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            before = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(before["notebook_id"]))
            uow.commit()
        self._require_same_core_actor(actor, notebook)
        self._policy.decide(
            resource_type="private_notebook",
            resource_id=str(notebook["id"]),
            operation=GREEN_DECORATION_OPERATION,
            actor_type=actor_type,
            actor_id=model_instance_id,
            model_instance_id=model_instance_id,
            system_identity_type=actor.get("system_identity_type") if actor else None,
            core_ai_binding=actor.get("core_ai_binding") if actor else None,
            runtime_role=actor.get("runtime_role") if actor else None,
            scope_space_id=notebook.get("space_id"),
            request_id=request_id,
            metadata={"resource_core_ai_type": notebook["core_ai_type"], "green_zone": True},
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            before = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(before["notebook_id"]))
            after = uow.private_notebooks.update_page_decoration(
                page_id,
                icon=icon,
                cover=cover,
                sort_order=sort_order,
                is_collapsed=is_collapsed,
                layout=layout,
                decoration=decoration,
                last_modified_by_actor_type=actor_type,
                last_modified_by_model_instance_id=model_instance_id,
            )
            value = {
                "icon": icon,
                "cover": cover,
                "sort_order": sort_order,
                "is_collapsed": is_collapsed,
                "layout": layout,
                "decoration": decoration,
            }
            decoration_row = uow.private_notebooks.create_decoration(
                notebook_id=str(notebook["id"]),
                page_id=page_id,
                target_type="page",
                target_id=page_id,
                decoration_type="layout" if layout is not None else "icon" if icon is not None else "cover" if cover is not None else "fold",
                value={key: val for key, val in value.items() if val is not None},
                applied_by_actor_type=actor_type,
                applied_by_model_instance_id=model_instance_id,
                metadata={"green_zone_auto_applied": True},
            )
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="notebook_decoration_edit",
                action_type=GREEN_DECORATION_OPERATION,
                event_name="private_notebook.decoration.edited.v1",
                actor_type=actor_type,
                actor_id=model_instance_id,
                target_type="private_notebook_page",
                target_id=page_id,
                scope_space_id=notebook.get("space_id"),
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                metadata={
                    "notebook_id": notebook["id"],
                    "page_id": page_id,
                    "decoration_id": decoration_row["id"],
                    "green_zone_auto_applied": True,
                    "changed_fields": [
                        name for name, value in (
                            ("icon", icon), ("cover", cover), ("sort_order", sort_order),
                            ("is_collapsed", is_collapsed), ("layout", layout), ("decoration", decoration)
                        ) if value is not None
                    ],
                    "content_redacted": True,
                },
            )
            uow.commit()
        return {"private_notebook": notebook, "page": after, "decoration": decoration_row}

    def create_block(
        self,
        *,
        page_id: str,
        block_type: str = "paragraph",
        content: str = "",
        summary: str = "",
        importance: str = "normal",
        actor_type: str = "user",
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            page = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(page["notebook_id"]))
            self._require_same_core_actor(actor, notebook)
            block = uow.private_notebooks.create_block(
                notebook_id=str(notebook["id"]),
                page_id=page_id,
                block_type=block_type,
                content=content,
                summary=summary,
                importance=importance,
                metadata={"created_via": "private_notebook_service"},
            )
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="notebook_content_edit",
                action_type="private_notebook.block.create",
                event_name="private_notebook.block.created.v1",
                actor_type=actor_type,
                actor_id=model_instance_id,
                target_type="private_notebook_block",
                target_id=str(block["id"]),
                scope_space_id=notebook.get("space_id"),
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                metadata={
                    "notebook_id": notebook["id"],
                    "page_id": page_id,
                    "block_id": block["id"],
                    "block_type": block["block_type"],
                    "importance": block["importance"],
                    "content_redacted": True,
                },
            )
            uow.commit()
        return {"private_notebook": notebook, "page": page, "block": block}

    def update_block(
        self,
        *,
        block_id: str,
        content: str | None = None,
        summary: str | None = None,
        is_collapsed: bool | None = None,
        sort_order: int | None = None,
        actor_type: str = "user",
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            before = uow.private_notebooks.require_block(block_id)
            page = self._require_page(uow, str(before["page_id"]))
            notebook = self._require_notebook(uow, str(before["notebook_id"]))
            self._require_same_core_actor(actor, notebook)
            after = uow.private_notebooks.update_block(
                block_id,
                content=content,
                summary=summary,
                is_collapsed=is_collapsed,
                sort_order=sort_order,
            )
            assert uow.audit_logs is not None
            log_type = "notebook_decoration_edit" if content is None and summary is None else "notebook_content_edit"
            action = GREEN_DECORATION_OPERATION if log_type == "notebook_decoration_edit" else CONTENT_EDIT_OPERATION
            uow.audit_logs.insert_event(
                log_type=log_type,
                action_type=action,
                event_name="private_notebook.block.updated.v1",
                actor_type=actor_type,
                actor_id=model_instance_id,
                target_type="private_notebook_block",
                target_id=block_id,
                scope_space_id=notebook.get("space_id"),
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                metadata={
                    "notebook_id": notebook["id"],
                    "page_id": page["id"],
                    "block_id": block_id,
                    "changed_fields": [
                        name for name, value in (
                            ("content", content), ("summary", summary),
                            ("is_collapsed", is_collapsed), ("sort_order", sort_order)
                        ) if value is not None
                    ],
                    "content_redacted": True,
                },
            )
            uow.commit()
        return {"private_notebook": notebook, "page": page, "block": after}

    def propose_delete_important_page(
        self,
        *,
        page_id: str,
        reason: str = "",
        actor_type: str = "user",
        actor_id: str | None = None,
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Deprecated compatibility path; only the owning Core AI may call it.

        NB-01 uses :meth:`delete_page_autonomously` for model-private cleanup and
        does not place that cleanup in generic Pending.
        """
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            page = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(page["notebook_id"]))
            uow.commit()
        self._require_same_core_actor(actor, notebook)
        raise AppError(
            "PTA-NOTEBOOK-PENDING-REMOVED",
            "Core AI Notebook cleanup is autonomous and does not use generic Pending.",
            409,
        )

    def delete_page_autonomously(
        self,
        *,
        page_id: str,
        model_instance_id: str,
        reason: str = "",
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            assert uow.audit_logs is not None
            page = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(page["notebook_id"]))
            self._require_same_core_actor(actor, notebook)
            archived = uow.private_notebooks.archive_page(page_id)
            uow.audit_logs.insert_event(
                log_type="notebook_content_edit",
                action_type="private_notebook.page.archive_autonomous",
                event_name="private_notebook.page.archived_autonomously.v1",
                actor_type="core_ai",
                actor_id=model_instance_id,
                target_type="private_notebook_page",
                target_id=page_id,
                scope_space_id=notebook.get("space_id"),
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                metadata={
                    "notebook_id": notebook["id"],
                    "page_id": page_id,
                    "importance": page["importance"],
                    "reason_present": bool(reason.strip()),
                    "content_redacted": True,
                    "generic_pending_created": False,
                },
            )
            uow.commit()
        return {"private_notebook": notebook, "page": archived}

    def propose_promote_to_public_core(
        self,
        *,
        page_id: str,
        title: str | None = None,
        summary: str | None = None,
        content: str | None = None,
        actor_type: str = "user",
        actor_id: str | None = None,
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        actor = self._actor_snapshot(model_instance_id) if model_instance_id else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            page = self._require_page(uow, page_id)
            notebook = self._require_notebook(uow, str(page["notebook_id"]))
            blocks = uow.private_notebooks.list_blocks(page_id)
            uow.commit()
        self._require_same_core_actor(actor, notebook)
        if content is None or not content.strip():
            raise AppError(
                "PTA-NOTEBOOK-PROMOTION-1000",
                "The corresponding Core AI must provide a new public candidate body.",
                400,
            )
        candidate_title = (title or "Notebook public-memory candidate").strip()
        candidate_summary = (summary or "Core AI proposed a new public-memory candidate.").strip()
        public_shell = {
            "title": candidate_title,
            "summary": candidate_summary,
            "content": content,
            "card_type": "note",
            "tags": ["private_notebook_candidate", str(notebook["core_ai_type"])],
        }
        source_snapshot = {
            "notebook_id": notebook["id"],
            "page_id": page_id,
            "block_ids": [str(block["id"]) for block in blocks],
        }
        source_hash_material = json.dumps(
            {"page": page, "blocks": blocks},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        protected_source_ref = {
            **source_snapshot,
            "source_snapshot_sha256": hashlib.sha256(source_hash_material).hexdigest(),
            "content_redacted": True,
        }
        result = PendingChangeService(self._settings).propose_change(
            change_type="private_notebook.promote_to_public_core",
            target_type="private_notebook",
            target_id=str(notebook["id"]),
            operation=PROMOTE_OPERATION,
            scope_space_id=str(notebook["space_id"]),
            actor_type="core_ai",
            actor_id=str(actor["id"]),
            model_instance_id=str(actor["id"]),
            idempotency_key=f"v42-nb01-promote:{page_id}:{hashlib.sha256(content.encode('utf-8')).hexdigest()}",
            before={"protected_source_ref": protected_source_ref},
            proposed_after={"public_core_candidate": public_shell},
            apply_payload={
                "page_id": page_id,
                "public_core_shell": public_shell,
                "protected_source_ref": protected_source_ref,
            },
            metadata={
                "resource_core_ai_type": notebook["core_ai_type"],
                "page_id": page_id,
                "source_content_redacted": True,
            },
            request_id=request_id,
        )
        self._record_proposal_log(
            action_type="private_notebook.promote_to_public_core",
            target_id=page_id,
            notebook=notebook,
            actor_type="core_ai",
            actor_id=str(actor["id"]),
            request_id=request_id,
            output_data={
                "pending_change_id": result.get("pending_change", {}).get("id"),
                "status": result.get("pending_change", {}).get("status"),
                "candidate_title_length": len(candidate_title),
                "candidate_summary_length": len(candidate_summary),
                "candidate_content_length": len(content),
            },
        )
        return result

    def context_snippets_for_model(
        self,
        *,
        model_instance_id: str,
        memory_mode: int,
        query: str,
        limit: int = 3,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if memory_mode < 3:
            return {"results": [], "retrieval_mode": "skipped_memory_mode_below_3"}
        actor = self._actor_snapshot(model_instance_id)
        self._require_core_actor(actor)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            results = uow.private_notebooks.context_items_for_core(
                core_ai_type=str(actor["core_ai_binding"]),
                query=query,
                limit=limit,
            )
            assert uow.audit_logs is not None
            notebook_ids = [str(item["notebook"]["id"]) for item in results]
            uow.audit_logs.insert_event(
                log_type="notebook_access",
                action_type="private_notebook.context_retrieve",
                event_name="private_notebook.context.retrieved.v1",
                actor_type="system",
                actor_id=model_instance_id,
                target_type="private_notebook",
                target_id=notebook_ids[0] if notebook_ids else None,
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                output_data={"result_count": len(results), "notebook_ids": notebook_ids},
                metadata={"core_ai_binding": actor["core_ai_binding"], "send_granularity": "page_summary_or_block_reference"},
            )
            uow.commit()
        return {"results": results, "retrieval_mode": "page_summary_block_reference"}

    def _actor_snapshot(self, model_instance_id: str | None) -> dict[str, Any]:
        if not model_instance_id:
            raise AppError("PTA-NOTEBOOK-1000", "model_instance_id is required for model Notebook access.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            model = uow.model_instances.get(model_instance_id)
            uow.commit()
        if model is None:
            raise AppError("PTA-NOTEBOOK-0404", "Model instance not found for Notebook access.", 404)
        return model

    def _require_core_actor(self, actor: dict[str, Any] | None) -> None:
        if actor is None:
            raise AppError("PTA-NOTEBOOK-0403", "Notebook access requires the owning Core AI identity.", 403)
        if actor.get("system_identity_type") != "core_ai" or actor.get("core_ai_binding") not in CORE_AI_TYPES:
            raise AppError("PTA-NOTEBOOK-0403", "Only explicit Core AI identities can access private Notebook.", 403)

    def _require_same_core_actor(self, actor: dict[str, Any] | None, notebook: dict[str, Any]) -> None:
        self._require_core_actor(actor)
        if actor.get("core_ai_binding") != notebook.get("core_ai_type"):
            raise AppError("PTA-NOTEBOOK-0403", "Core AI cannot access another Core AI private Notebook.", 403)

    def _decide_notebook_read(
        self,
        *,
        actor: dict[str, Any] | None,
        notebook: dict[str, Any],
        request_id: str | None,
    ) -> dict[str, Any]:
        self._require_core_actor(actor)
        decision = self._policy.decide(
            resource_type="private_notebook",
            resource_id=str(notebook["id"]),
            operation="private_notebook.read",
            actor_type="system",
            actor_id=str(actor["id"]),
            model_instance_id=str(actor["id"]),
            system_identity_type=str(actor["system_identity_type"]),
            core_ai_binding=actor.get("core_ai_binding"),
            runtime_role=str(actor["runtime_role"]),
            scope_space_id=notebook.get("space_id"),
            request_id=request_id,
            metadata={"resource_core_ai_type": notebook["core_ai_type"], "m13_private_notebook": True},
        )
        if decision["decision"] == "deny":
            raise AppError("PTA-NOTEBOOK-0403", "Private Notebook access was denied by backend policy.", 403)
        return decision

    def _require_notebook(self, uow: SQLiteUnitOfWork, notebook_id: str) -> dict[str, Any]:
        assert uow.private_notebooks is not None
        try:
            return uow.private_notebooks.require_notebook(notebook_id)
        except KeyError as exc:
            raise AppError("PTA-NOTEBOOK-0404", "Private Notebook not found.", 404) from exc

    def _require_page(self, uow: SQLiteUnitOfWork, page_id: str) -> dict[str, Any]:
        assert uow.private_notebooks is not None
        try:
            return uow.private_notebooks.require_page(page_id)
        except KeyError as exc:
            raise AppError("PTA-NOTEBOOK-0404", "Private Notebook page not found.", 404) from exc

    def _record_proposal_log(
        self,
        *,
        action_type: str,
        target_id: str,
        notebook: dict[str, Any],
        actor_type: str,
        actor_id: str | None,
        request_id: str | None,
        output_data: dict[str, Any],
    ) -> None:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="notebook_delete_proposal" if action_type.endswith("delete_proposal") else "notebook_promote_to_public_core",
                action_type=action_type,
                event_name=f"{action_type}.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="private_notebook_page",
                target_id=target_id,
                scope_space_id=notebook.get("space_id"),
                risk_level="yellow",
                decision="confirm",
                status="pending",
                request_id=request_id,
                output_data=output_data,
                metadata={"notebook_id": notebook["id"]},
            )
            uow.commit()
