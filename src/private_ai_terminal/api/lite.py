"""Lite chat routes: AIs with their own persona and memory, plain chats, one-step setup.

This is deliberately small. What a model receives is exactly:
persona + shared memory + that AI's own memory + the recent messages of one chat.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.lite.llm import MOCK_PREFIX, LLMError, chat_once, chat_stream, list_models
from private_ai_terminal.lite.store import LiteStore

router = APIRouter(prefix="/api/lite", tags=["lite"])

CONTEXT_MESSAGES = 40
_STOP_FLAGS: dict[str, threading.Event] = {}  # chat_id -> "the user pressed stop"
SUMMARY_PROMPT = (
    "把下面这段对话里值得长期记住的事，整理成 3 到 6 条简短要点，每条一行，以“- ”开头。"
    "只写事实、约定和对方的偏好，不要客套，不要解释。"
)


class ProviderPayload(BaseModel):
    name: str = ""
    base_url: str
    api_key: str | None = Field(default=None, repr=False)
    models: list[str] | None = None


class ProbePayload(BaseModel):
    base_url: str
    api_key: str | None = Field(default=None, repr=False)
    provider_id: str | None = None


class AIPayload(BaseModel):
    name: str
    persona: str = ""
    provider_id: str | None = None
    model: str = ""


class ChatCreatePayload(BaseModel):
    ai_id: str


class ChatUpdatePayload(BaseModel):
    title: str | None = None
    pinned: bool | None = None


class SendPayload(BaseModel):
    content: str


class MemoryPayload(BaseModel):
    ai_id: str | None = None
    content: str


class MemoryUpdatePayload(BaseModel):
    content: str


def _store(request: Request) -> LiteStore:
    store = getattr(request.app.state, "lite_store", None)
    if store is None:
        store = LiteStore(request.app.state.settings.data_dir)
        request.app.state.lite_store = store
    return store


def _missing(what: str) -> AppError:
    return AppError("PTA-LITE-0404", f"找不到这个{what}，可能已经被删掉了。", 404)


def _secret(store: LiteStore, provider_id: str | None) -> dict[str, Any] | None:
    """Saved URL + key of one provider, or None if it is gone."""
    if not provider_id:
        return None
    try:
        return store.provider_secret(provider_id)
    except Exception as exc:  # e.g. the key was encrypted under another Windows account
        raise AppError("PTA-LITE-KEY", "保存的 Key 读不出来了，去 设置 → 模型接口 里重新填一次 Key。", 400) from exc


def _clean_url(value: str) -> str:
    url = value.strip().rstrip("/")
    if not url:
        raise AppError("PTA-LITE-0400", "URL 不能为空。", 400)
    return url


# ---- setup ---------------------------------------------------------------
@router.get("/bootstrap")
def lite_bootstrap(request: Request) -> dict[str, Any]:
    store = _store(request)
    return {"providers": store.providers(), "ais": store.ais(), "chats": store.chats(), "data_file": str(store.path)}


@router.post("/providers/probe")
def lite_probe_provider(payload: ProbePayload, request: Request) -> dict[str, Any]:
    """Fetch the model list. Also fixes the common "forgot /v1" mistake."""
    store = _store(request)
    url = _clean_url(payload.base_url)
    key = payload.api_key
    if key is None and payload.provider_id:
        secret = _secret(store, payload.provider_id)
        key = secret["api_key"] if secret else ""
    candidates = [url] if url.endswith("/v1") or url.startswith(MOCK_PREFIX) else [url, url + "/v1"]
    last_error: LLMError | None = None
    for candidate in candidates:
        try:
            return {"base_url": candidate, "models": list_models(candidate, key or "")}
        except LLMError as exc:
            last_error = exc
    raise AppError("PTA-LITE-PROVIDER", str(last_error), 400)


@router.post("/providers")
def lite_create_provider(payload: ProviderPayload, request: Request) -> dict[str, Any]:
    url = _clean_url(payload.base_url)
    name = payload.name.strip() or url.split("//")[-1].split("/")[0]
    return {"provider": _store(request).save_provider(None, name=name, base_url=url, api_key=(payload.api_key or "").strip(), models=payload.models)}


@router.put("/providers/{provider_id}")
def lite_update_provider(provider_id: str, payload: ProviderPayload, request: Request) -> dict[str, Any]:
    store = _store(request)
    if not any(p["id"] == provider_id for p in store.providers()):
        raise _missing("接口")
    url = _clean_url(payload.base_url)
    name = payload.name.strip() or url.split("//")[-1].split("/")[0]
    # api_key None or empty = keep the saved key.
    key = payload.api_key.strip() if payload.api_key and payload.api_key.strip() else None
    return {"provider": store.save_provider(provider_id, name=name, base_url=url, api_key=key, models=payload.models)}


@router.delete("/providers/{provider_id}")
def lite_delete_provider(provider_id: str, request: Request) -> dict[str, Any]:
    _store(request).delete_provider(provider_id)
    return {"ok": True}


@router.post("/ais")
def lite_create_ai(payload: AIPayload, request: Request) -> dict[str, Any]:
    if not payload.name.strip():
        raise AppError("PTA-LITE-0400", "给它起个名字吧。", 400)
    return {"ai": _store(request).save_ai(None, name=payload.name.strip(), persona=payload.persona, provider_id=payload.provider_id, model=payload.model.strip())}


@router.put("/ais/{ai_id}")
def lite_update_ai(ai_id: str, payload: AIPayload, request: Request) -> dict[str, Any]:
    store = _store(request)
    if store.ai(ai_id) is None:
        raise _missing(" AI")
    if not payload.name.strip():
        raise AppError("PTA-LITE-0400", "名字不能为空。", 400)
    return {"ai": store.save_ai(ai_id, name=payload.name.strip(), persona=payload.persona, provider_id=payload.provider_id, model=payload.model.strip())}


@router.delete("/ais/{ai_id}")
def lite_delete_ai(ai_id: str, request: Request) -> dict[str, Any]:
    _store(request).delete_ai(ai_id)
    return {"ok": True}


# ---- chats ---------------------------------------------------------------
@router.post("/chats")
def lite_create_chat(payload: ChatCreatePayload, request: Request) -> dict[str, Any]:
    store = _store(request)
    if store.ai(payload.ai_id) is None:
        raise _missing(" AI")
    return {"chat": store.create_chat(payload.ai_id)}


@router.patch("/chats/{chat_id}")
def lite_update_chat(chat_id: str, payload: ChatUpdatePayload, request: Request) -> dict[str, Any]:
    chat = _store(request).update_chat(chat_id, title=payload.title, pinned=payload.pinned)
    if chat is None:
        raise _missing("聊天")
    return {"chat": chat}


@router.delete("/chats/{chat_id}")
def lite_delete_chat(chat_id: str, request: Request) -> dict[str, Any]:
    _store(request).delete_chat(chat_id)
    return {"ok": True}


@router.get("/chats/{chat_id}/messages")
def lite_list_messages(chat_id: str, request: Request) -> dict[str, Any]:
    store = _store(request)
    if store.chat(chat_id) is None:
        raise _missing("聊天")
    return {"messages": store.messages(chat_id)}


@router.delete("/messages/{message_id}")
def lite_delete_message(message_id: str, request: Request) -> dict[str, Any]:
    _store(request).delete_message(message_id)
    return {"ok": True}


def _resolve_target(store: LiteStore, chat_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    chat = store.chat(chat_id)
    if chat is None:
        raise _missing("聊天")
    ai = store.ai(chat["ai_id"])
    if ai is None:
        raise _missing(" AI")
    secret = _secret(store, ai["provider_id"])
    if secret is None or not ai["model"]:
        raise AppError("PTA-LITE-SETUP", f"“{ai['name']}”还没选接口和模型，去 设置 → AI 里选一下。", 400)
    return chat, ai, secret


def build_context(store: LiteStore, chat: dict[str, Any], ai: dict[str, Any]) -> list[dict[str, str]]:
    """Everything one AI is allowed to see: its persona, shared memory, its own memory, this chat."""
    parts = [ai["persona"].strip() or f"你是{ai['name']}。"]
    shared = [m["content"].strip() for m in store.memories(None)]
    own = [m["content"].strip() for m in store.memories(ai["id"])]
    if shared:
        parts.append("【共享记忆：关于用户、所有 AI 都知道的事】\n" + "\n".join(f"- {item}" for item in shared))
    if own:
        parts.append("【你自己的记忆：只有你知道的事】\n" + "\n".join(f"- {item}" for item in own))
    parts.append("现在的时间：" + time.strftime("%Y-%m-%d %H:%M"))
    history = [{"role": m["role"], "content": m["content"]} for m in store.messages(chat["id"])][-CONTEXT_MESSAGES:]
    while history and history[0]["role"] != "user":
        history.pop(0)
    return [{"role": "system", "content": "\n\n".join(parts)}, *history]


def _event(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def _reply_stream(store: LiteStore, chat: dict[str, Any], ai: dict[str, Any], secret: dict[str, Any], user_message: dict[str, Any] | None) -> StreamingResponse:
    messages = build_context(store, chat, ai)

    def generate() -> Iterator[str]:
        pieces: list[str] = []
        saved = False
        stop = threading.Event()
        _STOP_FLAGS[chat["id"]] = stop
        stream = chat_stream(secret["base_url"], secret["api_key"], ai["model"], messages)
        if user_message is not None:
            yield _event({"t": "user", "message": user_message, "chat": store.chat(chat["id"])})
        try:
            for piece in stream:
                pieces.append(piece)
                yield _event({"t": "delta", "d": piece})
                if stop.is_set():
                    break
            if not "".join(pieces).strip():
                if not stop.is_set():
                    yield _event({"t": "error", "m": "模型回了空内容，可以点“重新生成”再试一次。"})
                return
            message = store.add_message(chat["id"], "assistant", "".join(pieces))
            saved = True
            yield _event({"t": "done", "message": message})
        except LLMError as exc:
            yield _event({"t": "error", "m": str(exc)})
        except Exception as exc:  # keep the page informed instead of hanging
            yield _event({"t": "error", "m": f"出了点意外：{type(exc).__name__}"})
        finally:
            stream.close()  # hang up on the provider so a stopped reply stops costing tokens
            if _STOP_FLAGS.get(chat["id"]) is stop:
                _STOP_FLAGS.pop(chat["id"], None)
            if not saved and "".join(pieces).strip():
                store.add_message(chat["id"], "assistant", "".join(pieces))

    return StreamingResponse(generate(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chats/{chat_id}/send")
def lite_send(chat_id: str, payload: SendPayload, request: Request) -> StreamingResponse:
    store = _store(request)
    content = payload.content.strip()
    if not content:
        raise AppError("PTA-LITE-0400", "消息不能为空。", 400)
    chat, ai, secret = _resolve_target(store, chat_id)
    user_message = store.add_message(chat_id, "user", content)
    if not chat["title"]:
        store.update_chat(chat_id, title=content.splitlines()[0][:24])
    return _reply_stream(store, chat, ai, secret, user_message)


@router.post("/chats/{chat_id}/regenerate")
def lite_regenerate(chat_id: str, request: Request) -> StreamingResponse:
    """Drop the last AI reply (if any) and answer the last user message again."""
    store = _store(request)
    chat, ai, secret = _resolve_target(store, chat_id)
    history = store.messages(chat_id)
    if history and history[-1]["role"] == "assistant":
        store.delete_message(history[-1]["id"])
        history.pop()
    if not history:
        raise AppError("PTA-LITE-0400", "这个聊天里还没有消息。", 400)
    return _reply_stream(store, chat, ai, secret, None)


@router.post("/chats/{chat_id}/stop")
def lite_stop(chat_id: str) -> dict[str, Any]:
    """Stop the reply that is being written. What was written so far is kept."""
    flag = _STOP_FLAGS.get(chat_id)
    if flag is not None:
        flag.set()
    return {"ok": True, "was_running": flag is not None}


@router.post("/chats/{chat_id}/summarize")
def lite_summarize(chat_id: str, request: Request) -> dict[str, Any]:
    """Ask the model for a few memory-worthy points. Nothing is saved here."""
    store = _store(request)
    _chat, ai, secret = _resolve_target(store, chat_id)
    history = store.messages(chat_id)[-CONTEXT_MESSAGES:]
    if not history:
        raise AppError("PTA-LITE-0400", "这个聊天里还没有消息。", 400)
    transcript = "\n".join(("用户：" if m["role"] == "user" else f"{ai['name']}：") + m["content"] for m in history)
    try:
        text = chat_once(secret["base_url"], secret["api_key"], ai["model"], [{"role": "system", "content": SUMMARY_PROMPT}, {"role": "user", "content": transcript}])
    except LLMError as exc:
        raise AppError("PTA-LITE-PROVIDER", str(exc), 400) from exc
    return {"text": text.strip()}


# ---- memory --------------------------------------------------------------
@router.get("/memories")
def lite_list_memories(request: Request, ai_id: str | None = None) -> dict[str, Any]:
    store = _store(request)
    return {"own": store.memories(ai_id) if ai_id else [], "shared": store.memories(None)}


@router.post("/memories")
def lite_add_memory(payload: MemoryPayload, request: Request) -> dict[str, Any]:
    store = _store(request)
    if not payload.content.strip():
        raise AppError("PTA-LITE-0400", "记忆内容不能为空。", 400)
    if payload.ai_id and store.ai(payload.ai_id) is None:
        raise _missing(" AI")
    return {"memory": store.add_memory(payload.ai_id or None, payload.content.strip())}


@router.put("/memories/{memory_id}")
def lite_update_memory(memory_id: str, payload: MemoryUpdatePayload, request: Request) -> dict[str, Any]:
    if not payload.content.strip():
        raise AppError("PTA-LITE-0400", "记忆内容不能为空。", 400)
    _store(request).update_memory(memory_id, payload.content.strip())
    return {"ok": True}


@router.delete("/memories/{memory_id}")
def lite_delete_memory(memory_id: str, request: Request) -> dict[str, Any]:
    _store(request).delete_memory(memory_id)
    return {"ok": True}
