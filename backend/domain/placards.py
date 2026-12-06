"""Register guest placards and retain physical sightings before and after corrections."""
import logging

from core.errors import DomainError
from domain.event_book import editable
from domain.hall_directory import validate_spot

log = logging.getLogger(__name__)


def register(conn, event, body):
    record = editable(conn, event)
    guest = conn.execute(
        "SELECT 1 FROM guest_places WHERE event=%s AND edition=%s AND guest_code=%s",
        (event, record["active_edition"], body.guest_code),
    ).fetchone()
    if guest is None:
        raise DomainError(409, "Placard requires a guest on the current roster")
    return conn.execute(
        "INSERT INTO physical_placards(code,event,guest_code) VALUES (%s,%s,%s) RETURNING *",
        (body.code, event, body.guest_code),
    ).fetchone()


def card(conn, code):
    result = conn.execute("SELECT * FROM physical_placards WHERE code=%s", (code,)).fetchone()
    if not result:
        raise DomainError(404, "Physical placard not found")
    return result


def sight(conn, code, reading, actor):
    item = card(conn, code)
    editable(conn, item["event"])
    if reading.observed_hall is not None:
        validate_spot(conn, item["event"], reading.observed_hall, reading.observed_seat)
    sighting = conn.execute(
        """
        INSERT INTO placard_sightings(placard,witness_ref,observed_hall,observed_seat,seen_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (code, reading.witness_ref, reading.observed_hall, reading.observed_seat, actor),
    ).fetchone()
    # 晚到的找回记录按牌号撤下待查项；寻牌模块缺席（如未迁移）不得影响实物登记。
    if reading.observed_hall is not None:
        try:
            from domain.tracing.service import withdraw_by_sighting

            withdraw_by_sighting(conn, code, sighting["id"])
        except Exception:
            log.exception("Tracing withdrawal failed for placard %s", code)
    return sighting
