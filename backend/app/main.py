from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

from .agent import graph
from .models import ChatRequest, ChatResponse
from .transit import demo_mode

load_dotenv(Path(__file__).parent.parent / ".env")
app = FastAPI(title="EU Transit Agent")


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    state = await graph.ainvoke({"message": req.message, "previous": req.previous})
    return ChatResponse(reply=state["reply"], query=state["query"],
                        routes=state["routes"], demo_data=demo_mode())
