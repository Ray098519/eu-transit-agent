"""工具调用 Agent：由大模型决定搜索地点、查询路线还是向用户追问。

流程（LangGraph）：model -> tools -> model ...，查到路线或需要追问时结束。
"""
import json
import logging
import re
from datetime import date, timedelta
from typing import TypedDict

from langgraph.graph import END, StateGraph

from . import llm, transit
from .agent import describe, rank, today
from .models import Query, Route
from .parser import CITIES, relative_date, rule_parse

log = logging.getLogger(__name__)
MAX_MODEL_CALLS = 4


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }}


CITY = {"type": "string", "description": "城市英文名，如 Hamburg"}
TOOLS = [
    _tool("search_places", "按英文名称搜索车站。一般不需要，仅在 search_routes 查询失败后使用。",
          {"name": {"type": "string"}}, ["name"]),
    _tool("search_routes", "查询两个城市之间的公共交通路线。出发地和目的地都明确时调用。", {
        "origin": CITY, "destination": CITY,
        "date": {"type": "string", "description": "YYYY-MM-DD"},
        "exclude": {"type": "array", "items": {"type": "string", "enum": ["rail", "bus", "plane", "ferry"]}},
        "max_transfers": {"type": "integer", "description": "直达填 0"},
        "sort": {"type": "string", "enum": ["duration", "departure", "transfers"]},
    }, ["origin", "destination"]),
    _tool("ask_user", "仅当缺少出发地或目的地时向用户追问。不要追问日期。", {
        "question": {"type": "string", "description": "用中文提问"},
        "origin": CITY, "destination": CITY,
    }, ["question"]),
]

SYSTEM = """你是欧洲公共交通规划助手。今天是 {today}（星期{weekday}）。
上一轮查询条件：{previous}
用户没有提到的条件沿用上一轮。必须通过工具完成任务，不要自己编造路线、班次或价格。
只要出发地和目的地明确，就直接调用 search_routes。日期不是必填项，没说日期默认明天，绝对不要追问日期。"""


class State(TypedDict, total=False):
    text: str
    previous: Query | None
    messages: list[dict]
    calls: int
    steps: list[str]
    query: Query
    routes: list[Route]
    reply: str


def _city(name: str) -> str:
    return CITIES.get(name.strip().removesuffix("市"), name.strip())


def _modes(value) -> list[str]:
    """模型给的 exclude 格式不固定（嵌套列表、字符串等），统一成合法的列表。"""
    found = json.dumps(value)
    return [m for m in ("rail", "bus", "plane", "ferry") if m in found]


def _build_query(args: dict, state: State) -> Query:
    data = {k: v for k, v in args.items() if v not in (None, "")}
    data["exclude"] = _modes(data.get("exclude", []))
    # 用户没提到的限制条件，不采信模型自己加的
    if not re.search("换乘|直达|转车|中转", state["text"]):
        data.pop("max_transfers", None)
        args = {k: v for k, v in args.items() if k != "max_transfers"}
    if not re.search("不|别|避免|排除|除了", state["text"]):
        data["exclude"] = []
    q = Query.model_validate(data)
    q.origin, q.destination = _city(q.origin or ""), _city(q.destination or "")
    if not (q.origin and q.destination):
        raise ValueError("缺少出发地或目的地，请调用 ask_user")
    previous = state.get("previous")
    if day := relative_date(state["text"], today()):
        q.date = day.isoformat()
    elif not q.date and previous:
        q.date = previous.date
    if not q.date or q.date < today().isoformat():
        q.date = (today() + timedelta(days=1)).isoformat()
    # 大模型可能漏传限制条件：沿用上一轮，再以用户原话为准
    if previous:
        q.exclude = list(dict.fromkeys(previous.exclude + q.exclude))
        if "max_transfers" not in args:
            q.max_transfers = previous.max_transfers
        if "sort" not in args:
            q.sort = previous.sort
    said = rule_parse(state["text"], q, today())
    q.exclude, q.max_transfers, q.sort = said.exclude, said.max_transfers, said.sort
    return q


async def model_node(state: State):
    message = await llm.chat(state["messages"], TOOLS)
    calls = message.get("tool_calls") or []
    if any(not (c.get("function") or {}).get("name") for c in calls):
        raise llm.LLMError(f"模型返回的工具调用格式不对：{calls}")
    update = {"messages": state["messages"] + [message], "calls": state["calls"] + 1}
    if not calls:
        update["reply"] = message.get("content") or "请告诉我出发地和目的地。"
    return update


async def tools_node(state: State):
    messages, steps, update = list(state["messages"]), list(state["steps"]), {}
    for call in state["messages"][-1]["tool_calls"]:
        name = call["function"]["name"]
        try:
            args = json.loads(call["function"]["arguments"] or "{}")
            if name == "search_places":
                place = _city(args["name"].split("(")[0].split("（")[0])
                step = f"搜索地点：{place}"
                if step in steps:
                    result = "这个地点已经搜过了。请直接调用 search_routes。"
                else:
                    steps.append(step)
                    result = await transit.find_places(place)
            elif name == "search_routes":
                q = _build_query(args, state)
                steps.append(f"查询路线：{q.origin} → {q.destination}，{q.date}")
                raw = await transit.search(q, date.fromisoformat(q.date))
                routes = rank(raw, q)
                update.update(query=q, routes=routes, reply=describe(q, routes, len(raw)))
                result = f"找到 {len(routes)} 条路线"
            elif name == "ask_user":
                known = {k: _city(args[k]) for k in ("origin", "destination") if args.get(k)}
                query = (state.get("previous") or Query()).model_copy(update=known)
                if query.origin and query.destination and not state.get("previous"):
                    result = "出发地和目的地已经明确，不要追问，请直接调用 search_routes。"
                else:
                    steps.append("向用户追问")
                    update.update(query=query, reply=args["question"])
                    result = "已提问"
            else:
                result = f"没有这个工具：{name}"
        except (ValueError, KeyError, TypeError, AttributeError, transit.TransitError) as e:
            log.warning("工具 %s 执行失败：%s", name, e)
            steps.append(f"{name} 失败：{e}")
            result = f"失败：{e}"
            update["error"] = str(e)
        messages.append({"role": "tool", "tool_call_id": call["id"],
                         "content": result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)})
        if "reply" in update:
            break
    error = update.pop("error", None)
    if "reply" not in update and state["calls"] >= MAX_MODEL_CALLS:
        update["reply"] = f"没有查到结果：{error or '尝试次数过多，请换个说法。'}"
    return {**update, "messages": messages, "steps": steps}


def build():
    g = StateGraph(State)
    g.add_node("model", model_node)
    g.add_node("tools", tools_node)
    g.set_entry_point("model")
    g.add_conditional_edges("model", lambda s: END if "reply" in s else "tools", ["tools", END])
    g.add_conditional_edges("tools", lambda s: END if "reply" in s else "model", ["model", END])
    return g.compile()


graph = build()


async def run(text: str, previous: Query | None) -> State:
    day = today()
    system = SYSTEM.format(today=day, weekday="一二三四五六日"[day.weekday()],
                           previous=previous.model_dump_json() if previous else "无")
    if said := relative_date(text, day):
        system += f"\n用户这句话指的日期是 {said}。"
    state = await graph.ainvoke({
        "text": text, "previous": previous, "calls": 0, "steps": [],
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
    })
    state.setdefault("query", previous or Query())
    state.setdefault("routes", [])
    return state
