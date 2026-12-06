"""Guard banquet mutations once the venue accepts the opening docket."""
from core.errors import DomainError


def event(conn, code, *, lock=False):
    query = "SELECT * FROM banquet_events WHERE code=%s"
    if lock:
        query += " FOR UPDATE"
    found = conn.execute(query, (code,)).fetchone()
    if not found:
        raise DomainError(404, "Banquet service event not found")
    return found


def editable(conn, code):
    record = event(conn, code, lock=True)
    if conn.execute("SELECT 1 FROM banquet_releases WHERE event=%s", (code,)).fetchone():
        raise DomainError(409, "Banquet opening already sealed the floor roster")
    return record
