import logging
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

from . import llm, tool_agent
from .agent import graph
from .models import ChatRequest, ChatResponse
from .transit import demo_mode

load_dotenv(Path(__file__).parent.parent / ".env")
app = FastAPI(title="EU Transit Agent")


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    state, note = None, []
    if llm.configured():
        try:
            state = await tool_agent.run(req.message, req.previous)
        except Exception as e:  # 大模型这条路出任何错，都退回关键词解析
            logging.getLogger(__name__).warning("Agent 执行失败：%r", e)
            note = ["大模型暂不可用，改用关键词解析"]
    if state is None:
        state = await graph.ainvoke({"message": req.message, "previous": req.previous})
    return ChatResponse(reply=state["reply"], query=state["query"], routes=state["routes"],
                        demo_data=demo_mode(), steps=note + state.get("steps", []))
