"""Real end-of-day IV for the gate — an OPT-IN mode (Phase 16).

The submitted default stays the realized-vol proxy (`gate.IV_BLOAT` ×
`realized_vol_20`); this module exists so the proxy's measured error can
be audited side-by-side instead of argued. Massive's historical Greeks &
IV endpoint (`/options/v1/analytics`, entitlement verified 2026-12-02)
carries EOD `implied_volatility` per (date, strike, expiry) back to
2022-09-01 — earlier days have no rows, and thin expiries may have none
either; both simply mean "no answer" and the gate falls back per-entry
to the proxy (counted in the report's `iv_source`).

Pull strategy is BATCHED PER EXPIRY, never per day: every distinct
`next_expiry(day, dte)` across the requested days costs ONE call
(PolygonClient's on-disk cache under data/study/cache/ — resumable; no
second cache here), and each response is reduced to one number per
(date, expiry): the ATM row's IV — the row whose strike is nearest that
date's `underlying_price` among the date's rows that carry a usable
IV. The map is keyed (iso_day, iso_expiry) so the lookup answers the
gate's exact question with a dict hit and None on any miss.
"""
from __future__ import annotations

from datetime import date
from typing import Callable

from swarm.study.client import PolygonClient
from swarm.study.contracts import next_expiry

ANALYTICS_PATH = "/options/v1/analytics"
ANALYTICS_LIMIT = 50000


def build_iv_map(ticker: str, days: list[date],
                 dte_list: tuple[int, ...] = (7, 30),
                 contract_type: str = "put") -> dict[tuple[str, str], float]:
    """{(iso_day, iso_expiry) -> ATM real IV} over the requested days.

    One Massive call per distinct expiry — next_expiry(day, dte) for
    every day × dte in dte_list — spanning [min(days), max(days)],
    sorted date.asc at the 50000-row cap. Rows are grouped by date; per
    date the ATM row (min |strike_price - underlying_price| among rows
    with a positive implied_volatility) supplies the stored value.
    Expiries with no (usable) rows contribute nothing: a miss is a
    per-entry proxy fallback in the gate, never an error.
    """
    days = sorted(days)
    if not days:
        return {}
    client = PolygonClient()
    first_day, last_day = days[0].isoformat(), days[-1].isoformat()
    expiries = sorted({next_expiry(d, m) for m in dte_list for d in days})
    iv_map: dict[tuple[str, str], float] = {}
    for expiry in expiries:
        payload = client.get(ANALYTICS_PATH, {
            "underlying_ticker": ticker,
            "expiration_date": expiry.isoformat(),
            "contract_type": contract_type,
            "date.gte": first_day,
            "date.lte": last_day,
            "limit": ANALYTICS_LIMIT,
            "sort": "date.asc",
        })
        by_date: dict[str, list[dict]] = {}
        for row in payload.get("results") or []:
            iv = row.get("implied_volatility")
            if not iv or iv <= 0:
                continue  # a row without a usable IV cannot answer
            by_date.setdefault(row["date"], []).append(row)
        expiry_iso = expiry.isoformat()
        for day_iso, rows in by_date.items():
            atm = min(rows, key=lambda r: abs(r["strike_price"] - r["underlying_price"]))
            iv_map[(day_iso, expiry_iso)] = atm["implied_volatility"]
    return iv_map


def iv_lookup_for(ticker: str, days: list[date],
                  dte_list: tuple[int, ...] = (7, 30),
                  contract_type: str = "put") -> Callable[[date, int], float | None]:
    """Gate-ready lookup: real ATM IV for (entry day, dte), None on miss.

    The returned function computes next_expiry(day, dte) and hits the
    map built over `days`. Pass ALL series days (not just the entry
    stride) so the 6-month recent slices — whose entry days can misalign
    with the full-series stride — are covered too. A None (pre-2022-09
    coverage, a thin expiry, a day the contract had no quotes) tells the
    gate to fall back to the proxy for that entry.
    """
    iv_map = build_iv_map(ticker, days, dte_list, contract_type)

    def lookup(day: date, dte: int) -> float | None:
        expiry = next_expiry(day, dte)
        return iv_map.get((day.isoformat(), expiry.isoformat()))

    return lookup
