"""路线数据：示例数据或 Transitous（MOTIS API）。"""
import logging
import os
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import httpx

from .models import Leg, Query, Route

log = logging.getLogger(__name__)
BASE = "https://api.transitous.org/api"
STATIONS = {
    "Berlin": "Berlin Hauptbahnhof", "Prague": "Praha hlavní nádraží", "Vienna": "Wien Hauptbahnhof",
    "Munich": "München Hauptbahnhof", "Paris": "Paris Gare de Lyon", "Amsterdam": "Amsterdam Centraal",
    "Brussels": "Bruxelles-Midi", "Zurich": "Zürich HB", "Budapest": "Budapest-Keleti",
    "Copenhagen": "København H", "Hamburg": "Hamburg Hbf", "Warsaw": "Warszawa Centralna",
}
MODES = {
    "rail": ["HIGHSPEED_RAIL", "LONG_DISTANCE", "NIGHT_RAIL", "REGIONAL_RAIL", "SUBURBAN"],
    "bus": ["BUS", "COACH"],
    "plane": ["AIRPLANE"],
    "ferry": ["FERRY"],
}
ALWAYS = ["TRAM", "SUBWAY", "FUNICULAR", "AERIAL_LIFT", "OTHER"]


class TransitError(Exception):
    pass


def demo_mode() -> bool:
    return os.getenv("DATA_SOURCE", "mock") != "transitous"


def category(mode: str) -> str:
    return next((k for k, v in MODES.items() if mode in v), mode.lower())


def decode_polyline(points: str, precision: int) -> list[tuple[float, float]]:
    result, index, lat, lon = [], 0, 0, 0
    while index < len(points):
        delta = []
        for _ in range(2):
            shift = value = 0
            while True:
                byte = ord(points[index]) - 63
                index += 1
                value |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta.append(~(value >> 1) if value & 1 else value >> 1)
        lat, lon = lat + delta[0], lon + delta[1]
        result.append((lat / 10**precision, lon / 10**precision))
    return result


def to_route(it: dict) -> Route:
    legs = []
    for leg in it["legs"]:
        a, b = leg["from"], leg["to"]
        geo = leg.get("legGeometry")
        path = decode_polyline(geo["points"], geo["precision"]) if geo else []
        legs.append(Leg(
            mode=category(leg["mode"]), line=leg.get("displayName") or "",
            from_name=a["name"], to_name=b["name"],
            departure=leg["startTime"], arrival=leg["endTime"],
            path=path or [(a["lat"], a["lon"]), (b["lat"], b["lon"])],
        ))
    return Route(duration_minutes=round(it["duration"] / 60), transfers=it["transfers"],
                 departure=it["startTime"], arrival=it["endTime"], legs=legs)


async def _get(client: httpx.AsyncClient, path: str, params: dict):
    r = await client.get(BASE + path, params=params)
    r.raise_for_status()
    return r.json()


def best_stop(matches: list[dict], wanted: str) -> dict | None:
    """名字必须包含城市名；其中优先选有铁路的，再选重要度高的。"""
    key = wanted.split()[0].split("-")[0].casefold()
    named = [m for m in matches if key in m["name"].casefold()]
    rail = set(MODES["rail"]) | {"RAIL"}
    return max(named, key=lambda m: (bool(rail & set(m.get("modes") or [])), m.get("importance") or 0),
               default=None)


async def _stop(client: httpx.AsyncClient, city: str) -> dict:
    wanted = STATIONS.get(city, city)
    matches = await _get(client, "/v1/geocode", {"text": wanted, "type": "STOP"})
    stop = best_stop(matches, wanted)
    if not stop:
        raise TransitError(f"没有找到车站：{city}")
    log.warning("地点匹配：%s -> %s（%s）", city, stop["name"], stop.get("country", "?"))
    return stop


async def find_places(name: str) -> list[dict]:
    """给大模型用的地点搜索，返回最多 5 个车站。"""
    if demo_mode():
        return [{"name": STATIONS.get(name, name), "country": "示例"}]
    contact = os.getenv("CONTACT")
    if not contact:
        raise TransitError("请先在 backend/.env 里填写 CONTACT。")
    try:
        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": f"eu-transit-agent/0.1 ({contact})"}) as client:
            matches = await _get(client, "/v1/geocode", {"text": name, "type": "STOP"})
    except httpx.HTTPError as e:
        raise TransitError(f"地点搜索失败：{e}") from e
    return [{"name": m["name"], "country": m.get("country", "")} for m in matches[:5]]


def demo_routes(q: Query, day: date) -> list[Route]:
    """虚构的示例数据，只用于跑通界面，时刻与线路都不是真实班次。"""
    if (q.origin, q.destination) != ("Berlin", "Prague"):
        raise TransitError("示例数据只有“柏林到布拉格”。查其他路线请把 DATA_SOURCE 改为 transitous。")
    berlin, dresden, prague = (52.525, 13.369), (51.040, 13.732), (50.083, 14.435)
    airport_b, airport_p = (52.366, 13.503), (50.101, 14.260)

    def leg(mode, line, a, pa, b, pb, start, end):
        return Leg(mode=mode, line=line, from_name=a, to_name=b, path=[pa, pb],
                   departure=f"{day}T{start}:00+01:00", arrival=f"{day}T{end}:00+01:00")

    def route(minutes, *legs):
        return Route(duration_minutes=minutes, transfers=len(legs) - 1, legs=list(legs),
                     departure=legs[0].departure, arrival=legs[-1].arrival)

    return [
        route(260, leg("rail", "示例列车 A", "Berlin", berlin, "Praha", prague, "09:00", "13:20")),
        route(285, leg("rail", "示例列车 B", "Berlin", berlin, "Dresden", dresden, "08:00", "10:00"),
                   leg("bus", "示例大巴 C", "Dresden", dresden, "Praha", prague, "10:30", "12:45")),
        route(65, leg("plane", "示例航班 D", "BER", airport_b, "PRG", airport_p, "11:00", "12:05")),
    ]


async def search(q: Query, day: date) -> list[Route]:
    if demo_mode():
        return demo_routes(q, day)
    contact = os.getenv("CONTACT")
    if not contact:
        raise TransitError("请先在 backend/.env 里填写 CONTACT（Transitous 的使用要求）。")
    modes = ALWAYS + [m for k, v in MODES.items() if k not in q.exclude for m in v]
    start = datetime.combine(day, time(8), ZoneInfo("Europe/Berlin"))
    try:
        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": f"eu-transit-agent/0.1 ({contact})"}) as client:
            origin, destination = await _stop(client, q.origin), await _stop(client, q.destination)
            params = {
                "fromPlace": origin["id"],
                "toPlace": destination["id"],
                "time": start.isoformat(),
                "transitModes": ",".join(modes),
                "numItineraries": 5,
            }
            if q.max_transfers is not None:
                params["maxTransfers"] = q.max_transfers
            data = await _get(client, "/v6/plan", params)
    except httpx.HTTPError as e:
        raise TransitError(f"交通接口请求失败：{e}") from e
    log.warning("接口返回 %d 条路线，查询时间 %s", len(data["itineraries"]), params["time"])
    return [to_route(it) for it in data["itineraries"]]
