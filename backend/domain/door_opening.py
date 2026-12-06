"""Issue the service release only when both rooms have fresh floor inspections."""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.event_book import editable
from domain.floor_state import for_event
from domain.hall_sweeps import current, digest_for_hall


def authorize(conn, event, request, actor):
    current_event = editable(conn, event)
    if current_event["active_edition"] != request.edition:
        raise DomainError(409, "Opening requires the current roster edition")
    halls = conn.execute("SELECT code FROM dining_halls WHERE event=%s ORDER BY code", (event,)).fetchall()
    actual = {row["hall"]: row for row in current(conn, event, request.edition)}
    if len(halls) < 2 or set(actual) != {row["code"] for row in halls}:
        raise DomainError(409, "Every hall requires a room-specific sweep on this roster edition")
    floor = for_event(conn, event, request.edition)
    for hall, sweep in actual.items():
        if sweep["observation_sha256"] != digest_for_hall(floor, hall):
            raise DomainError(409, f"Hall sightings changed after its sweep: {hall}")
    summary = [{k: sweep[k] for k in ("hall", "sheet_ref", "observation_sha256")} for sweep in actual.values()]
    return conn.execute(
        """
        INSERT INTO banquet_releases(event,edition,release_ref,survey_summary,signed_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (event, request.edition, request.release_ref, Jsonb(summary), actor),
    ).fetchone()


def status(conn, event):
    return conn.execute("SELECT * FROM banquet_releases WHERE event=%s", (event,)).fetchone()
