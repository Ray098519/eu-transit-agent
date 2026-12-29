"""关键词规则解析。没配置大模型或大模型不可用时使用。"""
import re
from datetime import date, timedelta

from .models import Query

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
