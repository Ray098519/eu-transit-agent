import json

import pytest
from fastapi.testclient import TestClient

from app import llm
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def fake_env(monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "mock")
    for key in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(key, "test")


def script(monkeypatch, *calls):
    """让假的大模型按顺序返回指定的工具调用。"""
    replies = iter(calls)

    async def chat(messages, tools):
        name, args = next(replies)
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}

    monkeypatch.setattr(llm, "chat", chat)


def ask(message):
    return client.post("/api/chat", json={"message": message}).json()


def test_search_places_then_routes(monkeypatch):
    script(monkeypatch, ("search_places", {"name": "Berlin"}),
           ("search_routes", {"origin": "柏林", "destination": "布拉格", "exclude": ["plane"], "sort": None}))
    data = ask("柏林去布拉格，不坐飞机")
    assert len(data["routes"]) == 2 and len(data["steps"]) == 2
    assert data["query"]["origin"] == "Berlin"


def test_ask_user(monkeypatch):
    script(monkeypatch, ("ask_user", {"question": "从哪里出发？", "destination": "Prague"}))
    data = ask("我想去布拉格")
    assert data["reply"] == "从哪里出发？" and data["query"]["destination"] == "Prague"


def test_stops_after_repeated_failures(monkeypatch):
    script(monkeypatch, *[("search_routes", {"origin": "Rome", "destination": "Oslo"})] * 4)
    assert ask("罗马到奥斯陆")["reply"].startswith("没有查到结果")


def test_falls_back_when_model_fails(monkeypatch):
    async def chat(messages, tools):
        raise llm.LLMError("429")

    monkeypatch.setattr(llm, "chat", chat)
    data = ask("从柏林到布拉格")
    assert len(data["routes"]) == 3 and "关键词" in data["steps"][0]


def test_needless_question_is_rejected(monkeypatch):
    script(monkeypatch, ("ask_user", {"question": "哪天出发？", "origin": "柏林", "destination": "布拉格"}),
           ("search_routes", {"origin": "Berlin", "destination": "Prague"}))
    data = ask("明天从柏林到布拉格")
    assert len(data["routes"]) == 3


def test_keeps_conditions_model_forgot(monkeypatch):
    script(monkeypatch, ("search_places", {"name": "柏林"}), ("search_places", {"name": "柏林 (Berlin)"}),
           ("search_routes", {"origin": "Berlin", "destination": "Prague"}))
    data = ask("从柏林到布拉格，不坐大巴")
    assert data["query"]["exclude"] == ["bus"] and len(data["routes"]) == 2
    assert len(data["steps"]) == 2


def test_tolerates_nested_exclude(monkeypatch):
    script(monkeypatch, ("search_routes", {"origin": "Berlin", "destination": "Prague", "exclude": [["bus"]]}))
    assert ask("从柏林到布拉格，不坐大巴")["query"]["exclude"] == ["bus"]


def test_malformed_tool_call_falls_back(monkeypatch):
    async def chat(messages, tools):
        return {"role": "assistant", "tool_calls": [{"id": "c1", "function": {"arguments": "{}"}}]}

    monkeypatch.setattr(llm, "chat", chat)
    data = ask("从柏林到布拉格")
    assert len(data["routes"]) == 3 and "关键词" in data["steps"][0]


def test_ignores_invented_limits(monkeypatch):
    script(monkeypatch, ("search_routes", {"origin": "Berlin", "destination": "Prague",
                                           "max_transfers": 0, "exclude": ["plane"]}))
    query = ask("从柏林到布拉格")["query"]
    assert query["max_transfers"] is None and query["exclude"] == []
