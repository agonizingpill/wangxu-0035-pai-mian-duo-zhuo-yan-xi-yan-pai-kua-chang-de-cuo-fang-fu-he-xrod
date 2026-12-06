"""寻牌服务层规则测试（内存假连接 + 打桩的座次稿与分厅模型）。"""
from datetime import datetime, timedelta, timezone

import pytest

from core.errors import DomainError
from domain.tracing import service
from domain.tracing.contracts import ClaimInput, ShiftInput, TraceItemInput
from tests.fake_db import FakeConn

EVENT = "DY-EVENING"
NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)


def _floor(guest_code, expected_hall, observed_hall=None, text="迎宾主桌婚礼证婚长辈"):
    return {"guest_code": guest_code,
            "expected": {"guest_code": guest_code, "placard_text": text,
                         "hall": expected_hall, "seat": "A-01"},
            "found": {"placard": "P-" + guest_code, "guest_code": guest_code,
                      "observed_hall": observed_hall, "observed_seat": "A-01",
                      "witness_ref": None, "sighting_id": None},
            "status": "wrong_hall" if observed_hall and observed_hall != expected_hall else "missing_from_floor"}


@pytest.fixture
def conn(monkeypatch):
    fake = FakeConn()
    fake.tables["banquet_events"].append(
        {"code": EVENT, "host_team": "值班组", "service_on": "2026-12-06", "active_edition": 2})
    for code, guest, hall, observed in [
        ("P-NEW1", "G-NEW1", "JADE", None),
        ("P-NEW2", "G-NEW2", "JADE", "PINE"),
        ("P-OLD1", "G-OLD1", "JADE", None),
        ("P-OLD2", "G-OLD2", "PINE", None),
    ]:
        fake.tables["physical_placards"].append({"code": code, "event": EVENT, "guest_code": guest})
    floor = [_floor("G-NEW1", "JADE"), _floor("G-NEW2", "JADE", "PINE"),
             _floor("G-OLD1", "JADE"), _floor("G-OLD2", "PINE")]
    monkeypatch.setattr(service, "for_event", lambda c, e, ed: floor)
    monkeypatch.setattr(service, "classify",
                        lambda rows, text: {"candidate_halls": [{"hall": "JADE", "score": 0.8},
                                                                {"hall": "PINE", "score": 0.2}],
                                            "top_suggestion": "JADE"})
    return fake


def open_shift(conn, quota=2, label="S1"):
    return service.open_shift(conn, ShiftInput(event=EVENT, label=label, quota=quota), "operator")


def report(conn, placard, note=""):
    return service.report_item(conn, TraceItemInput(placard=placard, note=note), "operator")


def test_open_shift_and_report_captures_suspicion_snapshot(conn):
    open_shift(conn)
    item = report(conn, "P-NEW2")
    assert item["origin"] == "new_suspect"
    assert item["observed_wrong_hall"] is True
    assert item["suspicion_level"] == "high"
    assert item["candidate_halls"][0]["hall"] == "JADE"
    # 推测厅别只是快照，不产生任何摆位见证
    assert "placard_sightings" in conn.tables
    assert conn.tables["placard_sightings"] == []


def test_duplicate_report_is_rejected(conn):
    open_shift(conn)
    report(conn, "P-NEW1")
    with pytest.raises(DomainError, match="已有未撤下的待查项"):
        report(conn, "P-NEW1")


def test_two_slots_reserve_one_seat_per_lane(conn):
    open_shift(conn, quota=2)
    new_item = report(conn, "P-NEW1")
    # 手工构造一条上一班落选牌
    conn.tables["tracing_items"].append({
        "id": new_item["id"] + 1, "event": EVENT, "placard": "P-OLD1", "origin": "carryover",
        "suspicion_score": 0.2, "suspicion_level": "low", "expected_hall": "JADE",
        "observed_hall": None, "observed_wrong_hall": False, "top_suggestion": "JADE",
        "candidate_halls": [], "model_error": None, "roster_edition": 2,
        "reason": "上一班遗留", "status": "queued", "reported_by": "operator",
        "created_at": NOW - timedelta(hours=30), "withdrawn_at": None,
        "withdrawn_reason": None, "withdrawn_sighting": None})
    first = service.claim(conn, ClaimInput(), "operator")
    second = service.claim(conn, ClaimInput(), "operator")
    assert {first["item"]["origin"], second["item"]["origin"]} == {"new_suspect", "carryover"}
    assert [first["claim"]["claim_no"], second["claim"]["claim_no"]] == [1, 2]
    assert first["claim"]["ticket_ref"] == "TRC-0001-001"
    assert "保留席" in first["reason"]


def test_same_placard_dispatched_only_once_per_shift(conn):
    open_shift(conn, quota=3)
    report(conn, "P-NEW1")
    first = service.claim(conn, ClaimInput(placard="P-NEW1"), "operator")
    assert first["claim"]["placard"] == "P-NEW1"
    with pytest.raises(DomainError, match="不在待查队列"):
        service.claim(conn, ClaimInput(placard="P-NEW1"), "operator")


def test_lane_guard_blocks_target_when_other_lane_holds_reserved_seat(conn):
    open_shift(conn, quota=2)
    report(conn, "P-NEW1")
    conn.tables["tracing_items"].append({
        "id": 100, "event": EVENT, "placard": "P-OLD1", "origin": "carryover",
        "suspicion_score": 0.2, "suspicion_level": "low", "expected_hall": "JADE",
        "observed_hall": None, "observed_wrong_hall": False, "top_suggestion": None,
        "candidate_halls": [], "model_error": None, "roster_edition": 2,
        "reason": "遗留", "status": "queued", "reported_by": "operator",
        "created_at": NOW - timedelta(hours=12), "withdrawn_at": None,
        "withdrawn_reason": None, "withdrawn_sighting": None})
    report(conn, "P-NEW2")
    # 第一席属于新报队列：领哪块新牌都行
    first = service.claim(conn, ClaimInput(placard="P-NEW2"), "operator")
    assert first["item"]["origin"] == "new_suspect"
    # 第二席保留给落选队列，再领新牌必须被拦
    with pytest.raises(DomainError, match="先领另一类牌"):
        service.claim(conn, ClaimInput(placard="P-NEW1"), "operator")
    second = service.claim(conn, ClaimInput(placard="P-OLD1"), "operator")
    assert second["item"]["origin"] == "carryover"


def test_quota_shared_and_exhausted(conn):
    open_shift(conn, quota=1)
    report(conn, "P-NEW1")
    ok = service.claim(conn, ClaimInput(), "operator")
    assert ok["quota_remaining"] == 0
    report(conn, "P-NEW2")
    with pytest.raises(DomainError, match="名额已用完"):
        service.claim(conn, ClaimInput(), "operator")


def test_recovery_withdraws_item_but_keeps_quota_occupied(conn):
    open_shift(conn, quota=2)
    item = report(conn, "P-NEW1")
    claimed = service.claim(conn, ClaimInput(placard="P-NEW1"), "operator")
    # 晚到的找回记录按牌号撤下待查项
    withdrawn = service.withdraw_by_sighting(conn, "P-NEW1", sighting_id=99)
    assert withdrawn["status"] == "withdrawn"
    assert withdrawn["withdrawn_sighting"] == 99
    # 领过的牌仍占当班名额：第二个名额还在，但已领那张不释放
    board = service.shift_board(conn, EVENT)
    assert board["withdrawn"] == 1
    assert len(board["claims"]) == 1
    report(conn, "P-NEW2")
    second = service.claim(conn, ClaimInput(placard="P-NEW2"), "operator")
    assert second["claim"]["claim_no"] == 2
    assert second["quota_remaining"] == 0
    assert item["id"] != second["item"]["id"]


def test_handover_carries_unfinished_items_to_next_shift(conn):
    shift = open_shift(conn, quota=2)
    report(conn, "P-NEW1")
    report(conn, "P-NEW2")
    service.claim(conn, ClaimInput(placard="P-NEW1"), "operator")
    result = service.hand_over(conn, EVENT, "operator")
    assert result["shift"]["status"] == "handed_over"
    # 已领未找回 + 未领的都转为下一班落选牌
    assert result["carried_over"] == 2
    assert all(i["origin"] == "carryover" and i["status"] == "queued"
               for i in conn.tables["tracing_items"])
    # 交班后开新班仍可派没找到的牌
    open_shift(conn, quota=2, label="S2")
    again = service.claim(conn, ClaimInput(placard="P-NEW1"), "operator")
    assert again["item"]["origin"] == "carryover"
    assert again["claim"]["shift_id"] != shift["id"]


def test_cannot_open_two_active_shifts_for_one_event(conn):
    open_shift(conn)
    with pytest.raises(DomainError, match="已有在值班次"):
        open_shift(conn, label="S2")


def test_handover_without_active_shift_rejected(conn):
    with pytest.raises(DomainError, match="没有在值班次"):
        service.hand_over(conn, EVENT, "operator")


def test_claim_without_shift_rejected(conn):
    report(conn, "P-NEW1")
    with pytest.raises(DomainError, match="没有在值班次"):
        service.claim(conn, ClaimInput(), "operator")


def test_older_item_priority_among_same_lane(conn, monkeypatch):
    open_shift(conn, quota=5)
    fresh = report(conn, "P-NEW1")
    # 制造一块更早报到、同档嫌疑的新牌
    old = dict(fresh)
    old.update(id=fresh["id"] + 1, placard="P-NEW2", guest_code=None,
               created_at=NOW - timedelta(hours=24), reason="更早报到")
    conn.tables["tracing_items"].append(old)
    picked = service.claim(conn, ClaimInput(), "operator")
    assert picked["item"]["placard"] == "P-NEW2"


def test_model_failure_still_records_item_with_neutral_suspicion(conn, monkeypatch):
    from core.errors import DomainError as DE

    def boom(_rows, _text):
        raise DE(409, "Hall screening requires at least three sample announcements per hall")

    monkeypatch.setattr(service, "classify", boom)
    open_shift(conn)
    item = report(conn, "P-NEW1")
    assert item["model_error"].startswith("Hall screening requires")
    assert item["candidate_halls"] == []
    assert item["suspicion_level"] == "medium"
    assert item["suspicion_score"] == 0.5


def test_sighting_hook_withdraws_open_item(conn, monkeypatch):
    import domain.placards as placards_mod
    from domain.contracts import SightingInput

    open_shift(conn)
    item = report(conn, "P-NEW1")
    # 让假连接支持新的实物见证插入
    conn.tables.setdefault("placard_sightings", [])
    monkeypatch.setattr(placards_mod, "validate_spot", lambda *a, **k: True)
    sighting = placards_mod.sight(
        conn, "P-NEW1",
        SightingInput(witness_ref="W-FOUND-1", observed_hall="JADE", observed_seat="A-01"),
        "operator",
    )
    assert sighting["id"] is not None
    refreshed = conn.execute(
        "SELECT * FROM tracing_items WHERE id=%s", (item["id"],),
    ).fetchone()
    assert refreshed["status"] == "withdrawn"
    assert refreshed["withdrawn_sighting"] == sighting["id"]
    # 领牌记录未被创建，撤项不产生新的名额占用
    assert conn.tables["tracing_claims"] == []
