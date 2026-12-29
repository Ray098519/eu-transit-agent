"""不依赖大模型的备用流程：解析需求 -> (信息不全则追问) -> 查询 -> 筛选排序。"""
from datetime import date, datetime, timedelta
from typing import TypedDict
from zoneinfo import ZoneInfo

from langgraph.graph import END, StateGraph

from . import parser, transit
from .models import Query, Route


class State(TypedDict, total=False):
    message: str
    previous: Query | None
    query: Query
    routes: list[Route]
    reply: str


def today() -> date:
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


async def parse_node(state: State):
    return {"query": parser.rule_parse(state["message"], state.get("previous"), today())}


def need_more(state: State) -> str:
    q = state["query"]
    return "search" if q.origin and q.destination else "ask"


def ask_node(state: State):
    q = state["query"]
    missing = "出发地和目的地" if not (q.origin or q.destination) else "出发地" if not q.origin else "目的地"
    return {"reply": f"请告诉我{missing}，例如“明天从柏林到布拉格”。", "routes": []}


async def search_node(state: State):
    q = state["query"]
    day = date.fromisoformat(q.date) if q.date else today() + timedelta(days=1)
    q = q.model_copy(update={"date": day.isoformat()})
    try:
        return {"query": q, "routes": await transit.search(q, day)}
    except transit.TransitError as e:
        return {"query": q, "routes": [], "reply": str(e)}


def rank(routes: list[Route], q: Query) -> list[Route]:
    kept = [r for r in routes
            if not any(leg.mode in q.exclude for leg in r.legs)
            and (q.max_transfers is None or r.transfers <= q.max_transfers)]
    keys = {
        "duration": lambda r: (r.duration_minutes, r.transfers),
        "transfers": lambda r: (r.transfers, r.duration_minutes),
        "departure": lambda r: datetime.fromisoformat(r.departure),
    }
    return sorted(kept, key=keys[q.sort])


def describe(q: Query, routes: list[Route], total: int) -> str:
    """回复文字由代码生成，避免大模型编造信息。"""
    names = {"rail": "火车", "bus": "大巴", "plane": "飞机", "ferry": "轮渡"}
    conditions = f"{q.date}，{q.origin} → {q.destination}"
    if q.exclude:
        conditions += "，不坐" + "、".join(names[m] for m in q.exclude)
    if q.max_transfers is not None:
        conditions += f"，最多换乘 {q.max_transfers} 次"
    if routes:
        return f"{conditions}。找到 {len(routes)} 条路线。"
    return f"{conditions}。没有符合条件的路线（接口返回 {total} 条）。"


def rank_node(state: State):
    if state.get("reply"):
        return {}
    q = state["query"]
    routes = rank(state["routes"], q)
    return {"routes": routes, "reply": describe(q, routes, len(state["routes"]))}


def build():
    g = StateGraph(State)
    for name, fn in (("parse", parse_node), ("ask", ask_node), ("search", search_node), ("rank", rank_node)):
        g.add_node(name, fn)
    g.set_entry_point("parse")
    g.add_conditional_edges("parse", need_more, ["search", "ask"])
    g.add_edge("search", "rank")
    g.add_edge("ask", END)
    g.add_edge("rank", END)
    return g.compile()


graph = build()
