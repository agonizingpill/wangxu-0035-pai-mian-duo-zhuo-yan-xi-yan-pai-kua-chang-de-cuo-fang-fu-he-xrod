"""错厅嫌疑评分与当班名额切分（纯函数，便于单测）。

嫌疑有两个独立来源：
1. 称谓分厅模型给出的各厅候选分数——期望厅得分越低，越像在别的厅；
2. 最近一次实物摆位见证（座次稿之外的实物记录）若落在别的厅，直接构成错厅事实嫌疑。

派牌顺序同时考虑嫌疑大小和等待时长，避免老缺牌一直被新报挤后。
"""
from collections.abc import Iterable, Sequence

AGE_HOURS_PER_PRIORITY_STEP = 20.0  # 每多等 20 小时，排序权重加 1
AGE_WEIGHT_CAP_HOURS = 24.0
HIGH_THRESHOLD = 0.66
MEDIUM_THRESHOLD = 0.33


def expected_hall_score(candidate_halls: Iterable[dict], expected_hall: str) -> float | None:
    for row in candidate_halls or []:
        if row.get("hall") == expected_hall:
            return float(row["score"])
    return None


def suspicion(candidate_halls: Iterable[dict], expected_hall: str, observed_wrong_hall: bool) -> dict:
    """返回 0~1 的嫌疑分、档位和中文缘由。模型不可用时只看实物见证。"""
    score_hall = expected_hall_score(candidate_halls, expected_hall)
    if score_hall is None:
        model_score = 0.5
        model_note = "分厅模型未给出期望厅分数，按中性嫌疑处理"
    else:
        model_score = max(0.0, min(1.0, 1.0 - score_hall))
        model_note = f"称谓分厅期望厅 {expected_hall} 仅 {score_hall:.2f}，错厅嫌疑 {model_score:.2f}"
    if observed_wrong_hall:
        final = max(0.85, model_score)
        level = "high"
        reason = f"实物摆位见证落在非期望厅；{model_note}"
    else:
        final = model_score
        if final >= HIGH_THRESHOLD:
            level = "high"
        elif final >= MEDIUM_THRESHOLD:
            level = "medium"
        else:
            level = "low"
        reason = model_note
    return {"suspicion_score": round(final, 4), "suspicion_level": level, "reason": reason}


def waiting_weight(age_hours: float) -> float:
    """等待越久权重越高，封顶一天，防止老缺牌被无限放大也防止完全饿死。"""
    return min(max(age_hours, 0.0), AGE_WEIGHT_CAP_HOURS) / AGE_HOURS_PER_PRIORITY_STEP


def queue_priority(item: dict, now) -> tuple:
    """待查项排序键：嫌疑+等待时长的复合权重，同权按报到先后。"""
    age = (now - item["created_at"]).total_seconds() / 3600.0
    weight = float(item["suspicion_score"]) + waiting_weight(age)
    return (-weight, item["created_at"], item["id"])


def split_lanes(remaining_slots: int, used_new: int, used_carry: int) -> str | None:
    """决定下一个名额给哪条队列。

    剩余 >=2 时两条队列各保一席：先补还没开张的队列；都已开张则
    按当班已用名额做平衡，避免一类牌被连续派完。只剩 1 席时同样
    交给已用名额较少的队列，保证两人同时领取也公平共用名额。
    """
    if remaining_slots <= 0:
        return None
    if remaining_slots >= 2:
        if used_new == 0 and used_carry > 0:
            return "new_suspect"
        if used_carry == 0 and used_new > 0:
            return "carryover"
        if used_new == 0 and used_carry == 0:
            return "new_suspect"
    return "new_suspect" if used_new <= used_carry else "carryover"


def lane_cycle(queued_by_lane: dict, used_by_lane: dict, remaining_slots: int) -> Sequence[str]:
    """按名额切分规则生成一串队列选择，直到名额耗尽或某队列无牌。"""
    used = dict(used_by_lane)
    order = []
    for _ in range(remaining_slots):
        lane = split_lanes(remaining_slots - len(order), used["new_suspect"], used["carryover"])
        if lane is None or not queued_by_lane.get(lane):
            other = "carryover" if lane == "new_suspect" else "new_suspect"
            lane = other if queued_by_lane.get(other) else None
        if lane is None:
            break
        order.append(lane)
        used[lane] += 1
    return order
