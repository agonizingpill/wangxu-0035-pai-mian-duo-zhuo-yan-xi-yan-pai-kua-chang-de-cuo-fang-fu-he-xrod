"""Resolve numbered spots within a specific room, even when codes repeat across halls."""
from core.errors import DomainError


def validate_spot(conn, event, hall, seat):
    spot = conn.execute(
        """
        SELECT s.* FROM seat_spots s JOIN dining_halls h ON s.hall=h.code
        WHERE h.event=%s AND s.hall=%s AND s.seat=%s
        """, (event, hall, seat),
    ).fetchone()
    if not spot:
        raise DomainError(409, "Seat code does not exist in this banquet hall")
    return spot


def layout(conn, event):
    return conn.execute(
        """
        SELECT h.code,h.hall_name,s.seat,s.table_name FROM dining_halls h
        JOIN seat_spots s ON s.hall=h.code WHERE h.event=%s ORDER BY h.code,s.seat
        """, (event,),
    ).fetchall()
