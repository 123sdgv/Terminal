"""Minimal OpenAI-compatible client for the lite chat UI (standard library only).

Errors are turned into short messages the user can act on. The API key is
never included in an error message.
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any

MOCK_PREFIX = "mock://"


class LLMError(Exception):
    """A provider problem, already worded for the user."""


def _join(base_url: str, path: str) -> str:
    return base_url.rstrip("/") + "/" + path.lstrip("/")


def _headers(api_key: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _explain_http(exc: urllib.error.HTTPError) -> LLMError:
    try:
        body = exc.read().decode("utf-8", "replace")
    except Exception:
        body = ""
    detail = body.strip()
    try:
        parsed = json.loads(body)
        error = parsed.get("error") if isinstance(parsed, dict) else None
        if isinstance(error, dict) and error.get("message"):
            detail = str(error["message"])
        elif isinstance(error, str):
            detail = error
        elif isinstance(parsed, dict) and parsed.get("message"):
            detail = str(parsed["message"])
    except ValueError:
        pass
    detail = detail[:300]
    if exc.code in (401, 403):
        return LLMError(f"接口拒绝了这个 Key（{exc.code}）。{detail}")
    if exc.code == 404:
        return LLMError(f"地址或模型名不对（404）。URL 一般以 /v1 结尾。{detail}")
    if exc.code == 429:
        return LLMError(f"请求太频繁或额度用完了（429）。{detail}")
    return LLMError(f"接口返回错误 {exc.code}。{detail}")


def _open(request: urllib.request.Request, timeout: float):
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        raise _explain_http(exc) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise LLMError("接口超时了，稍后再试。") from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"连不上这个地址，检查 URL、网络或代理。（{exc.reason}）") from exc
    except ValueError as exc:
        raise LLMError("URL 格式不对，要以 http:// 或 https:// 开头。") from exc


def list_models(base_url: str, api_key: str, timeout: float = 20.0) -> list[str]:
    if base_url.startswith(MOCK_PREFIX):
        return ["mock-model"]
    request = urllib.request.Request(_join(base_url, "/models"), headers=_headers(api_key), method="GET")
    with _open(request, timeout) as response:
        raw = response.read().decode("utf-8", "replace")
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise LLMError("这个地址返回的不是模型列表，URL 可能少了 /v1。") from exc
    data = parsed.get("data") if isinstance(parsed, dict) else parsed
    if not isinstance(data, list):
        raise LLMError("这个地址返回的不是模型列表，URL 可能少了 /v1。")
    return sorted({str(item["id"]) for item in data if isinstance(item, dict) and item.get("id")})


def _mock_stream(messages: list[dict[str, str]]) -> Iterator[str]:
    last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    system = messages[0]["content"] if messages and messages[0]["role"] == "system" else ""
    reply = f"（离线试用，没有连真实模型）\n\n我收到了：{last}\n\n这次一共带了 {len(messages)} 条上下文，其中人设和记忆共 {len(system)} 个字。"
    for index in range(0, len(reply), 6):
        time.sleep(0.02)
        yield reply[index:index + 6]


def chat_stream(base_url: str, api_key: str, model: str, messages: list[dict[str, str]], timeout: float = 180.0) -> Iterator[str]:
    """Yield reply text piece by piece. Works with streaming and non-streaming servers."""
    if base_url.startswith(MOCK_PREFIX):
        yield from _mock_stream(messages)
        return
    payload: dict[str, Any] = {"model": model, "messages": messages, "stream": True}
    request = urllib.request.Request(
        _join(base_url, "/chat/completions"),
        data=json.dumps(payload).encode("utf-8"),
        headers=_headers(api_key),
        method="POST",
    )
    with _open(request, timeout) as response:
        if "text/event-stream" not in (response.headers.get("Content-Type") or ""):
            try:
                parsed = json.loads(response.read().decode("utf-8", "replace"))
                yield str(parsed["choices"][0]["message"]["content"] or "")
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMError("接口返回的内容看不懂，可能不是 OpenAI 兼容格式。") from exc
            return
        try:
            for raw in response:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                if isinstance(chunk, dict) and chunk.get("error"):
                    error = chunk["error"]
                    raise LLMError(f"接口中途报错：{error.get('message') if isinstance(error, dict) else error}")
                choices = chunk.get("choices") if isinstance(chunk, dict) else None
                if choices:
                    piece = (choices[0].get("delta") or {}).get("content")
                    if piece:
                        yield str(piece)
        except (TimeoutError, socket.timeout) as exc:
            raise LLMError("回复到一半接口超时了。") from exc


def chat_once(base_url: str, api_key: str, model: str, messages: list[dict[str, str]], timeout: float = 120.0) -> str:
    return "".join(chat_stream(base_url, api_key, model, messages, timeout=timeout))
