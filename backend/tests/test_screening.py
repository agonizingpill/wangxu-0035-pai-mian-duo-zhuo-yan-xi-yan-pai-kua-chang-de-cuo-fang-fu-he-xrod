"""嫌疑评分、等待权重与名额切分的纯函数测试。"""
from datetime import datetime, timedelta, timezone

from domain.tracing import screening

NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
CANDS = [{"hall": "JADE", "score": 0.82}, {"hall": "PINE", "score": 0.18}]


def test_suspicion_from_low_expected_hall_score():
    judge = screening.suspicion(CANDS, "PINE", observed_wrong_hall=False)
    # 期望厅 PINE 只有 0.18 → 嫌疑 0.82，高档
    assert judge["suspicion_score"] == 0.82
    assert judge["suspicion_level"] == "high"
    assert "PINE" in judge["reason"]


def test_suspicion_low_when_expected_hall_dominates():
    judge = screening.suspicion(CANDS, "JADE", observed_wrong_hall=False)
    assert judge["suspicion_score"] == 0.18
    assert judge["suspicion_level"] == "low"


def test_observed_wrong_hall_forces_high_suspicion():
    judge = screening.suspicion(CANDS, "JADE", observed_wrong_hall=True)
    assert judge["suspicion_level"] == "high"
    assert judge["suspicion_score"] >= 0.85


def test_missing_model_score_is_neutral():
    judge = screening.suspicion([], "JADE", observed_wrong_hall=False)
    assert judge["suspicion_score"] == 0.5
    assert judge["suspicion_level"] == "medium"


def test_waiting_weight_caps_at_one_day():
    assert screening.waiting_weight(0) == 0
    assert screening.waiting_weight(20) == 1
    assert screening.waiting_weight(200) == screening.waiting_weight(24)


def test_queue_priority_older_item_wins_on_tie():
    older = {"id": 1, "created_at": NOW - timedelta(hours=10), "suspicion_score": 0.5}
    newer = {"id": 2, "created_at": NOW - timedelta(hours=1), "suspicion_score": 0.5}
    assert screening.queue_priority(older, NOW) < screening.queue_priority(newer, NOW)


def test_split_lanes_reserves_one_each_when_two_slots():
    assert screening.split_lanes(2, 0, 0) == "new_suspect"
    assert screening.split_lanes(2, 1, 0) == "carryover"
    assert screening.split_lanes(2, 1, 1) == "new_suspect"


def test_split_lanes_single_slot_goes_to_less_used_lane():
    assert screening.split_lanes(1, 0, 0) == "new_suspect"
    assert screening.split_lanes(1, 1, 0) == "carryover"
    assert screening.split_lanes(0, 0, 0) is None


def test_lane_cycle_balances_two_slots_between_lanes():
    queued = {"new_suspect": True, "carryover": True}
    used = {"new_suspect": 0, "carryover": 0}
    assert screening.lane_cycle(queued, used, 2) == ["new_suspect", "carryover"]


def test_lane_cycle_falls_back_when_one_lane_empty():
    queued = {"new_suspect": True, "carryover": False}
    used = {"new_suspect": 0, "carryover": 0}
    assert screening.lane_cycle(queued, used, 3) == ["new_suspect", "new_suspect", "new_suspect"]
