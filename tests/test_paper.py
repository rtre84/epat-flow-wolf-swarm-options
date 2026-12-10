"""Paper executor + tracker tests. Same synthetic series trick as test_gate:
a deterministic high-vol random walk so weekly option marks clear the
degenerate-net filters for every direction."""
import json
import math
import os
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from swarm.backtest.gate import CloseSeries, IV_BLOAT
from swarm.execute import paper as paper_mod
from swarm.execute import tracker as tracker_mod
from swarm.execute.paper import ORDERS_DIR, execute_paper
from swarm.execute.tracker import mark_all
from swarm.models import SpecStatus, Strategy, TradeSpec

T0 = date(2026, 1, 4)


def make_series(n: int = 400, spot: float = 100.0) -> CloseSeries:
    closes, dts = [], []
    p = spot
    for i in range(n):
        p *= 1.0 + 0.05 * math.sin(i / 9.0) + 0.02 * math.sin(i / 3.0)
        closes.append(round(p, 2))
        dts.append(T0 + timedelta(days=i))
    return CloseSeries(dts, closes)


def fake_uw() -> object:
    return mock.MagicMock()


_N = [0]

def _tid(strategy = None) -> tuple[str, str]:
    _N[0] += 1
    ticker = f"T{_N[0]}"
    return f"{T0.isoformat()}_{ticker}", ticker

def make_spec(strategy: Strategy, risk: float = 300.0) -> TradeSpec:
    trade_id, ticker = _tid()
    return TradeSpec(
        trade_id=trade_id, scan_date=T0, underlying=ticker, strategy=strategy,
        expiry="weekly", max_risk_usd=risk, entry_trigger="flow spike",
        invalidation="close through invalidation level", confidence=7.0,
        signals=["gap_up_on_flow"], backtest_gate=SpecStatus.APPROVED,
    )


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._tmp_orders = paper_mod.ORDERS_DIR
        self._tmp_pnl = tracker_mod.PNL_DIR
        paper_mod.ORDERS_DIR = self.tmp / "orders"
        paper_mod.ORDERS_DIR.mkdir()
        tracker_mod.ORDERS_DIR = paper_mod.ORDERS_DIR  # tracker imported its own binding
        tracker_mod.PNL_DIR = self.tmp / "pnl"
        tracker_mod.PNL_DIR.mkdir()
        self.series = make_series()
        self._patcher = mock.patch.object(CloseSeries, "from_uw", classmethod(
            lambda cls, uw, tk: self.series))
        self._patcher.start()
        # Phase 19: the real-IV mode is ON by default in production; the
        # suite pins the legacy proxy path unless a test opts in — a
        # resolver is only ever built when a test wires a mock itself.
        self._env = mock.patch.dict(os.environ, {"GATE_REAL_IV": "0"})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._patcher.stop()
        paper_mod.ORDERS_DIR = self._tmp_orders
        tracker_mod.ORDERS_DIR = self._tmp_orders
        tracker_mod.PNL_DIR = self._tmp_pnl
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fill_and_degenerate_rejection(self):
        # Phase 7: with a $300 budget, every strategy — including narrow
        # credit spreads — fills with single-contract risk inside the cap.
        ok = [Strategy.LONG_CALL, Strategy.LONG_PUT,
              Strategy.BULL_CALL_SPREAD, Strategy.BEAR_PUT_SPREAD,
              Strategy.BULL_PUT_SPREAD, Strategy.BEAR_CALL_SPREAD]
        for strat in ok:
            spec = make_spec(strat)
            rec = json.loads(execute_paper(spec, fake_uw()).model_dump_json())
            self.assertEqual(rec["status"], "open")
            self.assertGreater(rec["committed_risk_usd"], 0)
            self.assertLessEqual(rec["committed_risk_usd"], rec["max_risk_usd"] + 0.01)
            actions = sorted(l["action"] for l in rec["legs"])
            if rec["direction"] == "long":
                self.assertEqual(actions, ["buy"])
            else:
                self.assertEqual(actions, ["buy", "sell"])
            # net_usd stored positive for both credit and debit books
            self.assertGreater(rec["net_usd"], 0)
            self.assertTrue((paper_mod.ORDERS_DIR / f"{spec.trade_id}.json").exists())

    def test_rejects_cap_too_small_for_any_structure(self):
        # a cap below the cheapest budget-capped structure must be rejected,
        # never oversized (risk_usd_one > cap raises before any fill)
        for strat in (Strategy.LONG_CALL, Strategy.BULL_PUT_SPREAD):
            with self.assertRaises(ValueError):
                execute_paper(make_spec(strat, risk=50.0), fake_uw())

    def test_rejects_unapproved(self):
        spec = make_spec(Strategy.LONG_CALL)
        spec.backtest_gate = SpecStatus.PENDING_BACKTEST
        with self.assertRaises(ValueError):
            execute_paper(spec, fake_uw())

    def test_fill_approved_enforces_chair_confidence_floor(self):
        # mentor item: the chair's 6/10 floor is code, not prose — a
        # downgraded-confidence spec must be skipped, never filled
        from swarm.paper import CHAIR_CONFIDENCE_FLOOR, fill_approved
        spec = make_spec(Strategy.LONG_CALL)
        as_dict = json.loads(spec.model_dump_json())
        as_dict["confidence"] = 4.5
        filled, skipped = fill_approved([as_dict], fake_uw())
        self.assertEqual(filled, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("below the chair floor", skipped[0]["error"])
        self.assertLess(as_dict["confidence"], CHAIR_CONFIDENCE_FLOOR)

    def test_rejects_risky_contract(self):
        # tiny cap below a single contract risk must be rejected, never oversized
        spec = make_spec(Strategy.LONG_CALL, risk=1.0)
        with self.assertRaises(ValueError):
            execute_paper(spec, fake_uw())

    def test_qty_sizing_bounds(self):
        spec = make_spec(Strategy.LONG_CALL)
        rec = execute_paper(spec, fake_uw())
        self.assertLessEqual(rec.qty, paper_mod.MAX_QTY)
        self.assertGreaterEqual(rec.qty, 1)

    # ---- Phase 19: real-IV resolver threading ---------------------------

    def test_resolver_prices_the_fill(self):
        spec = make_spec(Strategy.BULL_PUT_SPREAD)
        rec = execute_paper(spec, fake_uw(),
                            iv_resolver=lambda *a: (0.55, "strike_real"))
        self.assertEqual(rec.entry_iv, 0.55)
        self.assertEqual(rec.iv_source, "strike_real")

    def test_resolver_miss_prices_proxy_and_records_fallback(self):
        spec = make_spec(Strategy.BULL_PUT_SPREAD)
        rec = execute_paper(spec, fake_uw(), iv_resolver=lambda *a: None)
        i = len(self.series.closes) - 1
        self.assertAlmostEqual(
            rec.entry_iv, round(self.series.realized_vol_20(i) * IV_BLOAT, 4))
        self.assertEqual(rec.iv_source, "proxy_fallback")

    def test_legacy_fill_leaves_iv_source_null(self):
        # no resolver (mode off / pre-Phase-19): proxy fill, iv_source null —
        # the record self-describes its basis as the legacy path
        spec = make_spec(Strategy.LONG_CALL)
        rec = execute_paper(spec, fake_uw())
        self.assertIsNone(rec.iv_source)

    def test_resolver_receives_anchor_and_contract_type(self):
        seen = []

        def resolver(ticker, day, dte, strike, ct):
            seen.append((ticker, day, dte, strike, ct))
            return (0.5, "strike_real")

        i = len(self.series.closes) - 1
        spot = self.series.closes[i]
        spec = make_spec(Strategy.BULL_PUT_SPREAD)
        execute_paper(spec, fake_uw(), iv_resolver=resolver)
        self.assertEqual(seen[0][0], spec.underlying)
        self.assertEqual(seen[0][1], self.series.dates[i])
        self.assertEqual(seen[0][2], 7)
        self.assertAlmostEqual(seen[0][3], spot * 0.96)   # the traded short strike
        self.assertEqual(seen[0][4], "put")
        seen.clear()
        spec2 = make_spec(Strategy.BEAR_CALL_SPREAD)
        execute_paper(spec2, fake_uw(), iv_resolver=resolver)
        self.assertAlmostEqual(seen[0][3], spot * 1.04)    # call credit short strike
        self.assertEqual(seen[0][4], "call")

    def test_fill_approved_wires_resolver_when_mode_on(self):
        from swarm.paper import fill_approved
        spec = make_spec(Strategy.BULL_PUT_SPREAD)
        as_dict = json.loads(spec.model_dump_json())
        with mock.patch.dict(os.environ, {"GATE_REAL_IV": "1"}), \
                mock.patch("swarm.backtest.real_iv.entry_iv_for",
                           return_value=(0.55, "strike_real")) as entry:
            filled, skipped = fill_approved([as_dict], fake_uw())
        self.assertEqual(filled, [spec.trade_id])
        self.assertTrue(entry.called)
        order = json.loads(
            (paper_mod.ORDERS_DIR / f"{spec.trade_id}.json").read_text())
        self.assertEqual(order["iv_source"], "strike_real")
        self.assertEqual(order["entry_iv"], 0.55)

    def test_fill_approved_mode_off_stays_proxy(self):
        from swarm.paper import fill_approved
        spec = make_spec(Strategy.BULL_PUT_SPREAD)
        as_dict = json.loads(spec.model_dump_json())
        with mock.patch.dict(os.environ, {"GATE_REAL_IV": "0"}):
            filled, skipped = fill_approved([as_dict], fake_uw())
        self.assertEqual(filled, [spec.trade_id])
        order = json.loads(
            (paper_mod.ORDERS_DIR / f"{spec.trade_id}.json").read_text())
        self.assertIsNone(order["iv_source"])

    def test_mark_tolerates_foreign_files(self):
        # Phase 14 regression: dry-run evidence json in data/orders/ crashed
        # mark_all with KeyError: 'status'. Foreign files are recorded, never
        # fatal.
        (paper_mod.ORDERS_DIR / "dryrun_X.json").write_text(
            json.dumps({"trade_id": "dryrun_X", "transmitted": False}))
        spec = make_spec(Strategy.LONG_CALL)
        execute_paper(spec, fake_uw())
        summary = mark_all(fake_uw())  # must not raise
        rows = {r["trade_id"]: r for r in summary["records"]}
        self.assertIn("dryrun_X", rows)
        self.assertIsNone(rows["dryrun_X"]["status"])  # foreign, not an order
        self.assertIn(spec.trade_id, rows)            # the real order tracked

    def test_mark_closes_and_summarizes(self):
        spec = make_spec(Strategy.BEAR_PUT_SPREAD)
        rec = execute_paper(spec, fake_uw())
        self.assertEqual(rec.status, "open")
        summary = mark_all(fake_uw())
        # series covered by dte=7 bars -> position must reach expiry/stopped/open
        self.assertIn("closed", summary)
        entry = json.loads((paper_mod.ORDERS_DIR / f"{spec.trade_id}.json").read_text())
        if summary["open"] == 0:
            self.assertIn(entry["status"], ("closed",))
            self.assertIsNotNone(entry["pnl_usd"])
            self.assertGreaterEqual(entry["exit_kind"], "")
        else:
            self.assertIsNotNone(entry.get("unrealized_usd"))
        # summary persisted
        self.assertTrue((tracker_mod.PNL_DIR / "summary.json").exists())

    def test_mark_idempotent_closed(self):
        spec = make_spec(Strategy.BULL_CALL_SPREAD)
        execute_paper(spec, fake_uw())
        mark_all(fake_uw())
        before = (paper_mod.ORDERS_DIR / f"{spec.trade_id}.json").read_text()
        summary = mark_all(fake_uw())
        after = (paper_mod.ORDERS_DIR / f"{spec.trade_id}.json").read_text()
        self.assertEqual(before, after)
        self.assertGreaterEqual(summary["tracked"], 1)

    def test_mark_closes_stopped_2x(self):
        # Phase 20: a credit whose close-out cost doubles closes at the 2x
        # level — the split kind flows verbatim into exit_kind, and pnl
        # books at the level (-1x the entry credit), never the overshoot.
        closes = [100.0] * 12
        closes[2] = 50.0                       # bar 2: the crash
        dts = [T0 + timedelta(days=i) for i in range(12)]
        dip = CloseSeries(dts, closes)
        rec = {
            "trade_id": "2099-01-01_DIP", "underlying": "DIP",
            "strategy": "bull_put_spread", "expiry": "weekly",
            "direction": "put_credit", "max_risk_usd": 300.0,
            "entry_date": T0.isoformat(), "entry_spot": 100.0,
            "entry_iv": 0.5, "dte": 7,
            "net_usd": 60.0, "risk_usd_one": 140.0, "qty": 2,
            "committed_risk_usd": 280.0,
            "legs": [{"action": "sell", "right": "P", "strike": 96.0,
                      "qty": 2, "fill_price": 0.0},
                     {"action": "buy", "right": "P", "strike": 94.0,
                      "qty": 2, "fill_price": 0.0}],
            "status": "open",
        }
        (paper_mod.ORDERS_DIR / "2099-01-01_DIP.json").write_text(json.dumps(rec))
        with mock.patch.object(CloseSeries, "from_uw", classmethod(
                lambda cls, uw, tk: dip)):
            summary = mark_all(fake_uw())      # must not raise, must close
        order = json.loads(
            (paper_mod.ORDERS_DIR / "2099-01-01_DIP.json").read_text())
        self.assertEqual(order["status"], "closed")
        self.assertEqual(order["exit_kind"], "stopped_2x")
        self.assertAlmostEqual(order["pnl_usd"], -120.0, places=6)  # -0.6 pts x 100 x 2
        self.assertAlmostEqual(order["pnl_r"], -0.6 / 1.4, places=3)
        self.assertGreaterEqual(summary["closed"], 1)


if __name__ == "__main__":
    unittest.main()
