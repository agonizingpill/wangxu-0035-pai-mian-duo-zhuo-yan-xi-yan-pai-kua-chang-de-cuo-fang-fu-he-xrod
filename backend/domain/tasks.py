"""Dispatch durable placard title classification."""
from core.errors import DomainError
from domain.corridor_reviews import calculate


def run(conn, kind, payload):
    if kind != "review_banquet_placard":
        raise DomainError(422, "Unknown banquet review task")
    return calculate(conn, payload["placard"])
