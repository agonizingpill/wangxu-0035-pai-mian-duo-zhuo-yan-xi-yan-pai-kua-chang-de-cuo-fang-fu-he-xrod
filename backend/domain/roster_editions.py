"""Publish a new guest placement edition and pin floor checks to its exact version."""
from core.errors import DomainError
from domain.event_book import editable
from domain.hall_directory import validate_spot


def activate(conn, code, payload, actor):
    event = editable(conn, code)
    if payload.previous_edition != event["active_edition"]:
        raise DomainError(409, "Guest roster changed; reload the active edition first")
    guests = {place.guest_code for place in payload.places}
    spots = {(place.hall, place.seat) for place in payload.places}
    if len(guests) != len(payload.places) or len(spots) != len(payload.places):
        raise DomainError(409, "Guest or hall-specific seat appears twice in the same edition")
    for place in payload.places:
        validate_spot(conn, code, place.hall, place.seat)
    edition = event["active_edition"] + 1
    record = conn.execute(
        """
        INSERT INTO roster_editions(event,edition,source_ref,recorded_by)
        VALUES (%s,%s,%s,%s) RETURNING *
        """, (code, edition, payload.source_ref, actor),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO guest_places(event,edition,guest_code,placard_text,hall,seat)
            VALUES (%s,%s,%s,%s,%s,%s)
            """, [(code, edition, row.guest_code, row.placard_text, row.hall, row.seat) for row in payload.places],
        )
    conn.execute("UPDATE banquet_events SET active_edition=%s WHERE code=%s", (edition, code))
    return record


def places(conn, code, edition):
    return conn.execute(
        """
        SELECT guest_code,placard_text,hall,seat FROM guest_places WHERE event=%s AND edition=%s ORDER BY hall,seat
        """, (code, edition),
    ).fetchall()
