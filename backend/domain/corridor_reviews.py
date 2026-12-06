"""Queue a review for a physical placard and retain roster or sighting context."""
from core.errors import DomainError
from core.jobs import enqueue
from domain.event_book import editable
from domain.floor_state import for_event
from domain.hall_text_model import classify
from domain.placards import card


def submit(conn, code):
    plate = card(conn, code)
    editable(conn, plate["event"])
    return enqueue(conn, "review_banquet_placard", {"placard": code})


def calculate(conn, code):
    plate = card(conn, code)
    event = editable(conn, plate["event"])
    review = next(row for row in for_event(conn, plate["event"], event["active_edition"])
                  if row["guest_code"] == plate["guest_code"])
    if review["expected"] is None:
        raise DomainError(409, "Removed guest has no text on this roster edition; send the card to storage")
    rows = conn.execute(
        """
        SELECT a.reference,a.hall,a.dispatch_text FROM announcement_examples a
        JOIN dining_halls h ON h.code=a.hall WHERE h.event=%s ORDER BY a.reference LIMIT 300
        """, (plate["event"],),
    ).fetchall()
    return {"placard": code, "edition": event["active_edition"], "status": review["status"],
            "expected_hall": review["expected"]["hall"], "observed_hall": review["found"]["observed_hall"],
            **classify(rows, review["expected"]["placard_text"])}
