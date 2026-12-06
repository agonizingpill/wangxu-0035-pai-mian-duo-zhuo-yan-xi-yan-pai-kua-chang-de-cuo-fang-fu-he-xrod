"""内存版 psycopg 连接，仅实现寻牌服务用到的 SQL 方言子集。

本地环境没有 PostgreSQL 服务端，服务层规则用这个假连接验证；
真实 SQL 与约束由 migrations/040_placard_tracing.sql 在部署环境生效。
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from psycopg.types.json import Jsonb


@dataclass
class FakeConn:
    tables: dict = field(default_factory=dict)
    sequences: dict = field(default_factory=dict)

    def __post_init__(self):
        for name in ("banquet_events", "banquet_releases", "tracing_shifts", "tracing_items",
                     "tracing_claims", "physical_placards", "placard_sightings"):
            self.tables.setdefault(name, [])

    # --- 基础工具 -------------------------------------------------------
    def _next_id(self, table):
        self.sequences[table] = max(
            self.sequences.get(table, 0),
            max((r["id"] for r in self.tables[table]), default=0),
        ) + 1
        return self.sequences[table]

    def _enforce_unique(self, table, row):
        """模拟迁移里的唯一约束，覆盖同牌只派一次等并发保护。"""
        from psycopg.errors import UniqueViolation

        existing = self.tables[table]
        if table == "tracing_claims":
            for other in existing:
                if other["shift_id"] == row["shift_id"] and (
                    other["item_id"] == row["item_id"]
                    or other["placard"] == row["placard"]
                    or other["claim_no"] == row["claim_no"]
                ):
                    raise UniqueViolation(f"duplicate claim in shift {row['shift_id']}")
            if any(other["ticket_ref"] == row["ticket_ref"] for other in existing):
                raise UniqueViolation("duplicate ticket_ref")
        if table == "tracing_shifts":
            if any(other["event"] == row["event"] and other["label"] == row["label"] for other in existing):
                raise UniqueViolation("duplicate shift label")
        if table == "tracing_items":
            open_status = ("queued", "claimed")
            if any(other["placard"] == row["placard"] and other["status"] in open_status
                   for other in existing):
                raise UniqueViolation("open tracing item already exists")

    def execute(self, sql, params=None):
        params = params or ()
        compact = re.sub(r"\s+", " ", sql).strip()
        if compact.startswith("INSERT"):
            return self._insert(compact, params)
        if compact.startswith("UPDATE"):
            return self._update(compact, params)
        return self._select(compact, params)

    # --- INSERT ---------------------------------------------------------
    def _insert(self, sql, params):
        table = re.match(r"INSERT INTO (\w+)", sql).group(1)
        columns = [c.strip() for c in re.search(r"\(([^)]+)\)", sql).group(1).split(",")]
        values_sql = re.search(r"VALUES\s*\((.*?)\)", sql).group(1)
        tokens = [t.strip() for t in values_sql.split(",")]
        param_iter = iter(params)
        values = []
        for token in tokens:
            if token == "%s":
                values.append(next(param_iter))
            elif token == "now()":
                values.append("now")
            else:
                values.append(token.strip("'"))
        row = dict(zip(columns, values, strict=True))
        self._enforce_unique(table, row)
        row["id"] = self._next_id(table)
        for key, value in list(row.items()):
            if isinstance(value, Jsonb):
                row[key] = value.obj
        if table == "placard_sightings":
            self.tables.setdefault(table, []).append(row)
            return Result([row])
        if table == "tracing_shifts":
            row.setdefault("status", "active")
            row.setdefault("opened_at", datetime.now(timezone.utc))
            row.setdefault("handed_over_at", None)
        if table == "tracing_items":
            row.setdefault("status", "queued")
            row.setdefault("created_at", datetime.now(timezone.utc))
            row.setdefault("withdrawn_at", None)
            row.setdefault("withdrawn_reason", None)
            row.setdefault("withdrawn_sighting", None)
        if table == "tracing_claims":
            row.setdefault("claimed_at", datetime.now(timezone.utc))
        self.tables[table].append(row)
        return Result([row])

    # --- UPDATE ---------------------------------------------------------
    def _update(self, sql, params):
        if "SET status='handed_over'" in sql:
            shift_id = params[0]
            row = next(r for r in self.tables["tracing_shifts"] if r["id"] == shift_id)
            row["status"] = "handed_over"
            row["handed_over_at"] = "now"
            return Result([row])
        if "SET status='queued', origin='carryover'" in sql:
            for row in self.tables["tracing_items"]:
                if row["event"] == params[0] and row["status"] in ("queued", "claimed"):
                    row["status"] = "queued"
                    row["origin"] = "carryover"
            return Result([])
        if "SET status='withdrawn'" in sql:
            item_id = params[1]
            row = next(r for r in self.tables["tracing_items"] if r["id"] == item_id)
            row.update(status="withdrawn", withdrawn_at="now",
                       withdrawn_reason="收到实物找回见证，撤下待查项", withdrawn_sighting=params[0])
            return Result([row])
        if "SET status='claimed'" in sql:
            row = next(r for r in self.tables["tracing_items"] if r["id"] == params[0])
            row["status"] = "claimed"
            return Result([])
        raise AssertionError(f"unhandled update: {sql}")

    # --- SELECT ---------------------------------------------------------
    def _select(self, sql, params):
        if "FROM announcement_examples" in sql:
            return Result([])
        if "FROM banquet_releases" in sql:
            return Result([r for r in self.tables["banquet_releases"] if r["event"] == params[0]])
        if "FROM banquet_events" in sql:
            return Result([r for r in self.tables["banquet_events"] if r["code"] == params[0]])
        if "FROM physical_placards" in sql:
            return Result([r for r in self.tables["physical_placards"] if r["code"] == params[0]])
        if "FROM tracing_shifts" in sql and "status='active'" in sql:
            if not params:
                return Result([r for r in self.tables["tracing_shifts"] if r["status"] == "active"][:1])
            rows = [r for r in self.tables["tracing_shifts"]
                    if r["event"] == params[0] and r["status"] == "active"]
            return Result(rows)
        if "FROM tracing_shifts" in sql:
            return Result([r for r in self.tables["tracing_shifts"] if r["status"] == "active"][:1])
        if "coalesce(max(claim_no)" in sql:
            rows = [r for r in self.tables["tracing_claims"] if r["shift_id"] == params[0]]
            return Result([{"next_no": max((r["claim_no"] for r in rows), default=0) + 1}])
        if "FROM tracing_claims c JOIN tracing_items i" in sql:
            if "count(*)" not in sql:
                rows = [r for r in self.tables["tracing_claims"] if r["shift_id"] == params[0]]
                rows.sort(key=lambda r: r["claim_no"])
                joined = []
                for r in rows:
                    item = next(i for i in self.tables["tracing_items"] if i["id"] == r["item_id"])
                    joined.append({**r, "item_origin": item["origin"]})
                return Result(joined)
            lane = params[1]
            shift = next(r for r in self.tables["tracing_shifts"] if r["id"] == params[0])
            ids = {i["id"] for i in self.tables["tracing_items"]
                   if i["origin"] == lane and i["event"] == shift["event"]}
            rows = [r for r in self.tables["tracing_claims"]
                    if r["shift_id"] == params[0] and r["item_id"] in ids]
            return Result([{"n": len(rows)}])
        if "GROUP BY status" in sql:
            counts = {}
            for row in self.tables["tracing_items"]:
                if row["event"] == params[0]:
                    counts[row["status"]] = counts.get(row["status"], 0) + 1
            return Result([{"status": k, "n": v} for k, v in counts.items()])
        if "FROM tracing_items" in sql:
            if "count(*)" in sql:
                matched = [r for r in self.tables["tracing_items"]
                           if r["event"] == params[0] and r["origin"] == "carryover"
                           and r["status"] == "queued"]
                return Result([{"n": len(matched)}])
            return self._select_items(sql, params)
        raise AssertionError(f"unhandled select: {sql}")

    def _select_items(self, sql, params):
        rows = self.tables["tracing_items"]
        if "status IN ('queued','claimed')" in sql and "ORDER BY id DESC LIMIT 1" in sql:
            matched = [r for r in rows if r["placard"] == params[0]
                       and r["status"] in ("queued", "claimed")]
            return Result(matched[-1:])
        if "status IN ('queued','claimed')" in sql:
            return Result([r for r in rows if r["placard"] == params[0]
                           and r["status"] in ("queued", "claimed")])
        if "status='queued' AND origin=%s" in sql:
            return Result([r for r in rows if r["event"] == params[0]
                           and r["status"] == "queued" and r["origin"] == params[1]])
        if "placard=%s AND status='queued'" in sql:
            return Result([r for r in rows if r["placard"] == params[0] and r["status"] == "queued"])
        if "status='queued' AND origin" not in sql and "LIMIT 1" in sql:
            matched = [r for r in rows if r["event"] == params[0]
                       and r["status"] == "queued" and r["origin"] == params[1]]
            return Result(matched[:1])
        if "WHERE id=%s" in sql:
            return Result([r for r in rows if r["id"] == params[0]])
        if "WHERE event=%s ORDER BY id DESC" in sql:
            return Result(sorted((r for r in rows if r["event"] == params[0]),
                                 key=lambda r: r["id"], reverse=True))
        raise AssertionError(f"unhandled item select: {sql}")


class Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows
