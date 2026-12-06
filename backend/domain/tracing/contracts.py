"""寻牌值班相关的请求体。"""
from pydantic import Field

from domain.contracts import Input, Key


class ShiftInput(Input):
    event: Key
    label: Key
    quota: int = Field(gt=0, le=999)


class TraceItemInput(Input):
    placard: Key
    note: str = Field(default="", max_length=240)


class ClaimInput(Input):
    placard: Key | None = None
