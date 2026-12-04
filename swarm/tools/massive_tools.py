"""CrewAI tool wrappers over the Massive (Polygon) analytics endpoints.

Phase 13: the dossier stage's dealer-positioning and IV evidence becomes
point-in-time — these tools supersede the current-only UW gex/max-pain/
chain legs with DATED data from the Advanced-tier endpoints
(entitlement verified 2026-12-02):
- /options/v1/analytics/underlying  (call/put walls, gamma flip, GEX)
- /options/v1/analytics            (historical Greeks & IV per contract)
- /options/v1/open-interest         (daily OI per contract)

Responses cache under data/study/cache/ (the shared Polygon client), so
repeat calls cost nothing. Import-safe: the client is lazy — tests
patch it without a key.
"""
from __future__ import annotations

import json
from datetime import date

from crewai.tools import tool

from swarm.study.contracts import next_expiry

_client = None

MAX_CHARS = 6000


def _cli():
    global _client
    if _client is None:
        from swarm.study.client import PolygonClient
        _client = PolygonClient()
    return _client


def _project(rows: list[dict], fields: list[str]) -> str:
    lines = ["\t".join(fields)]
    for r in rows:
        lines.append("\t".join(str(r.get(f)) for f in fields))
    text = "\n".join(lines)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + f"\n...[truncated at {MAX_CHARS} chars]"
    return text


def _dated_rows(path: str, base: dict, date_param: str,
                limit: int = 500) -> tuple[str | None, list[dict]]:
    """Rows for one trading date: the given date, or the latest available
    when blank (sort=date.desc). Returns (as_of_day, rows) — rows from
    other dates are dropped so agents never see mixed dates."""
    params = dict(base)
    params["limit"] = limit
    if date_param:
        params["date"] = date_param
    else:
        params["sort"] = "date.desc"
    payload = _cli().get(path, params)
    rows = payload.get("results") or []
    if not rows:
        return None, []
    day = rows[0].get("date")
    return day, [r for r in rows if r.get("date") == day]


def _atm_window(rows: list[dict], n: int = 12) -> list[dict]:
    """Rows nearest the money (each row carries its own underlying_price)."""
    if not rows:
        return []
    spot = next((r.get("underlying_price") for r in rows
                 if r.get("underlying_price")), None)
    if spot is None:
        return rows[:n]
    return sorted(rows, key=lambda r: abs((r.get("strike_price") or 0) - spot))[:n]


@tool("get_wall_map")
def get_wall_map(ticker: str, date_param: str = "") -> str:
    """Dealer wall map AS OF A DATE: call wall, put wall, gamma flip, net
    gamma exposure, put/call ratio, call/put open interest. Args: ticker,
    date_param 'YYYY-MM-DD' (optional — pass the scan date; defaults to
    the latest available)."""
    day, rows = _dated_rows("/options/v1/analytics/underlying",
                            {"underlying_ticker": ticker.upper()},
                            date_param, limit=10)
    if not rows:
        return "(no exposure rows for that date)"
    keep = ["date", "underlying_price", "call_wall", "put_wall", "gamma_flip",
            "gamma_exposure", "put_call_ratio", "open_interest_calls",
            "open_interest_puts"]
    return _project(rows[:1], keep)


@tool("get_iv_snapshot")
def get_iv_snapshot(ticker: str, date_param: str = "") -> str:
    """Real EOD IV / delta / OI / volume for the nearest weekly expiry,
    strikes around the money, AS OF A DATE. Args: ticker, date_param
    'YYYY-MM-DD' (optional — pass the scan date; defaults to the latest
    available)."""
    day, rows = _dated_rows("/options/v1/analytics",
                            {"underlying_ticker": ticker.upper()},
                            date_param)
    if not rows:
        return "(no greeks rows for that date)"
    expiry = next_expiry(date.fromisoformat(day), 3)
    rows = [r for r in rows
            if r.get("expiration_date") == expiry.isoformat()]
    near = _atm_window(rows)
    if not near:
        return f"(no nearest-expiry rows as of {day})"
    keep = ["ticker", "strike_price", "contract_type", "implied_volatility",
            "delta", "open_interest", "volume"]
    return _project(near, keep)


@tool("get_open_interest")
def get_open_interest(ticker: str, expiry: str = "",
                      date_param: str = "") -> str:
    """Per-contract open interest by strike for one expiry, AS OF A DATE
    (OI is published the morning after each session). Args: ticker,
    expiry 'YYYY-MM-DD' (optional — nearest weekly if blank), date_param
    'YYYY-MM-DD' (optional — pass the scan date; defaults to the latest
    available)."""
    day, rows = _dated_rows("/options/v1/open-interest",
                            {"root": ticker.upper()}, date_param)
    if not rows:
        return "(no open-interest rows for that date)"
    exp = expiry or next_expiry(date.fromisoformat(day), 3).isoformat()
    rows = [r for r in rows if r.get("expiration_date") == exp]
    rows = sorted(rows, key=lambda r: -(r.get("open_interest") or 0))[:16]
    if not rows:
        return f"(no rows for expiry {exp} as of {day})"
    keep = ["ticker", "strike_price", "contract_type", "open_interest"]
    return _project(rows, keep)


MASSIVE_TOOLS = [get_wall_map, get_iv_snapshot, get_open_interest]
