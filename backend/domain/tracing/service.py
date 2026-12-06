"""寻牌值班业务：当班名额、待查项、编号领牌与交班。"""
from datetime import datetime, timezone

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.event_book import event
from domain.floor_state import for_event
from domain.hall_text_model import classify
from domain.placards import card
from domain.tracing import screening

ITEM_FIELDS = (
    "id,event,placard,origin,suspicion_score,suspicion_level,expected_hall,observed_hall,"
    "observed_wrong_hall,top_suggestion,candidate_halls,model_error,roster_edition,reason,"
    "status,reported_by,created_at,withdrawn_at,withdrawn_reason,withdrawn_sighting"
)


def _utcnow():
    return datetime.now(timezone.utc)


def active_shift(conn, event_code, *, lock=False):
    query = "SELECT * FROM tracing_shifts WHERE event=%s AND status='active' ORDER BY id DESC"
    if lock:
        query += " FOR UPDATE"
    return conn.execute(query, (event_code,)).fetchone()


def open_shift(conn, body, actor):
    event(conn, body.event)  # 宴席必须存在
    if active_shift(conn, body.event):
        raise DomainError(409, "该宴席已有在值班次，请先交班")
    return conn.execute(
        """
        INSERT INTO tracing_shifts(event,label,quota,opened_by)
        VALUES (%s,%s,%s,%s) RETURNING *
        """, (body.event, body.label, body.quota, actor),
    ).fetchone()


def hand_over(conn, event_code, actor):
    shift = active_shift(conn, event_code, lock=True)
    if shift is None:
        raise DomainError(409, "该宴席没有在值班次")
    # 上一班没查完的待查项（含已领仍未找回）全部转为下一班的落选牌
    conn.execute(
        """
        UPDATE tracing_items SET status='queued', origin='carryover'
        WHERE event=%s AND status IN ('queued','claimed')
        """, (event_code,),
    )
    finished = conn.execute(
        """
        UPDATE tracing_shifts SET status='handed_over', handed_over_at=now()
        WHERE id=%s RETURNING *
        """, (shift["id"],),
    ).fetchone()
    return {"shift": finished, "actor": actor,
            "carried_over": conn.execute(
                "SELECT count(*) AS n FROM tracing_items WHERE event=%s AND origin='carryover' AND status='queued'",
                (event_code,),
            ).fetchone()["n"]}


def _placard_context(conn, plate, service):
    """取座次稿期望位置与最近一次实物摆位见证，并跑称谓分厅模型。"""
    floor = for_event(conn, plate["event"], service["active_edition"])
    review = next((row for row in floor if row["guest_code"] == plate["guest_code"]), None)
    if review is None or review["expected"] is None:
        raise DomainError(409, "当前座次稿没有该牌的称谓与期望厅，无法判断错厅嫌疑")
    expected_hall = review["expected"]["hall"]
    observed = review["found"]
    observed_hall = observed["observed_hall"] if observed else None
    observed_wrong = observed_hall is not None and observed_hall != expected_hall
    rows = conn.execute(
        """
        SELECT a.reference,a.hall,a.dispatch_text FROM announcement_examples a
        JOIN dining_halls h ON h.code=a.hall WHERE h.event=%s ORDER BY a.reference LIMIT 300
        """, (plate["event"],),
    ).fetchall()
    candidate_halls, top_suggestion, model_error = [], None, None
    try:
        result = classify(rows, review["expected"]["placard_text"])
        candidate_halls = result["candidate_halls"]
        top_suggestion = result["top_suggestion"]
    except DomainError as exc:
        model_error = exc.detail
    judge = screening.suspicion(candidate_halls, expected_hall, observed_wrong)
    return {"expected_hall": expected_hall, "observed_hall": observed_hall,
            "observed_wrong": observed_wrong, "candidate_halls": candidate_halls,
            "top_suggestion": top_suggestion, "model_error": model_error, **judge}


def report_item(conn, body, actor):
    plate = card(conn, body.placard)
    service = event(conn, plate["event"], lock=True)
    open_item = conn.execute(
        "SELECT id FROM tracing_items WHERE placard=%s AND status IN ('queued','claimed')",
        (body.placard,),
    ).fetchone()
    if open_item:
        raise DomainError(409, "该牌已有未撤下的待查项，请勿重复登记")
    ctx = _placard_context(conn, plate, service)
    reason = ctx["reason"]
    if body.note:
        reason = f"{reason}；值班备注：{body.note}"
    return conn.execute(
        """
        INSERT INTO tracing_items(event,placard,origin,suspicion_score,suspicion_level,
            expected_hall,observed_hall,observed_wrong_hall,top_suggestion,candidate_halls,
            model_error,roster_edition,reason,reported_by)
        VALUES (%s,%s,'new_suspect',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        RETURNING *
        """,
        (plate["event"], body.placard, ctx["suspicion_score"], ctx["suspicion_level"],
         ctx["expected_hall"], ctx["observed_hall"], ctx["observed_wrong"], ctx["top_suggestion"],
         Jsonb(ctx["candidate_halls"]), ctx["model_error"], service["active_edition"], reason, actor),
    ).fetchone()


def withdraw_by_sighting(conn, placard, sighting_id):
    """晚到的找回（实物摆位见证）按牌号撤下待查项；已领牌仍占名额，故不动领牌记录。"""
    item = conn.execute(
        "SELECT * FROM tracing_items WHERE placard=%s AND status IN ('queued','claimed') ORDER BY id DESC LIMIT 1",
        (placard,),
    ).fetchone()
    if item is None:
        return None
    return conn.execute(
        """
        UPDATE tracing_items SET status='withdrawn', withdrawn_at=now(),
            withdrawn_reason='收到实物找回见证，撤下待查项', withdrawn_sighting=%s
        WHERE id=%s RETURNING *
        """, (sighting_id, item["id"]),
    ).fetchone()


def _next_claim_no(conn, shift_id):
    row = conn.execute(
        "SELECT coalesce(max(claim_no),0)+1 AS next_no FROM tracing_claims WHERE shift_id=%s",
        (shift_id,),
    ).fetchone()
    return int(row["next_no"])


def _pick_item(conn, shift, lane, now):
    rows = conn.execute(
        f"SELECT {ITEM_FIELDS} FROM tracing_items WHERE event=%s AND status='queued' AND origin=%s ORDER BY id",
        (shift["event"], lane),
    ).fetchall()
    if not rows:
        return None
    rows.sort(key=lambda item: screening.queue_priority(item, now))
    return rows[0]


def claim(conn, body, actor):
    target = body.placard
    target_event = _event_of_placard(conn, target) if target else _single_active_event(conn)
    shift = active_shift(conn, target_event, lock=True)
    if shift is None:
        raise DomainError(409, "当前没有在值班次，无法领牌")
    used = {lane: conn.execute(
        "SELECT count(*) AS n FROM tracing_claims c JOIN tracing_items i ON i.id=c.item_id "
        "WHERE c.shift_id=%s AND i.origin=%s", (shift["id"], lane),
    ).fetchone()["n"] for lane in ("new_suspect", "carryover")}
    remaining = shift["quota"] - sum(used.values())
    if remaining <= 0:
        raise DomainError(409, "当班名额已用完")
    queued = {lane: conn.execute(
        "SELECT 1 FROM tracing_items WHERE event=%s AND status='queued' AND origin=%s LIMIT 1",
        (shift["event"], lane),
    ).fetchone() is not None for lane in ("new_suspect", "carryover")}
    lanes = screening.lane_cycle(queued, used, remaining)
    now = _utcnow()
    item = None
    if target:
        item = conn.execute(
            f"SELECT {ITEM_FIELDS} FROM tracing_items WHERE placard=%s AND status='queued'", (target,),
        ).fetchone()
        if item is None:
            raise DomainError(404, "该牌不在待查队列（可能已领过、已撤下或未登记）")
        if not lanes or item["origin"] != lanes[0]:
            raise DomainError(409, "名额切分要求先领另一类牌；该牌本轮不在可领席位内")
    else:
        if not lanes:
            raise DomainError(409, "队列里没有可领的待查牌")
        for lane in lanes:
            item = _pick_item(conn, shift, lane, now)
            if item is not None:
                break
        if item is None:
            raise DomainError(409, "队列里没有可领的待查牌")
    claim_no = _next_claim_no(conn, shift["id"])
    ticket_ref = f"TRC-{shift['id']:04d}-{claim_no:03d}"
    lane_label = "新报疑似错厅牌" if item["origin"] == "new_suspect" else "上一班落选牌"
    reason = (f"第 {claim_no} 号寻牌（{lane_label}保留席）；{item['reason']}；"
              f"嫌疑档位 {item['suspicion_level']}，{_age_text(item['created_at'], now)}")
    record = conn.execute(
        """
        INSERT INTO tracing_claims(shift_id,item_id,placard,lane,claim_no,ticket_ref,reason,claimed_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (shift["id"], item["id"], item["placard"], item["origin"], claim_no, ticket_ref, reason, actor),
    ).fetchone()
    conn.execute("UPDATE tracing_items SET status='claimed' WHERE id=%s", (item["id"],))
    return {"claim": record, "shift_id": shift["id"], "quota": shift["quota"],
            "quota_used": claim_no, "quota_remaining": shift["quota"] - claim_no,
            "item": _reload_item(conn, item["id"]), "reason": reason}


def _reload_item(conn, item_id):
    return conn.execute(f"SELECT {ITEM_FIELDS} FROM tracing_items WHERE id=%s", (item_id,)).fetchone()


def _event_of_placard(conn, placard):
    plate = card(conn, placard)
    return plate["event"]


def _single_active_event(conn):
    row = conn.execute("SELECT event FROM tracing_shifts WHERE status='active' LIMIT 1").fetchone()
    return row["event"] if row else None


def _age_text(created_at, now):
    hours = max((now - created_at).total_seconds() / 3600.0, 0.0)
    if hours < 1:
        return "刚报到"
    return f"已等待 {hours:.1f} 小时"


def list_items(conn, event_code):
    event(conn, event_code)
    return conn.execute(
        f"SELECT {ITEM_FIELDS} FROM tracing_items WHERE event=%s ORDER BY id DESC", (event_code,),
    ).fetchall()


def shift_board(conn, event_code):
    service = event(conn, event_code)
    shift = active_shift(conn, event_code)
    claims = []
    if shift:
        claims = conn.execute(
            "SELECT c.*, i.origin AS item_origin FROM tracing_claims c "
            "JOIN tracing_items i ON i.id=c.item_id WHERE c.shift_id=%s ORDER BY c.claim_no",
            (shift["id"],),
        ).fetchall()
    counts = {row["status"]: row["n"] for row in conn.execute(
        "SELECT status,count(*) AS n FROM tracing_items WHERE event=%s GROUP BY status", (event_code,),
    ).fetchall()}
    return {"event": service, "active_shift": shift,
            "queued": counts.get("queued", 0), "claimed": counts.get("claimed", 0),
            "withdrawn": counts.get("withdrawn", 0), "claims": claims}
