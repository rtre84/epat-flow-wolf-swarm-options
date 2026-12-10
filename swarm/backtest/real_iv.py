"""Real end-of-day IV for the gate and the paper fills (Phases 16 -> 19).

Phase 16 shipped this as an OPT-IN audit mode (the 1.15x realized-vol
proxy stayed the submitted default). Phase 19 flips the default: real
EOD IV, anchored to the traded strike, is the pricing basis of record
for BOTH the gate (run_gate builds the lookup over its own series days
unless GATE_REAL_IV="0") and the fill engine (fill_approved wires
entry_iv_for). The proxy survives only as the last rung of a 3-step
ladder, and every report states its own coverage:

    strike_real      nearest usable analytics row to the traded anchor
                     strike, within +/- ANCHOR_GRID_STEPS strike-grid
                     steps (the grid the listed chain actually quotes)
    atm_real         the day's ATM row (Phase 16's anchor) when no row
                     near the traded strike exists
    proxy_fallback   realized 20d vol * 1.15 — pre-2022-09 coverage,
                     thin expiries, 50k-row truncation, or Massive
                     unreachable at fill time

Massive's historical Greeks & IV endpoint (/options/v1/analytics,
entitlement verified 2026-12-02) carries EOD implied_volatility per
(date, strike, expiry) back to 2022-09-01; earlier days have no rows
and reduce to proxy_fallback. Pull strategy is BATCHED PER EXPIRY,
never per day (Phase 16, unchanged): every distinct next_expiry(day,
dte) costs ONE call through PolygonClient's on-disk cache
(data/study/cache/, resumable — no second cache here).

Mentor limit, kept honest: the anchor is the row AT the traded strike,
so the skew between strikes is now real, but IV is still flat through
the hold — the entry level marks every bar; no term structure, no
smile beyond the row itself. Flat-per-entry IV is still flat, just at
the right strike.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Callable

from swarm.study.client import PolygonClient
from swarm.study.contracts import next_expiry, strike_step

ANALYTICS_PATH = "/options/v1/analytics"
ANALYTICS_LIMIT = 50000
ANCHOR_GRID_STEPS = 2.0  # max distance, in strike-grid steps, for a strike_real anchor
BAND_LO, BAND_HI = 0.90, 1.10  # rows kept per day, as a fraction of that day's underlying price
IV_SOURCE_KEYS = ("strike_real", "atm_real", "proxy_fallback")


def mode_active() -> bool:
    """GATE_REAL_IV gates the real-IV mode for BOTH the gate and the
    fills: '0' disables it — the proxy escape hatch, byte-identical to
    pre-Phase-19 behavior. Any other value, including unset, keeps it
    ON: the Phase 19 default is real EOD IV, strike-anchored."""
    return (os.getenv("GATE_REAL_IV") or "1") != "0"


def _reduce_day(rows: list[dict]) -> dict | None:
    """One (day, expiry) reduced to {"atm": iv, "strikes": {strike: iv}}.

    rows: this date's usable rows (positive implied_volatility). The ATM
    row is the strike nearest that date's own underlying price (over ALL
    usable rows); `strikes` keeps every usable row inside the BAND — the
    geometry the gate and executor trade (short at 0.96/1.04 x spot,
    width <= 5%/4%) never leaves it, and banding bounds the map's memory
    across a 5y sweep. A day with no usable rows reduces to None: a
    miss is a per-entry proxy fallback, never an error."""
    if not rows:
        return None
    atm = min(rows, key=lambda r: abs(r["strike_price"] - r["underlying_price"]))
    strikes = {r["strike_price"]: r["implied_volatility"] for r in rows
               if BAND_LO * r["underlying_price"] <= r["strike_price"] <= BAND_HI * r["underlying_price"]}
    return {"atm": atm["implied_volatility"], "strikes": strikes}


def resolve_ladder(entry: dict | None, ticker: str,
                   strike: float | None) -> tuple[float, str] | None:
    """(iv, source) for one entry through the Phase 19 ladder, or None
    when there is no data at all — the caller then prices the proxy and
    records proxy_fallback. entry: a _reduce_day result for that
    (day, expiry). The strike rung anchors to the nearest band row
    within +/- ANCHOR_GRID_STEPS grid steps of the traded strike, the
    grid taken from the study's listed-chain convention (contracts.py
    strike_step) so gate and study agree on what 'near' means."""
    if entry is None:
        return None
    strikes = entry["strikes"]
    if strikes and strike is not None:
        k, iv = min(strikes.items(), key=lambda kv: abs(kv[0] - strike))
        if abs(k - strike) <= ANCHOR_GRID_STEPS * strike_step(ticker, strike):
            return (iv, "strike_real")
    return (entry["atm"], "atm_real")


def build_iv_map(ticker: str, days: list[date],
                 dte_list: tuple[int, ...] = (7, 30),
                 contract_type: str = "put") -> dict[tuple[str, str], dict]:
    """{(iso_day, iso_expiry) -> {"atm": iv, "strikes": {strike: iv}}}
    over the requested days.

    One Massive call per distinct expiry — next_expiry(day, dte) for
    every day x dte in dte_list — spanning [min(days), max(days)],
    sorted date.asc at the 50000-row cap (Phase 16 batching, unchanged:
    the Phase 16 cache files hit verbatim whenever the window matches).
    Rows are grouped by date and reduced per day (Phase 19: the ATM row
    PLUS the band's strike->iv map, instead of the single ATM number).
    Expiries with no (usable) rows contribute nothing: a miss is a
    per-entry proxy fallback in the gate, never an error."""
    days = sorted(days)
    if not days:
        return {}
    client = PolygonClient()
    first_day, last_day = days[0].isoformat(), days[-1].isoformat()
    expiries = sorted({next_expiry(d, m) for m in dte_list for d in days})
    iv_map: dict[tuple[str, str], dict] = {}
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
            entry = _reduce_day(rows)
            if entry is not None:
                iv_map[(day_iso, expiry_iso)] = entry
    return iv_map


def iv_lookup_for(ticker: str, days: list[date],
                  dte_list: tuple[int, ...] = (7, 30),
                  contract_type: str = "put",
                  ) -> Callable[[date, int, float | None], tuple[float, str] | None]:
    """Gate-ready strike-aware lookup: (real_iv, source) for an entry
    (day, dte, anchor strike), None on a total miss. Pass ALL series
    days (not just the entry stride) so the 6-month recent slices —
    whose entry days can misalign with the full-series stride — are
    covered too. A None (pre-2022-09 coverage, a thin expiry, a day the
    contract had no quotes) tells the gate to price the proxy for that
    entry."""
    iv_map = build_iv_map(ticker, days, dte_list, contract_type)

    def lookup(day: date, dte: int, strike: float | None) -> tuple[float, str] | None:
        expiry = next_expiry(day, dte)
        return resolve_ladder(
            iv_map.get((day.isoformat(), expiry.isoformat())), ticker, strike)

    return lookup


def entry_iv_for(ticker: str, day: date, dte: int, strike: float | None,
                 contract_type: str = "put") -> tuple[float, str] | None:
    """(iv, source) for ONE entry — the fill engine's resolver.

    One cached Massive call for (day, next_expiry(day, dte)) reduced
    through the SAME ladder as the gate's map path, so a paper fill
    prices at the same basis the gate backtested. None -> the caller
    prices the realized-vol proxy and records proxy_fallback (Massive
    down, thin expiry, pre-2022-09 entry). Signature fixed by
    execute_paper: (underlying, entry day, dte, anchor strike, type)."""
    expiry = next_expiry(day, dte)
    payload = PolygonClient().get(ANALYTICS_PATH, {
        "underlying_ticker": ticker,
        "expiration_date": expiry.isoformat(),
        "contract_type": contract_type,
        "date.gte": day.isoformat(),
        "date.lte": day.isoformat(),
        "limit": ANALYTICS_LIMIT,
        "sort": "date.asc",
    })
    rows = [r for r in payload.get("results") or []
            if (r.get("implied_volatility") or 0) > 0]
    return resolve_ladder(_reduce_day(rows), ticker, strike)


def main(argv: list[str]) -> int:
    """Side-by-side audits for stored specs — the evidence CLI (Phases 19-20):

      ./.venv/bin/python -m swarm.backtest.real_iv <trade_id> [more ids]
      ./.venv/bin/python -m swarm.backtest.real_iv --all
      ./.venv/bin/python -m swarm.backtest.real_iv --all --suffix _stop2x

    Replays gate_spec with an explicit strike-aware lookup — and the
    current-default exit rule, so a --suffix _stop2x run is the Phase 20
    evidence (the 2x premium stop) — writing
    data/backtests/<trade_id><suffix>.json NEXT TO the original audit
    and every earlier side-by-side: nothing is ever touched (Phase 6.3
    immutability extends to evidence). Default suffix _skewiv (Phase
    19, strike-anchored IV); _stop2x is the Phase 20 convention. The
    spec store is never modified: audits re-gate nothing live. Prints
    each verdict with its iv_source tally; exits 2 on usage errors.
    Run from the repo root."""
    suffix = "_skewiv"
    if "--suffix" in argv:
        i = argv.index("--suffix")
        if i + 1 >= len(argv):
            print("--suffix needs a value", file=sys.stderr)
            return 2
        suffix = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if not argv:
        print(__doc__)
        return 2
    from swarm.backtest.gate import CloseSeries, _direction, gate_spec
    from swarm.specstore import load_existing
    from swarm.tools.uw import UWMCPClient

    specs = [sp for sp in load_existing() if sp.get("trade_id")]
    if argv == ["--all"]:
        targets = specs
    else:
        by_id = {sp["trade_id"]: sp for sp in specs}
        targets = [by_id[i] for i in argv if i in by_id]
        missing = [i for i in argv if i not in by_id]
        if missing:
            print(f"unknown trade_id(s): {', '.join(missing)}", file=sys.stderr)
            return 2
    if not targets:
        print("no specs found", file=sys.stderr)
        return 2
    uw = UWMCPClient()
    uw.initialize()
    for sp in targets:
        direction = _direction(sp["strategy"])
        ct = "call" if direction not in ("put_credit", "put_debit") else "put"
        series = CloseSeries.from_uw(uw, sp["underlying"])
        lookup = iv_lookup_for(sp["underlying"], series.dates, contract_type=ct)
        gated = gate_spec(sp, uw, iv_lookup=lookup, audit_suffix=suffix)
        audit = json.loads(
            (Path("data/backtests") / f"{sp['trade_id']}{suffix}.json").read_text())
        print(f"{sp['trade_id']}: {gated['backtest_gate']} "
              f"gate_pass={audit.get('gate_pass')} "
              f"iv_source={json.dumps(audit.get('iv_source'))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
