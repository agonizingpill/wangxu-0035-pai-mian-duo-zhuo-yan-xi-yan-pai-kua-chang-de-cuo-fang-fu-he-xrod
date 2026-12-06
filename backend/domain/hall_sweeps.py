"""Record a room-specific readiness snapshot including all inbound or stray placards."""
from hashlib import sha256
import json

from core.errors import DomainError
from domain.contracts import CardStatus
from domain.event_book import editable
from domain.floor_state import for_event


def digest_for_hall(floor, hall):
    relevant = [row for row in floor if (row["expected"] and row["expected"]["hall"] == hall)
                or (row["found"] and row["found"]["observed_hall"] == hall)]
    problem = next((row for row in relevant if row["status"] != CardStatus.EXPECTED), None)
    if problem:
        raise DomainError(409, f"Hall has a missing or misplaced placard for guest {problem['guest_code']}")
    return sha256(json.dumps(relevant, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def record(conn, event, hall, survey, actor):
    service = editable(conn, event)
    if service["active_edition"] != survey.edition:
        raise DomainError(409, "Hall sweep must reference the current roster edition")
    member = conn.execute("SELECT 1 FROM dining_halls WHERE code=%s AND event=%s", (hall, event)).fetchone()
    if not member:
        raise DomainError(404, "Hall does not serve this banquet")
    snapshot = digest_for_hall(for_event(conn, event, survey.edition), hall)
    return conn.execute(
        """
        INSERT INTO hall_sweeps(event,edition,hall,sheet_ref,observation_sha256,audited_by)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *
        """, (event, survey.edition, hall, survey.sheet_ref, snapshot, actor),
    ).fetchone()


def current(conn, event, edition):
    return conn.execute(
        """
        SELECT DISTINCT ON(hall) * FROM hall_sweeps WHERE event=%s AND edition=%s
        ORDER BY hall,id DESC
        """, (event, edition),
    ).fetchall()
