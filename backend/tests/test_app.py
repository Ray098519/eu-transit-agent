from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.parser import rule_parse
from app.transit import decode_polyline, to_route

client = TestClient(app)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "mock")
    monkeypatch.delenv("LLM_API_KEY", raising=False)


def ask(message, previous=None):
    return client.post("/api/chat", json={"message": message, "previous": previous}).json()


def test_parse():
    q = rule_parse("明天从柏林去布拉格，不坐飞机，少换乘", None, date(2027, 1, 1))
    assert (q.origin, q.destination, q.date) == ("Berlin", "Prague", "2027-01-02")
    assert q.exclude == ["plane"] and q.sort == "transfers"


def test_multi_turn():
    first = ask("从柏林到布拉格")
    assert len(first["routes"]) == 3
    second = ask("不坐飞机", first["query"])
    assert len(second["routes"]) == 2
    third = ask("要直达的", second["query"])
    assert len(third["routes"]) == 1


def test_asks_for_missing_info():
    assert "出发地和目的地" in ask("你好")["reply"]


def test_polyline():
    # Google 官方文档中的编码示例
    assert decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@", 5) == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]


def test_to_route():
    place = lambda n: {"name": n, "lat": 1.0, "lon": 2.0}
    r = to_route({"duration": 600, "transfers": 0, "startTime": "s", "endTime": "e",
                  "legs": [{"mode": "LONG_DISTANCE", "from": place("a"), "to": place("b"),
                            "startTime": "s", "endTime": "e"}]})
    assert r.duration_minutes == 10 and r.legs[0].mode == "rail"
