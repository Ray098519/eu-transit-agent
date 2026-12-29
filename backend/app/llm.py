"""调用兼容 OpenAI 格式的大模型接口（支持工具调用）。"""
import asyncio
import logging
import os

import httpx

log = logging.getLogger(__name__)


class LLMError(Exception):
    pass


def configured() -> bool:
    return all(os.getenv(k) for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"))


async def chat(messages: list[dict], tools: list[dict]) -> dict:
    """返回模型的一条回复消息。

    LLM_MODEL 可以写多个模型（英文逗号分隔），前一个限流时换下一个。
    """
    base = os.environ["LLM_BASE_URL"].rstrip("/")
    models = [m.strip() for m in os.environ["LLM_MODEL"].split(",") if m.strip()]
    body = {"messages": messages, "tools": tools}
    if "bigmodel.cn" in base:
        body["thinking"] = {"type": "disabled"}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            for wait in (2, 5, None):
                for model in models:
                    try:
                        r = await client.post(f"{base}/chat/completions", json={**body, "model": model},
                                              headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"})
                    except httpx.TransportError as e:  # 超时、断网等，换下一个模型
                        log.warning("模型 %s 请求失败：%r", model, e)
                        r = None
                        continue
                    if r.status_code != 429:
                        break
                    log.warning("模型 %s 返回 429：%s", model, r.text[:300])
                if (r is not None and r.status_code != 429) or wait is None:
                    break
                await asyncio.sleep(wait)
            if r is None:
                raise LLMError("请求超时或网络错误")
            if r.is_error:
                log.warning("大模型接口返回 %s：%s", r.status_code, r.text[:300])
            r.raise_for_status()
        return r.json()["choices"][0]["message"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        raise LLMError(str(e)) from e
