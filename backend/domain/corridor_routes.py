"""Register seat cards, track corridor sightings and take a room-specific survey."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import corridor_reviews, hall_sweeps, placards
from domain.contracts import PlacardInput, SightingInput, SweepInput

router = APIRouter(tags=["临牌纠放与双厅巡查"])


@router.post("/banquets/{code}/placards", status_code=201)
def register(code: str, body: PlacardInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return placards.register(conn, code, body)


@router.post("/placards/{code}/sightings", status_code=201)
def sighting(code: str, body: SightingInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return placards.sight(conn, code, body, actor["username"])


@router.post("/placards/{code}/hall-reviews", status_code=202)
def shortlist(code: str, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return corridor_reviews.submit(conn, code)


@router.post("/banquets/{code}/halls/{hall}/sweeps", status_code=201)
def sweep(code: str, hall: str, body: SweepInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return hall_sweeps.record(conn, code, hall, body, actor["username"])
