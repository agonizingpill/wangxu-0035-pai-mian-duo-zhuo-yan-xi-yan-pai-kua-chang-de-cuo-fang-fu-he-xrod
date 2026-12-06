"""Expose a held roster edition and accept the final venue release."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import door_opening, event_book, floor_state, hall_directory, hall_sweeps, roster_editions
from domain.contracts import EditionInput, OpenInput

router = APIRouter(tags=["宴席座次稿与开厅"])


@router.get("/banquets/{code}")
def docket(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        event = event_book.event(conn, code)
        return {"banquet": event, "layout": hall_directory.layout(conn, code),
                "sweeps": hall_sweeps.current(conn, code, event["active_edition"]),
                "opening": door_opening.status(conn, code)}


@router.get("/banquets/{code}/floor")
def floor(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        event = event_book.event(conn, code)
        return {"edition": event["active_edition"], "floor": floor_state.for_event(conn, code, event["active_edition"])}


@router.post("/banquets/{code}/roster-editions", status_code=201)
def roster(code: str, body: EditionInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return roster_editions.activate(conn, code, body, actor["username"])


@router.post("/banquets/{code}/opening", status_code=201)
def release(code: str, body: OpenInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return door_opening.authorize(conn, code, body, actor["username"])
