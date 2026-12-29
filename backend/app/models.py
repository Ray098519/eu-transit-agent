from typing import Literal
from pydantic import BaseModel, Field

Mode = Literal["rail", "bus", "plane", "ferry"]


class Query(BaseModel):
    """从用户的话里解析出来的查询条件。"""
    origin: str | None = None          # 城市名（英文）
    destination: str | None = None
    date: str | None = None            # YYYY-MM-DD
    exclude: list[Mode] = Field(default_factory=list)
    max_transfers: int | None = Field(default=None, ge=0, le=10)
    sort: Literal["duration", "departure", "transfers"] = "duration"


class Leg(BaseModel):
    mode: str
    line: str = ""
    from_name: str
    to_name: str
    departure: str
    arrival: str
    path: list[tuple[float, float]]    # [(纬度, 经度)]


class Route(BaseModel):
    duration_minutes: int
    transfers: int
    departure: str
    arrival: str
    legs: list[Leg]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    previous: Query | None = None      # 上一轮的条件，用于多轮对话


class ChatResponse(BaseModel):
    reply: str
    query: Query
    routes: list[Route] = Field(default_factory=list)
    demo_data: bool
    steps: list[str] = Field(default_factory=list)   # 本次调用过的工具
