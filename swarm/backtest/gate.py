"""Custom daily-bar simulator for the 6 defined-risk archetypes.

Fidelity contract (documented limitation):
- Underlying bars: UW daily closes (5Y pull), not intraday.
- Option legs: Black–Scholes marks with entry IV = Massive's real EOD IV
  for the traded strike (Phase 19 default; Phase 16 audited it as an
  ATM-only opt-in): every entry resolves through a 3-rung ladder —
  strike_real (nearest analytics row to the anchor strike, within
  ANCHOR_GRID_STEPS grid steps) -> atm_real -> the realized 20d vol *
  1.15 proxy — counted in the report's `iv_source`. IV is still flat
  per entry: no term structure through the hold, no smile beyond the
  row itself. GATE_REAL_IV=0 restores the pre-Phase-19 proxy default
  byte-identically.
- Entry: every `step_days` trading days, both 7d (weekly) and 30d (monthly)
  holds simulated; approval requires the TRADED 7d profile (Phase 18) —
  the 30d profile stays in the report as a diagnostic and approves
  nothing (the mentor-flagged either-leg flaw, fixed).
- Exit: at expiry, with a credit stop (Phase 20 — the 2x premium stop
  shipped): a credit position stops when the close-out cost reaches
  min(CREDIT_STOP_MULT x entry net, full spread width) — a thin credit
  stops when the cost doubles; a rich credit (2x net >= width) can
  never trigger it and keeps the total-loss width stop. Debit positions
  stop at ~2% of entry (unchanged). All exits are close-based daily
  bars; pnl books the OBSERVED close-out cost, capped at the width
  (Phase 22 — a gap through the stop books the gap, never worse than
  the total loss).

This validates the *archetype on this ticker* (population stats), not one
hand-picked contract. The chair's prose triggers stay unverifiable math on
purpose: LLM text never gates execution.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from swarm.tools.uw import UWMCPClient

CACHE_DIR = Path("data/backtests/cache")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

DAYS_PER_YEAR = 252
IV_BLOAT = 1.15
ENTRY_STEP_DAYS = 5
RISK_WIDTH_BUFFER = 0.8  # fraction of max_risk_usd a single contract's width may consume
COVERAGE_WARN_SHARE = 0.20  # Phase 19: warn when this share of priced entries fell back past the traded strike
CREDIT_STOP_MULT = 2.0  # Phase 20: credit stop level, in entry credits (the "2x premium" stop); capped at full width
STRATEGIES = (
    "long_call", "long_put",
    "bull_put_spread", "bear_call_spread",
    "bull_call_spread", "bear_put_spread",
)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_price(spot: float, strike: float, t_years: float, iv: float, is_call: bool) -> float:
    if t_years <= 0 or iv <= 0 or spot <= 0:
        return max(0.0, (spot - strike) if is_call else (strike - spot))
    vol_t = iv * math.sqrt(t_years)
    d1 = (math.log(spot / strike) + 0.5 * iv * iv * t_years) / vol_t
    d2 = d1 - vol_t
    if is_call:
        return spot * _norm_cdf(d1) - strike * _norm_cdf(d2)
    return strike * _norm_cdf(-d2) - spot * _norm_cdf(-d1)


def _should_refresh(last_date: date | None, today: date | None = None) -> bool:
    """Cached closes are refreshed when the newest bar is more than one
    calendar day old — tolerates weekends/holidays, but never lets the gate,
    fills, or marks run on a stale close (the MU cache written 2026-11-07
    silently froze the paper book at the 11-06 close until this check)."""
    if last_date is None:
        return True
    return (today or date.today()) - last_date > timedelta(days=1)


@dataclass
class CloseSeries:
    dates: list[date]
    closes: list[float]

    @classmethod
    def from_uw(cls, uw: UWMCPClient, ticker: str) -> "CloseSeries":
        cache = CACHE_DIR / f"{ticker}_close_5y.json"
        payload: list | None = None
        if cache.exists():
            try:
                payload = json.loads(cache.read_text())
                last = max(r["date"] for r in payload) if payload else None
                if _should_refresh(date.fromisoformat(last) if last else None):
                    payload = None  # stale: re-pull and overwrite
            except (json.JSONDecodeError, KeyError, ValueError):
                payload = None  # corrupt cache: re-pull
        if payload is None:
            r = uw.call_tool("get_ticker_close_prices", {"ticker": ticker, "timeframe": "5Y"})
            payload = json.loads(r["result"]["content"][0]["text"]).get("data", [])
            cache.write_text(json.dumps(payload))
        rows = sorted(payload, key=lambda x: x["date"])
        return cls([date.fromisoformat(r["date"]) for r in rows], [float(r["c"]) for r in rows])

    def realized_vol_20(self, i: int) -> float:
        if i < 20:
            return 0.35
        rets = [math.log(self.closes[j] / self.closes[j - 1]) for j in range(i - 19, i + 1)]
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        return max(0.08, min(3.0, math.sqrt(var * DAYS_PER_YEAR)))


def _pick_strikes(spot: float, direction: str, dte: int,
                  max_risk_usd: float | None = None) -> tuple[float | None, float | None]:
    """(short, long) strikes for the archetype as % offsets from spot; longs
    have short=None. With a risk budget (Phase 7), the spread width shrinks
    so a single contract fits inside it: width = min(geometric,
    floor(max_risk_usd * RISK_WIDTH_BUFFER / 100)) points, minimum 1 pt.
    Gate and executor share this, so the gate backtests the exact structure
    the paper book can actually fill. max_risk_usd=None keeps the legacy
    geometric width."""
    if direction == "long":
        return None, spot * 1.00  # ATM-ish long option
    short_off, long_off, width_frac = {
        "put_credit": (0.96, 0.91, 0.05),   # sell lower put, buy lower put
        "call_credit": (1.04, 1.09, 0.05),  # sell near call, buy far call
        "call_debit": (1.04, 1.00, 0.04),   # buy near call, sell far call
        "put_debit": (0.96, 1.00, 0.04),    # buy near put, sell lower put
    }[direction]
    short_k = spot * short_off
    width = spot * width_frac
    if max_risk_usd is not None:
        budget_width = max(1.0, math.floor(max_risk_usd * RISK_WIDTH_BUFFER / 100))
        width = min(width, budget_width)
    sign = 1.0 if long_off > short_off else -1.0
    return short_k, short_k + sign * width


def _direction(strategy: str) -> str:
    return {
        "long_call": "long",
        "long_put": "long",
        "bull_put_spread": "put_credit",
        "bear_call_spread": "call_credit",
        "bull_call_spread": "call_debit",
        "bear_put_spread": "put_debit",
    }[strategy]


def bs_legs(
    spot: float,
    short_k: float | None,
    long_k: float | None,
    t_left: float,
    iv: float,
    is_call: bool,
) -> tuple[float, float]:
    """Mark of (short leg, long leg) positions; absent legs price 0.0."""
    leg_short = 0.0 if short_k is None else bs_price(spot, short_k, t_left, iv, is_call)
    leg_long = 0.0 if long_k is None else bs_price(spot, long_k, t_left, iv, is_call)
    return leg_short, leg_long


def metrics_for_direction(
    spot: float,
    short_k: float | None,
    long_k: float | None,
    t0: float,
    iv: float,
    is_call: bool,
    direction: str,
    min_net: float | None = None,
) -> tuple[float, float]:
    """(net, risk) in premium points for the given archetype direction.

    min_net defaults to a width-scaled premium floor (Phase 7):
    max(0.25 pt, 10% of spread width) for spreads — the flat legacy 1.0-pt
    floor would auto-reject every budget-capped narrow spread as
    degenerate — and 1.0 pt for single legs. Pass min_net explicitly to
    override."""
    if short_k is None and long_k is None:
        raise ValueError("no legs")
    leg_short, leg_long = bs_legs(spot, short_k, long_k, t0, iv, is_call)
    if direction.endswith("credit"):
        net = leg_short - leg_long
    else:
        net = leg_long - leg_short
    if min_net is None:
        if short_k is not None and long_k is not None:
            min_net = max(0.25, 0.10 * abs(short_k - long_k))
        else:
            min_net = 1.0
    if net <= min_net:
        raise ValueError(f"degenerate structure net={net:.4f} <= floor {min_net:.4f}")
    if direction.endswith("credit"):
        if short_k is None or long_k is None:
            raise ValueError("credit structure missing a leg")
        risk = abs(short_k - long_k) - net
    else:
        risk = net
    if risk <= 0:
        raise ValueError(f"nonpositive risk={risk:.4f}")
    return net, risk


def position_outcome(
    series: CloseSeries,
    entry_i: int,
    direction: str,
    short_k: float | None,
    long_k: float | None,
    iv: float,
    net: float,
    risk: float,
    dte: int,
    stop_mult: float | None = CREDIT_STOP_MULT,
) -> dict:
    """Walk one position bar-by-bar from entry_i; identical close logic for
    the backtest and the live paper book.

    Stop semantics (Phase 20 — the 2x premium stop shipped; Phase 22 —
    gap booking): a credit position stops when the close-out cost
    reaches min(stop_mult * net, net + risk) — at the default 2.0 that
    is 2x the entry credit. A rich credit (stop_mult * net >= width)
    can never trigger it and keeps the full-width stop (total loss).
    stop_mult=None restores the legacy width-only behavior
    (pre-Phase-20 pins/audits). Debit positions stop if the spread
    value falls to ~2% of entry — unchanged. All exits are close-based
    (daily bars); pnl books the OBSERVED close-out cost on the
    triggering bar, capped at the full width (Phase 22, mentor round 3:
    a gap through the stop books the gap — never the stop level, never
    worse than the total loss). dte is TRADING BARS from entry.

    Returns:
      stopped_2x / stopped_width (credits) / stopped (debits):
                 {"kind", "exit_i", "exit_date", "exit_spot", "pnl"}
      expiry:   {"kind": "expiry", ...}
      unresolved: {"kind": "open", "mark_i", "mark_date", "mark_spot",
                   "value"}  — value is position worth at last bar (∓ sign-of-net
                   convention: what closing now costs for credit, gains for debit)
      pnl is per contract premium, positive = profit, negative = loss.
    """
    is_call = direction not in ("put_credit", "put_debit")
    n = len(series.dates)
    expiry_i = min(entry_i + dte, n - 1)
    credit = direction.endswith("credit")
    # Phase 20: the credit stop level — 2x entry credit, capped at the
    # spread's full width (the close-out cost cannot exceed it, so rich
    # credits keep the legacy total-loss stop).
    if credit:
        width = net + risk
        stop_level = width if stop_mult is None else min(stop_mult * net, width)
    mark_i = entry_i
    while mark_i < expiry_i and mark_i < n - 1:
        mark_i += 1
        cur_spot = series.closes[mark_i]
        t_left = max(0.0, (dte - (mark_i - entry_i)) / DAYS_PER_YEAR)
        short_m, long_m = bs_legs(cur_spot, short_k, long_k, t_left, iv, is_call)
        if credit:
            value = short_m - long_m  # cost to close
            if value >= stop_level:
                kind = ("stopped_width" if stop_level >= width else "stopped_2x")
                # Phase 22 (mentor round 3): book the OBSERVED close-out
                # cost, capped at the full width — the check runs on daily
                # closes, so a gap through the stop exits at the close, not
                # the level; the cap is the defined-risk floor, never worse
                # than the total loss. The width stop books identically to
                # the legacy rule (its trigger already sits at the cap).
                return {
                    "kind": kind, "exit_i": mark_i,
                    "exit_date": series.dates[mark_i].isoformat(),
                    "exit_spot": cur_spot,
                    "pnl": net - min(value, net + risk),
                }
        else:
            value = long_m - short_m  # position worth
            if value <= 0.02 * net:
                return {
                    "kind": "stopped", "exit_i": mark_i,
                    "exit_date": series.dates[mark_i].isoformat(),
                    "exit_spot": cur_spot, "pnl": value - net,
                }
    if mark_i >= expiry_i and (mark_i - entry_i) >= dte:
        cur_spot = series.closes[mark_i]
        short_m, long_m = bs_legs(cur_spot, short_k, long_k, 0.0, iv, is_call)
        if credit:
            pnl = net - (short_m - long_m)
        else:
            pnl = (long_m - short_m) - net
        return {
            "kind": "expiry", "exit_i": mark_i,
            "exit_date": series.dates[mark_i].isoformat(),
            "exit_spot": cur_spot, "pnl": pnl,
        }
    cur_spot = series.closes[mark_i]
    t_left = max(0.0, (dte - (mark_i - entry_i)) / DAYS_PER_YEAR)
    short_m, long_m = bs_legs(cur_spot, short_k, long_k, t_left, iv, is_call)
    value = (short_m - long_m) if credit else (long_m - short_m)
    return {
        "kind": "open", "mark_i": mark_i,
        "mark_date": series.dates[mark_i].isoformat(),
        "mark_spot": cur_spot, "value": value,
    }


def simulate_archetype(series: CloseSeries, strategy: str, dte: int,
                       max_risk_usd: float | None = None,
                       iv_lookup: Callable[[date, int, float], tuple[float, str] | None] | None = None,
                       iv_counts: dict | None = None) -> list[float]:
    """Enter archetype every ENTRY_STEP_DAYS; returns list of R-multiples (pnl/risk).
    With max_risk_usd, every historical entry uses budget-capped strikes —
    the exact structure the paper executor would fill for this spec.
    iv_lookup (Phase 19 default via run_gate) supplies real EOD IV per
    (entry day, dte, anchor strike), returning (iv, source); entries where
    it returns None fall back to the realized-vol proxy. Strikes are picked
    BEFORE the lookup so the IV anchors to the traded short strike — the
    Phase 16 audit priced ATM vol for a ~4%-OTM short strike, the skew gap
    this closes (longs anchor at their single ATM-ish strike). iv_counts,
    when given, tallies which rung priced the surviving entries —
    strike_real / atm_real / proxy_fallback, summing to len(results) —
    so the report can state its own coverage honestly."""
    direction = _direction(strategy)
    is_call = direction not in ("put_credit", "put_debit")
    results: list[float] = []
    for i in range(20, len(series.dates) - 1, ENTRY_STEP_DAYS):
        spot = series.closes[i]
        short_k, long_k = _pick_strikes(spot, direction, dte, max_risk_usd)
        anchor_k = short_k if short_k is not None else long_k
        source = "proxy_fallback"
        iv0 = None
        if iv_lookup is not None:
            hit = iv_lookup(series.dates[i], dte, anchor_k)
            if hit is not None:
                iv0, source = hit
        if iv0 is None:
            iv0 = series.realized_vol_20(i) * IV_BLOAT
        t0 = dte / DAYS_PER_YEAR
        try:
            net, risk = metrics_for_direction(spot, short_k, long_k, t0, iv0, is_call, direction)
        except ValueError:
            continue
        if iv_counts is not None:
            iv_counts[source] = iv_counts.get(source, 0) + 1
        out = position_outcome(series, i, direction, short_k, long_k, iv0, net, risk, dte)
        if out["kind"] == "open":
            # backtest keeps the entry even if series ends mid-hold;
            # treat current value as realized estimate (pnl on exit assumption)
            cur = out["value"]
            pnl = (net - cur) if direction.endswith("credit") else (cur - net)
        else:
            pnl = out["pnl"]
        results.append(pnl / risk)
    return results


def evaluate(series: CloseSeries, strategy: str, dte: int,
             max_risk_usd: float | None = None,
             iv_lookup: Callable[[date, int, float], tuple[float, str] | None] | None = None,
             iv_counts: dict | None = None) -> dict:
    rs = simulate_archetype(series, strategy, dte, max_risk_usd,
                            iv_lookup, iv_counts)
    if not rs:
        return {"dte": dte, "n": 0, "win_rate": 0.0, "mean_r": 0.0, "median_r": 0.0, "max_r": 0.0, "min_r": 0.0}
    rs.sort()
    n = len(rs)
    return {
        "dte": dte,
        "n": n,
        "win_rate": round(sum(1 for r in rs if r > 0) / n, 3),
        "mean_r": round(sum(rs) / n, 3),
        "median_r": round(rs[n // 2], 3),
        "max_r": round(rs[-1], 3),
        "min_r": round(rs[0], 3),
    }


def run_gate(ticker: str, strategy: str, uws: UWMCPClient | None = None,
             max_risk_usd: float | None = None,
             iv_lookup: Callable[[date, int, float], tuple[float, str] | None] | None = None) -> dict:
    """Full archetype gate: both 7d and 30d holds simulated; approval
    requires the TRADED holding period (Phase 18) — gate_pass == 7d_pass;
    the 30d profile stays in the report as a diagnostic and approves
    nothing. With max_risk_usd, entries are simulated with budget-capped
    strikes (Phase 7) and the report records the budget the legacy
    geometry would have required (mentor's 'increase the budget and
    check' sensitivity).

    IV basis (Phase 19): real EOD IV, strike-anchored, is the DEFAULT —
    when no explicit iv_lookup is given and GATE_REAL_IV is not "0", a
    strike-aware lookup (swarm.backtest.real_iv) is built over the
    series days (one batched Massive call per distinct expiry, cached),
    contract_type following the strategy's direction, and the report
    gains a 3-key "iv_source" tally plus a coverage_warning when more
    than COVERAGE_WARN_SHARE of priced entries fell back past the
    traded strike. GATE_REAL_IV=0 (or an explicit None lookup) keeps
    the pre-Phase-19 proxy default: no lookup, no iv_source key —
    byte-identical."""
    uw = uws or UWMCPClient()
    uw.initialize()
    series = CloseSeries.from_uw(uw, ticker)
    direction = _direction(strategy)
    if iv_lookup is None:
        from swarm.backtest.real_iv import iv_lookup_for, mode_active
        if mode_active():
            iv_lookup = iv_lookup_for(
                ticker, series.dates, dte_list=(7, 30),
                contract_type="call" if direction not in ("put_credit", "put_debit") else "put")
    report = {"ticker": ticker, "strategy": strategy, "profiles": {},
              # Phase 20 provenance: a report states its own exit rule, so
              # post-Phase-20 audits are distinguishable from the hold-to-
              # expiry originals at a glance.
              "stop_rule": "credit stop at min(2x entry net, full width), "
                           "booked at the observed close capped at the width; "
                           "debit stop at 2% of entry net"}
    iv_counts = None
    if iv_lookup is not None:
        from swarm.backtest.real_iv import IV_SOURCE_KEYS
        iv_counts = {k: 0 for k in IV_SOURCE_KEYS}
    for dte in (7, 30):
        m = evaluate(series, strategy, dte, max_risk_usd, iv_lookup, iv_counts)
        report["profiles"][f"{dte}d"] = m
        report[f"{dte}d_pass"] = (
            m["n"] >= 30 and m["win_rate"] >= 0.30 and m["mean_r"] >= 0.05)
    report["gate_pass"] = bool(report["7d_pass"])
    # slice recent-regime sanity: re-run last 6 months only
    months = 128  # ~6 months of bars
    recent = CloseSeries(series.dates[-months:], series.closes[-months:])
    for dte in (7, 30):
        m = evaluate(recent, strategy, dte, max_risk_usd, iv_lookup, iv_counts)
        report["profiles"][f"{dte}d_recent"] = m
        report[f"{dte}d_recent_pass"] = (
            m["n"] >= 8 and m["win_rate"] >= 0.25 and m["mean_r"] >= 0.0
        )
    if iv_counts is not None:
        report["iv_source"] = iv_counts
        total = sum(iv_counts.values())
        fallback = iv_counts["atm_real"] + iv_counts["proxy_fallback"]
        if total and fallback / total > COVERAGE_WARN_SHARE:
            report["coverage_warning"] = (
                f"{fallback / total:.0%} of priced entries fell back past the "
                f"traded strike (atm_real + proxy_fallback) — mixed-basis gate "
                f"numbers; see iv_source")
    if max_risk_usd is not None:
        latest = series.closes[-1]
        width_frac = 0.05 if direction.endswith("credit") else 0.04
        report["risk_budget"] = {
            "cap_usd": max_risk_usd,
            "width_rule": "min(geometric, floor(cap*0.8/100)) pts, min 1 pt",
            "legacy_geometry_width_risk_usd": round(latest * width_frac * 100, 1),
            "legacy_note": "width-only upper bound at the latest close; the "
                           "budget the old fixed-% geometry would have required",
        }
    return report


def gate_spec(spec: dict, uws: UWMCPClient | None = None,
              iv_lookup: Callable[[date, int, float], tuple[float, str] | None] | None = None,
              audit_suffix: str = "") -> dict:
    """Backtest-gate one spec dict — writes report under data/backtests/.
    audit_suffix (Phase 16) writes a SIDE-BY-SIDE audit file
    <trade_id><audit_suffix>.json — e.g. the real-IV replay of a live
    spec lands next to the original without touching it; the default ""
    writes exactly today's filename. iv_lookup None (the default) defers
    to run_gate's Phase 19 env-default: real strike-anchored IV unless
    GATE_REAL_IV="0"."""
    out_dir = Path("data/backtests")
    out_dir.mkdir(parents=True, exist_ok=True)
    report = run_gate(spec["underlying"], spec["strategy"], uws,
                      max_risk_usd=spec.get("max_risk_usd"), iv_lookup=iv_lookup)
    report["trade_id"] = spec["trade_id"]
    (out_dir / f"{spec['trade_id']}{audit_suffix}.json").write_text(json.dumps(report, indent=2))
    spec = dict(spec)
    # recent-regime sanity is advisory in v1 (documented limitation)
    spec["backtest_gate"] = "approved" if report["gate_pass"] else "rejected"
    return spec
