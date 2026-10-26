"""REFLECT-01 reflection candidate, review, and deterministic match APIs."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.reflection_service import ReflectionService

router = APIRouter(prefix="/api/reflections", tags=["reflections"])


class ReflectionTriggerPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["literal", "regex"]
    field: Literal["command", "error", "path", "content", "tool", "any"]
    value: str = Field(min_length=1, max_length=240)


class ReflectionCandidatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    lesson: str = Field(min_length=1, max_length=2000)
    symptom: str = Field(default="", max_length=8000)
    root_cause: str = Field(default="", max_length=8000)
    correction: str = Field(default="", max_length=8000)
    prevention: str = Field(min_length=1, max_length=3000)
    scope: dict[str, Any]
    triggers: list[ReflectionTriggerPayload] = Field(min_length=1, max_length=20)
    source_signal: Literal[
        "manual",
        "tool_error",
        "validation_failure",
        "user_correction",
        "edit_reversal",
        "review",
    ] = "manual"
    confidence: float | None = Field(default=None, ge=0, le=1)
    weight: int = Field(default=1, ge=1, le=10)
    evidence: dict[str, Any] = Field(default_factory=dict)


class ReflectionRetirePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="", max_length=1000)


class ReflectionMatchPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context: dict[str, Any] = Field(default_factory=dict)
    signals: dict[str, Any]
    limit: int = Field(default=5, ge=1, le=20)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/candidates")
def capture_candidate(payload: ReflectionCandidatePayload, request: Request) -> dict[str, Any]:
    context = get_request_context(request)
    return ReflectionService(get_settings(request)).capture_candidate(
        title=payload.title,
        lesson=payload.lesson,
        symptom=payload.symptom,
        root_cause=payload.root_cause,
        correction=payload.correction,
        prevention=payload.prevention,
        scope=payload.scope,
        triggers=[trigger.model_dump() for trigger in payload.triggers],
        source_signal=payload.source_signal,
        confidence=payload.confidence,
        weight=payload.weight,
        evidence=payload.evidence,
        actor_type=context.actor_type,
        actor_id=context.actor_id,
        request_context=context,
        request_id=str(request.state.request_id),
    )


@router.get("/lessons")
def list_lessons(
    request: Request,
    lifecycle_status: Literal["captured", "candidate", "approved", "retired"] | None = Query(
        default=None
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return ReflectionService(get_settings(request)).list_lessons(
        lifecycle_status=lifecycle_status,
        limit=limit,
        offset=offset,
    )


@router.get("/lessons/{lesson_id}")
def get_lesson(lesson_id: str, request: Request) -> dict[str, Any]:
    return {"reflection_lesson": ReflectionService(get_settings(request)).get_lesson(lesson_id)}


@router.post("/lessons/{lesson_id}/propose-approve")
def propose_approve(lesson_id: str, request: Request) -> dict[str, Any]:
    return ReflectionService(get_settings(request)).propose_approve(
        lesson_id=lesson_id,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.post("/lessons/{lesson_id}/propose-retire")
def propose_retire(
    lesson_id: str, payload: ReflectionRetirePayload, request: Request
) -> dict[str, Any]:
    return ReflectionService(get_settings(request)).propose_retire(
        lesson_id=lesson_id,
        reason=payload.reason,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.post("/match")
def match_lessons(payload: ReflectionMatchPayload, request: Request) -> dict[str, Any]:
    return ReflectionService(get_settings(request)).match(
        context=payload.context,
        signals=payload.signals,
        limit=payload.limit,
        request_id=str(request.state.request_id),
    )
