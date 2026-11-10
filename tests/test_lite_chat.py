"""Lite chat: one-step setup, per-AI memory isolation, streaming, stop."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.lite import build_context
from private_ai_terminal.services.database_service import DatabaseService


def make_client(tmp_path: Path) -> TestClient:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return TestClient(create_app(settings))


def events(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def setup_ai(client: TestClient, name: str, persona: str = "") -> dict:
    providers = client.get("/api/lite/bootstrap").json()["providers"]
    provider = providers[0] if providers else client.post(
        "/api/lite/providers", json={"name": "demo", "base_url": "mock://demo", "api_key": "sk-secret-value"}
    ).json()["provider"]
    return client.post("/api/lite/ais", json={"name": name, "persona": persona, "provider_id": provider["id"], "model": "mock-model"}).json()["ai"]


def test_lite_page_and_key_never_leaves_the_server(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.get("/lite").status_code == 200
    setup_ai(client, "A")
    boot = client.get("/api/lite/bootstrap")
    assert boot.status_code == 200
    assert "sk-secret-value" not in boot.text
    assert boot.json()["providers"][0]["has_key"] is True
    assert client.post("/api/lite/providers/probe", json={"base_url": "mock://demo"}).json()["models"] == ["mock-model"]


def test_lite_chat_streams_saves_and_regenerates(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    ai = setup_ai(client, "A")
    chat = client.post("/api/lite/chats", json={"ai_id": ai["id"]}).json()["chat"]
    sent = events(client.post(f"/api/lite/chats/{chat['id']}/send", json={"content": "你好呀"}))
    assert sent[0]["t"] == "user" and sent[-1]["t"] == "done"
    assert "".join(e["d"] for e in sent if e["t"] == "delta") == sent[-1]["message"]["content"]
    assert client.get("/api/lite/bootstrap").json()["chats"][0]["title"] == "你好呀"
    again = events(client.post(f"/api/lite/chats/{chat['id']}/regenerate"))
    assert again[-1]["t"] == "done"
    messages = client.get(f"/api/lite/chats/{chat['id']}/messages").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert client.post(f"/api/lite/chats/{chat['id']}/stop").json() == {"ok": True, "was_running": False}


def test_lite_memory_is_isolated_between_ais(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    first, second = setup_ai(client, "甲", "你是甲。"), setup_ai(client, "乙")
    client.post("/api/lite/memories", json={"ai_id": first["id"], "content": "只有甲知道的事"})
    client.post("/api/lite/memories", json={"ai_id": None, "content": "大家都知道的事"})
    store = client.app.state.lite_store
    chats = {ai["id"]: store.create_chat(ai["id"]) for ai in (first, second)}
    store.add_message(chats[first["id"]]["id"], "user", "甲的私聊内容")
    store.add_message(chats[second["id"]]["id"], "user", "乙的私聊内容")

    seen_by_first = json.dumps(build_context(store, chats[first["id"]], first), ensure_ascii=False)
    seen_by_second = json.dumps(build_context(store, chats[second["id"]], second), ensure_ascii=False)
    assert "你是甲。" in seen_by_first and "只有甲知道的事" in seen_by_first and "大家都知道的事" in seen_by_first
    assert "大家都知道的事" in seen_by_second
    assert "只有甲知道的事" not in seen_by_second and "甲的私聊内容" not in seen_by_second
    assert "乙的私聊内容" not in seen_by_first

    client.delete(f"/api/lite/ais/{first['id']}")
    assert client.get(f"/api/lite/memories?ai_id={first['id']}").json() == {"own": [], "shared": store.memories(None)}
    assert [c["ai_id"] for c in client.get("/api/lite/bootstrap").json()["chats"]] == [second["id"]]


def test_lite_unconfigured_ai_gets_a_plain_message(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    ai = client.post("/api/lite/ais", json={"name": "空"}).json()["ai"]
    chat = client.post("/api/lite/chats", json={"ai_id": ai["id"]}).json()["chat"]
    response = client.post(f"/api/lite/chats/{chat['id']}/send", json={"content": "hi"})
    assert response.status_code == 400 and response.json()["error"]["code"] == "PTA-LITE-SETUP"
