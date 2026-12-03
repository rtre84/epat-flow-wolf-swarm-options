"""Re-price the live paper book at the CHAIR'S listed structures.

Mentor item: the paper book trades geometry-derived strikes at proxy IV
(entry = 1.15x realized vol) with a 7-trading-bar expiry, while the
chair's actual ideas specify listed strikes and a real expiry. This
prices the listed structures at real Polygon EOD closes and shows both
views side by side. Structures are transcribed verbatim from the specs'
entry triggers (data/specs/trade_specs.json).
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from swarm.study.client import PolygonClient, bars
from swarm.study.contracts import option_ticker

OUT_PATH = Path("data/study/listed_marks.json")

STRUCTURES = [
    {
        "trade_id": "2026-11-25_MU",
        "underlying": "MU",
        "expiry": date(2026, 12, 11),
        "short_k": 595.0,
        "long_k": 590.0,
        "entry_day": "2026-11-25",
        "proxy_view": "577.2/575.2 @ 1.15x realized vol, 7 trading bars (closes Mon Dec 7)",
    },
    {
        "trade_id": "2026-11-25_SMTC",
        "underlying": "SMTC",
        "expiry": date(2026, 12, 18),
        "short_k": 90.0,
        "long_k": 85.0,
        "entry_day": "2026-11-25",
        "proxy_view": "89.21/87.21 @ 1.15x realized vol, 7 trading bars (closes Mon Dec 7)",
    },
]


def _close_on(payload: dict, day_iso: str) -> float | None:
    for b in bars(payload):
        if b["t"] and date.fromtimestamp(b["t"] / 1000).isoformat() == day_iso:
            return b["c"]
    return None


def _last(payload: dict) -> tuple[str, float] | None:
    bs = bars(payload)
    if not bs:
        return None
    b = bs[-1]
    return date.fromtimestamp(b["t"] / 1000).isoformat(), b["c"]


def greeks_for(cli: PolygonClient, opra: str,
               day: str | None = None) -> dict | None:
    """One contract's EOD greeks/IV row — for a given trading date, or the
    latest available (historical Greeks & IV, Massive options analytics)."""
    params = {"ticker": opra, "limit": 1}
    if day is not None:
        params["date"] = day
    else:
        params["sort"] = "date.desc"
    payload = cli.get("/options/v1/analytics", params)
    results = payload.get("results") or []
    return results[0] if results else None


def iv_comparison(listed_iv: float | None, proxy_iv: float | None) -> str:
    """The proxy-fidelity sentence for the report: how far the gate's
    1.15x-realized-vol estimate ran from the real listed IV at entry."""
    if listed_iv is None or proxy_iv is None:
        return "entry IV comparison unavailable"
    gap = round(listed_iv - proxy_iv, 1)
    if gap > 0:
        return f"the gate's proxy IV ran {abs(gap):.1f} points COLD vs the real listed IV"
    if gap < 0:
        return f"the gate's proxy IV ran {abs(gap):.1f} points HOT vs the real listed IV"
    return "the gate's proxy IV matched the real listed IV"


def reprice(client: PolygonClient | None = None) -> list[dict]:
    cli = client or PolygonClient()
    today = date.today().isoformat()
    out: list[dict] = []
    for s in STRUCTURES:
        short_op = option_ticker(s["underlying"], s["expiry"], "P", s["short_k"])
        long_op = option_ticker(s["underlying"], s["expiry"], "P", s["long_k"])
        sp = cli.contract_aggs(short_op, s["entry_day"], today)
        lp = cli.contract_aggs(long_op, s["entry_day"], today)
        stock = cli.stock_aggs(s["underlying"], s["entry_day"], today)

        e_short, e_long = _close_on(sp, s["entry_day"]), _close_on(lp, s["entry_day"])
        last_short, last_long = _last(sp), _last(lp)
        spot_entry, spot_last = _close_on(stock, s["entry_day"]), _last(stock)

        row = {
            "trade_id": s["trade_id"],
            "listed_structure": f"{s['underlying']} {s['short_k']:.0f}/{s['long_k']:.0f}P "
                                f"exp {s['expiry'].isoformat()}",
            "contracts": [short_op, long_op],
            "entry_day": s["entry_day"],
            "listed_entry_credit": None if e_short is None or e_long is None
            else round(e_short - e_long, 2),
            "mark_as_of": (last_short or (None,))[0],
            "listed_mark_now": None if last_short is None or last_long is None
            else round(last_short[1] - last_long[1], 2),
            "listed_unrealized_pts": None,
            "underlying_entry": spot_entry,
            "underlying_now": spot_last[1] if spot_last else None,
            "proxy_view": s["proxy_view"],
            # real IV from the historical Greeks & IV endpoint
            "listed_entry_iv": None,
            "listed_entry_delta": None,
            "listed_iv_now": None,
            "proxy_entry_iv": None,
        }
        g = greeks_for(cli, short_op, s["entry_day"])
        if g and g.get("implied_volatility") is not None:
            row["listed_entry_iv"] = round(g["implied_volatility"] * 100, 1)
            row["listed_entry_delta"] = round(g.get("delta") or 0.0, 3)
        g_now = greeks_for(cli, short_op)
        if g_now and g_now.get("implied_volatility") is not None:
            row["listed_iv_now"] = round(g_now["implied_volatility"] * 100, 1)
        # the proxy book's own IV estimate at entry (1.15x realized vol)
        try:
            order = json.loads(
                (Path("data/orders") / f"{s['trade_id']}.json").read_text())
            row["proxy_entry_iv"] = round(order.get("entry_iv") * 100, 1) \
                if order.get("entry_iv") else None
        except (OSError, json.JSONDecodeError):
            pass
        if row["listed_entry_credit"] is not None and row["listed_mark_now"] is not None:
            row["listed_unrealized_pts"] = round(
                row["listed_entry_credit"] - row["listed_mark_now"], 2)
        out.append(row)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out, indent=2))

    print(f"{'trade':20s} {'listed structure':28s} {'entry credit':>12s} "
          f"{'mark now':>9s} {'unreal':>7s} {'entry IV (real/proxy)':>22s}")
    for r in out:
        ivs = "-" if r["listed_entry_iv"] is None else \
            f"{r['listed_entry_iv']}% / {r['proxy_entry_iv']}%"
        print(f"{r['trade_id']:20s} {r['listed_structure']:28s} "
              f"{str(r['listed_entry_credit']):>12s} "
              f"{str(r['listed_mark_now']):>9s} "
              f"{str(r['listed_unrealized_pts']):>7s} {ivs:>22s}")
    print("\nProxy book view (for comparison):")
    for r in out:
        print(f"  {r['trade_id']}: {r['proxy_view']}")
        print(f"    entry IV: {iv_comparison(r['listed_entry_iv'], r['proxy_entry_iv'])}")
    return out


if __name__ == "__main__":
    reprice()
