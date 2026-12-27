"""把自然语言变成 Query。配置了大模型就用大模型，否则用关键词规则。"""
import asyncio
import json
import logging
import os
import re
from datetime import date, timedelta

import httpx

from .models import Query

log = logging.getLogger(__name__)

CITIES = {
    "柏林": "Berlin", "布拉格": "Prague", "维也纳": "Vienna", "慕尼黑": "Munich",
    "巴黎": "Paris", "阿姆斯特丹": "Amsterdam", "布鲁塞尔": "Brussels",
    "苏黎世": "Zurich", "布达佩斯": "Budapest", "哥本哈根": "Copenhagen",
    "汉堡": "Hamburg", "华沙": "Warsaw", "法兰克福": "Frankfurt", "米兰": "Milano",
}
MODE_WORDS = {"rail": "火车|高铁|列车", "bus": "大巴|巴士|汽车", "plane": "飞机|航班", "ferry": "轮渡|坐船"}


def relative_date(text: str, today: date) -> date | None:
    """“明天”“下周五”这类说法由代码计算，大模型算星期容易出错。"""
    for word, days in (("后天", 2), ("明天", 1), ("今天", 0)):
        if word in text:
            return today + timedelta(days=days)
    if m := re.search(r"(下*)(?:个)?(?:周|星期|礼拜)([一二三四五六日天])", text):
        weekday = "一二三四五六日".index(m[2].replace("天", "日"))
        if m[1]:  # 下周X：按周一为一周的开始
            return today + timedelta(days=7 * len(m[1]) - today.weekday() + weekday)
        return today + timedelta(days=(weekday - today.weekday()) % 7)
    return None


def rule_parse(text: str, previous: Query | None, today: date) -> Query:
    q = previous.model_copy(deep=True) if previous else Query()

    found = sorted((text.find(zh), zh) for zh in CITIES if zh in text)
    origin = next((CITIES[c] for _, c in found if re.search(f"从\\s*{c}|{c}\\s*(出发|到|去)", text)), None)
    destination = next((CITIES[c] for _, c in found if re.search(f"(到|去|前往)\\s*{c}", text)), None)
    if origin:
        q.origin = origin
    if destination and destination != origin:
        q.destination = destination

    if day := relative_date(text, today):
        q.date = day.isoformat()
    if m := re.search(r"\d{4}-\d{2}-\d{2}", text):
        q.date = m.group()

    for mode, words in MODE_WORDS.items():
        if re.search(f"(不坐|不要|不想坐|排除)\\s*({words})", text):
            if mode not in q.exclude:
                q.exclude.append(mode)
        elif re.search(f"(可以坐|也可以|改坐)\\s*({words})", text) and mode in q.exclude:
            q.exclude.remove(mode)

    if "直达" in text:
        q.max_transfers = 0
    elif m := re.search(r"(最多|不超过)\s*换乘?\s*(\d+|一|两|二|三)\s*次", text):
        q.max_transfers = {"一": 1, "两": 2, "二": 2, "三": 3}.get(m[2]) or int(m[2])
        q.max_transfers = min(q.max_transfers, 10)

    if re.search("少换乘|换乘少", text):
        q.sort = "transfers"
    elif re.search("最早|早点", text):
        q.sort = "departure"
    elif re.search("最快|时间短", text):
        q.sort = "duration"
    return q


PROMPT = """你是交通查询条件解析器。今天是 {today}。
上一轮条件：{previous}
根据用户新的话更新条件，只输出 JSON，字段：
origin, destination（城市名，必须用英文，如 Hamburg，不要用中文；或 null）, date（YYYY-MM-DD 或 null）,
exclude（数组，可选值 rail/bus/plane/ferry）, max_transfers（整数或 null）,
sort（duration/departure/transfers）。用户没提到的字段沿用上一轮。"""


async def parse(text: str, previous: Query | None, today: date) -> Query:
    base, key, model = (os.getenv(k) for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"))
    if not (base and key and model):
        return rule_parse(text, previous, today)
    system = PROMPT.format(today=f"{today}（星期{'一二三四五六日'[today.weekday()]}）", previous=previous.model_dump_json() if previous else "无")
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            body = {"model": model, "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": text},
            ]}
            if "bigmodel.cn" in base:
                body["thinking"] = {"type": "disabled"}  # 只做条件提取，不需要深度思考
            for wait in (3, 8, None):
                r = await client.post(f"{base.rstrip('/')}/chat/completions",
                                      headers={"Authorization": f"Bearer {key}"}, json=body)
                if r.status_code != 429 or wait is None:
                    break
                log.warning("大模型返回 429，%s 秒后重试：%s", wait, r.text[:300])
                await asyncio.sleep(wait)
            if r.is_error:
                log.warning("大模型接口返回 %s：%s", r.status_code, r.text[:300])
            r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        data = json.loads(content[content.index("{"): content.rindex("}") + 1])
        # 模型常把没提到的字段填成 null，去掉后使用默认值
        q = Query.model_validate({k: v for k, v in data.items() if v is not None})
        # 模型有时返回中文城市名
        for field in ("origin", "destination"):
            if name := getattr(q, field):
                setattr(q, field, CITIES.get(name.removesuffix("市"), name))
        if day := relative_date(text, today):
            q.date = day.isoformat()
        elif q.date and q.date < today.isoformat():
            q.date = None  # 过去的日期一定是算错了
        return q
    except (httpx.HTTPError, KeyError, ValueError) as e:
        log.warning("大模型解析失败，改用规则解析：%s", e)
        return rule_parse(text, previous, today)
