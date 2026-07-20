"""M27 search configuration and evidence-pack service."""

from __future__ import annotations

from typing import Any
import json

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

MAX_RAW_RESULTS = 20
MAX_SNIPPET_CHARS = 700
MAX_SUMMARY_CHARS = 8_000


class SearchService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            configs = uow.search_tool_configs.list(limit=100)
            runs = uow.search_runs.list(limit=100)
            evidence_count = sum(len(uow.search_evidence_items.list_by_run(str(run["id"]))) for run in runs[:50])
            uow.commit()
        return {
            "search_tool_configs": configs,
            "search_runs": runs,
            "search_evidence_item_count": evidence_count,
            "m27_boundaries": {
                "first_search_requires_confirmation": True,
                "raw_search_results_are_logged": True,
                "evidence_pack_enters_context_only_after_confirmation": True,
                "small_model_final_answer": False,
                "small_model_permission_judgment": False,
            },
        }

    def create_config(
        self,
        *,
        project_id: str | None,
        name: str,
        provider_name: str = "manual",
        api_base_url: str = "",
        api_key_ref: str | None = None,
        enabled: bool = True,
        auto_allow_in_project: bool = False,
        default_result_limit: int = 5,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not name.strip():
            raise AppError("PTA-M27-CONFIG-1001", "Search config name is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            assert uow.logs is not None
            config = uow.search_tool_configs.create(
                project_id=project_id,
                name=name,
                provider_name=provider_name,
                api_base_url=api_base_url,
                api_key_ref=api_key_ref,
                enabled=enabled,
                auto_allow_in_project=auto_allow_in_project,
                default_result_limit=max(1, min(default_result_limit, 20)),
                metadata={"secret_values_stored": False, **(metadata or {})},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="search.config.create",
                actor_type="user",
                target_type="search_tool_configs",
                target_id=str(config["id"]),
                risk_level="green",
                after=config,
                request_id=request_id,
            )
            uow.commit()
        return {"search_tool_config": config}

    def list_configs(self, *, project_id: str | None = None, enabled: bool | None = None) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            configs = uow.search_tool_configs.list(project_id=project_id, enabled=enabled)
            uow.commit()
        return configs

    def set_config_enabled(self, *, config_id: str, enabled: bool, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_tool_configs is not None
            assert uow.logs is not None
            before = uow.search_tool_configs.get(config_id)
            if before is None:
                raise AppError("PTA-M27-CONFIG-0404", "Search config not found.", 404)
            after = uow.search_tool_configs.set_enabled(config_id, enabled=enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="search.config.enabled.update",
                actor_type="user",
                target_type="search_tool_configs",
                target_id=config_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"search_tool_config": after}

    def create_run(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        query_text: str,
        provider_config_id: str | None = None,
        raw_results: list[dict[str, Any]] | None = None,
        conflicts: list[str] | None = None,
        missing_info: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not query_text.strip():
            raise AppError("PTA-M27-RUN-1001", "Search query is required.", 400)
        if project_id is None and conversation_id is None:
            raise AppError("PTA-M27-RUN-1002", "Search run requires project_id or conversation_id.", 400)
        normalized_results = self._normalize_raw_results(raw_results or [])
        generated_missing = list(missing_info or [])
        if not normalized_results:
            generated_missing.append("No raw search results were supplied to the M27 minimal search ingestion path.")
        evidence_pack = self._build_evidence_pack(
            query_text=query_text,
            raw_results=normalized_results,
            conflicts=conflicts or [],
            missing_info=generated_missing,
        )
        summary_text = str(evidence_pack.get("compressed_context_for_main_model") or "")[:MAX_SUMMARY_CHARS]
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            assert uow.logs is not None
            if provider_config_id is not None:
                assert uow.search_tool_configs is not None
                if uow.search_tool_configs.get(provider_config_id) is None:
                    raise AppError("PTA-M27-CONFIG-0404", "Search config not found.", 404)
            run = uow.search_runs.create(
                project_id=project_id,
                conversation_id=conversation_id,
                provider_config_id=provider_config_id,
                query_text=query_text,
                raw_results=normalized_results,
                evidence_pack=evidence_pack,
                summary_text=summary_text,
                conflicts=conflicts or [],
                missing_info=generated_missing,
                requires_confirmation=True,
                metadata={
                    "source": "m27_manual_or_provider_result_ingestion",
                    "final_answer_generated_by_search_layer": False,
                    **(metadata or {}),
                },
            )
            items = self._insert_evidence_items(uow, run_id=str(run["id"]), raw_results=normalized_results)
            uow.logs.insert(
                log_type="search_log",
                action_type="search.run.create",
                actor_type="user",
                target_type="search_runs",
                target_id=str(run["id"]),
                risk_level="yellow",
                after={"search_run": run, "evidence_items": items},
                request_id=request_id,
                metadata={"requires_confirmation": True, "source_count": len(items)},
            )
            uow.commit()
        return {"search_run": run, "search_evidence_items": items, "evidence_pack": evidence_pack}

    def list_runs(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            runs = uow.search_runs.list(project_id=project_id, conversation_id=conversation_id, status=status)
            uow.commit()
        return runs

    def get_run(self, *, run_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            run = uow.search_runs.get(run_id)
            if run is None:
                raise AppError("PTA-M27-RUN-0404", "Search run not found.", 404)
            items = uow.search_evidence_items.list_by_run(run_id)
            uow.commit()
        return {"search_run": run, "search_evidence_items": items}

    def confirm_run(self, *, run_id: str, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            assert uow.canvas_states is not None
            assert uow.canvas_tabs is not None
            assert uow.logs is not None
            before = uow.search_runs.get(run_id)
            if before is None:
                raise AppError("PTA-M27-RUN-0404", "Search run not found.", 404)
            if before["status"] != "pending_confirmation":
                raise AppError("PTA-M27-RUN-1003", "Only pending search runs can be confirmed.", 400)
            final_status = "succeeded" if int(before.get("source_count") or 0) > 0 else "failed"
            after = uow.search_runs.confirm(run_id, status=final_status)
            items = uow.search_evidence_items.list_by_run(run_id)
            self._upsert_canvas_search(uow, run=after, items=items)
            uow.logs.insert(
                log_type="search_log",
                action_type="search.run.confirm",
                actor_type="user",
                target_type="search_runs",
                target_id=run_id,
                risk_level="yellow",
                before=before,
                after={"search_run": after, "evidence_items": items},
                request_id=request_id,
                metadata={"confirmed_by_user": True, "context_source": "web_search"},
            )
            uow.commit()
        return {"search_run": after, "search_evidence_items": items}

    def reject_run(self, *, run_id: str, reason: str = "Rejected by user.", request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.logs is not None
            before = uow.search_runs.get(run_id)
            if before is None:
                raise AppError("PTA-M27-RUN-0404", "Search run not found.", 404)
            if before["status"] != "pending_confirmation":
                raise AppError("PTA-M27-RUN-1004", "Only pending search runs can be rejected.", 400)
            after = uow.search_runs.reject(run_id, reason=reason)
            uow.logs.insert(
                log_type="search_log",
                action_type="search.run.reject",
                actor_type="user",
                target_type="search_runs",
                target_id=run_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"search_run": after}

    def _normalize_raw_results(self, raw_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for index, raw in enumerate(raw_results[:MAX_RAW_RESULTS], start=1):
            url = str(raw.get("url") or raw.get("href") or "").strip()
            title = str(raw.get("title") or raw.get("name") or f"Search result {index}").strip()
            snippet = str(raw.get("snippet") or raw.get("content") or raw.get("summary") or "").strip()
            if not title and not url and not snippet:
                continue
            dedupe_key = url or f"{title}|{snippet[:80]}"
            if dedupe_key in seen_urls:
                continue
            seen_urls.add(dedupe_key)
            normalized.append(
                {
                    "rank": len(normalized) + 1,
                    "title": title[:300],
                    "url": url[:1000],
                    "source_name": str(raw.get("source_name") or raw.get("source") or raw.get("domain") or "").strip()[:160],
                    "snippet": snippet[:MAX_SNIPPET_CHARS],
                    "published_at": raw.get("published_at") or raw.get("date"),
                    "credibility_label": str(raw.get("credibility_label") or "unverified"),
                    "metadata": raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {},
                }
            )
        return normalized

    def _build_evidence_pack(
        self,
        *,
        query_text: str,
        raw_results: list[dict[str, Any]],
        conflicts: list[str],
        missing_info: list[str],
    ) -> dict[str, Any]:
        key_facts: list[str] = []
        sources_used: list[dict[str, Any]] = []
        for item in raw_results:
            title = str(item.get("title") or "Untitled")
            snippet = str(item.get("snippet") or "")
            if snippet:
                key_facts.append(f"{title}: {snippet[:240]}")
            sources_used.append(
                {
                    "rank": item.get("rank"),
                    "title": title,
                    "url": item.get("url") or "",
                    "source_name": item.get("source_name") or "",
                    "credibility_label": item.get("credibility_label") or "unverified",
                }
            )
        lines = [f"Search evidence pack for query: {query_text.strip()}"]
        lines.append("Boundary: this is evidence for the main model; the search layer does not produce the final answer or make permission decisions.")
        if key_facts:
            lines.append("Key facts from retrieved sources:")
            lines.extend(f"- {fact}" for fact in key_facts[:10])
        else:
            lines.append("No retrieved source facts are available in this M27 run.")
        if conflicts:
            lines.append("Conflicts or uncertainty:")
            lines.extend(f"- {item}" for item in conflicts[:10])
        if missing_info:
            lines.append("Missing information:")
            lines.extend(f"- {item}" for item in missing_info[:10])
        return {
            "compressed_context_for_main_model": "\n".join(lines)[:MAX_SUMMARY_CHARS],
            "key_facts": key_facts,
            "sources_used": sources_used,
            "duplicate_sources": [],
            "uncertain_or_conflicting": conflicts,
            "missing_info": missing_info,
            "warnings": ["M27 stores source metadata and summaries only; raw pages are not stored as full articles."],
            "source_count": len(raw_results),
        }

    def _insert_evidence_items(self, uow: SQLiteUnitOfWork, *, run_id: str, raw_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        assert uow.search_evidence_items is not None
        items: list[dict[str, Any]] = []
        for item in raw_results:
            items.append(
                uow.search_evidence_items.create(
                    search_run_id=run_id,
                    rank=int(item.get("rank") or len(items) + 1),
                    title=str(item.get("title") or ""),
                    url=str(item.get("url") or ""),
                    source_name=str(item.get("source_name") or ""),
                    snippet=str(item.get("snippet") or ""),
                    published_at=item.get("published_at"),
                    credibility_label=str(item.get("credibility_label") or "unverified"),
                    used_in_answer=True,
                    metadata=item.get("metadata") if isinstance(item.get("metadata"), dict) else {},
                )
            )
        return items

    def _upsert_canvas_search(self, uow: SQLiteUnitOfWork, *, run: dict[str, Any], items: list[dict[str, Any]]) -> None:
        owner_type = "project" if run.get("project_id") else "conversation"
        owner_id = str(run.get("project_id") or run.get("conversation_id"))
        state = uow.canvas_states.get_by_owner(owner_type=owner_type, owner_id=owner_id)
        if state is None:
            state = uow.canvas_states.ensure(owner_type=owner_type, owner_id=owner_id)
        tab_key = f"search-{str(run['id'])[:8]}"
        content = {
            "search_run_id": run["id"],
            "query_text": run["query_text"],
            "status": run["status"],
            "summary_text": run.get("summary_text") or "",
            "source_count": run.get("source_count") or len(items),
            "sources": [
                {"title": item.get("title"), "url": item.get("url"), "source_name": item.get("source_name")}
                for item in items[:10]
            ],
        }
        uow.canvas_tabs.upsert(
            canvas_state_id=str(state["id"]),
            tab_key=tab_key,
            title=f"Search: {str(run['query_text'])[:40]}",
            tab_kind="search_report",
            source_type="search_run",
            source_id=str(run["id"]),
            content_snapshot=json.dumps(content, ensure_ascii=False, sort_keys=True),
            is_pinned=False,
        )
        uow.canvas_states.set_active_tab(str(state["id"]), active_tab_key=tab_key)
