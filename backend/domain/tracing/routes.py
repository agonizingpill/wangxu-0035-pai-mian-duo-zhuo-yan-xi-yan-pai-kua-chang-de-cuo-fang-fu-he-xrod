"""寻牌值班 HTTP 接口。"""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.tracing import service
from domain.tracing.contracts import ClaimInput, ShiftInput, TraceItemInput

router = APIRouter(tags=["寻牌值班"])


@router.post("/tracing/shifts", status_code=201)
def open_shift(body: ShiftInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return service.open_shift(conn, body, actor["username"])


@router.post("/tracing/shifts/{event_code}/handover", status_code=201)
def hand_over(event_code: str, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return service.hand_over(conn, event_code, actor["username"])


@router.post("/tracing/items", status_code=201)
def report_item(body: TraceItemInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return service.report_item(conn, body, actor["username"])


@router.post("/tracing/claims", status_code=201)
def claim(body: ClaimInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return service.claim(conn, body, actor["username"])


@router.get("/tracing/board/{event_code}")
def board(event_code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return service.shift_board(conn, event_code)


@router.get("/tracing/items/{event_code}")
def items(event_code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return service.list_items(conn, event_code)
