"""Market calendar guard: scans refuse market-closed dates.

The weekend guard (crew.run_scan) only knows weekday() >= 5 — the
Thanksgiving 2026-11-26 near-miss was dodged manually, and the gap is a
documented limitation. This closes it with Massive's market-holidays
endpoint (included in every plan tier), fetched through the cached study
client.

Note: the endpoint is forward-looking ("upcoming"), so it guards
today-and-future scan dates. Backdated scans of past holidays are not
detected — the PIT policy already excludes backdated runs from
performance claims.
"""
from __future__ import annotations

from datetime import date


def _holidays() -> list[dict]:
    """Raw upcoming-holidays rows (cached by the Polygon client)."""
    from swarm.study.client import PolygonClient

    payload = PolygonClient().get("/v1/marketstatus/upcoming", {})
    return payload if isinstance(payload, list) else []


def closed_dates(exchange: str = "NYSE",
                 holidays: list[dict] | None = None) -> set[date]:
    """Market-closed dates for one exchange, from the holidays calendar."""
    rows = holidays if holidays is not None else _holidays()
    out: set[date] = set()
    for row in rows:
        if row.get("exchange") == exchange and row.get("status") == "closed":
            try:
                out.add(date.fromisoformat(row["date"]))
            except (KeyError, TypeError, ValueError):
                continue
    return out


def is_trading_day(day: date, closed: set[date] | None = None) -> bool:
    """False on weekends and market-closed holidays. Early-close days are
    trading days (the tape exists)."""
    if day.weekday() >= 5:
        return False
    if closed is None:
        closed = closed_dates()
    return day not in closed
