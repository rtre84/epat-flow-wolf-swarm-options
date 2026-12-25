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
from swarm.models import SpecStatus, Strategy, TradeSpec, prose_cap_violations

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


class _PaperFixtures(unittest.TestCase):
    """Shared hermetic fixtures for the paper tests: tmp orders/pnl dirs,
    a synthetic series patched over CloseSeries.from_uw, and
    GATE_REAL_IV=0 so nothing ever builds a real-IV resolver. Test
    methods live in the subclasses (PaperTests, ProseCapTests) — this
    class stays method-free so the suite runs each test once."""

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


class PaperTests(_PaperFixtures):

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
        # Phase 20/22: a credit whose close-out cost doubles closes
        # stopped_2x — and because the crash bar gaps the cost to the
        # full width, the booking is the OBSERVED close at the cap: the
        # entire committed risk, the defined-risk floor.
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
        # the gap books the observed close at the cap: -1.4 pts x 100 x 2
        self.assertAlmostEqual(order["pnl_usd"], -280.0, places=6)
        self.assertAlmostEqual(order["pnl_r"], -1.0, places=6)
        self.assertGreaterEqual(summary["closed"], 1)


class ProseCapTests(_PaperFixtures):
    """Phase 21: the prose-strike cap check — the mentor's cap flag.

    The schema validates the max_risk_usd FIELD; the validator checks the
    STRUCTURE the prose describes. Enforcement rides fill_approved (the
    Phase 11 confidence-floor precedent). The cases use the chair's real
    historical language, including the verbatim SMTC prose the mentor
    flagged ($360 at its listed credit; $500 width-only — the prose never
    stated a premium at all). Inherits PaperTests' hermetic setUp (tmp
    orders dir, synthetic series, GATE_REAL_IV=0) so the fill cases never
    touch the network."""

    def _spec(self, trigger, cap=300.0):
        trade_id, ticker = _tid()
        return TradeSpec(
            trade_id=trade_id, scan_date=T0, underlying=ticker,
            strategy=Strategy.BULL_PUT_SPREAD, expiry="weekly",
            max_risk_usd=cap, entry_trigger=trigger,
            invalidation="Exit the spread if the underlying closes below the short strike.",
            confidence=7.0, signals=["flow_sweep_green"],
            backtest_gate=SpecStatus.APPROVED,
        )

    def test_credit_stated_uses_width_minus_credit(self):
        # (2 - 1.50) * 100 = $50 fits the cap
        spec = self._spec(
            "Sell the $100 put and buy the $98 put for a net credit of $1.50 or more.")
        self.assertEqual(prose_cap_violations(spec), [])

    def test_unstated_credit_falls_to_the_width_only_bound(self):
        # the mentor's SMTC case, verbatim: strikes described, premium not
        spec = self._spec(
            "Enter only if SMTC pulls back to trade between $90.00 and $92.00 "
            "while holding above the $90.00 put wall; sell the 2026-12-18 "
            "$90 put and buy the 2026-12-18 $85 put.")
        v = prose_cap_violations(spec)
        self.assertEqual(len(v), 1)
        self.assertIn("risk $500.00", v[0])
        self.assertIn("width-only", v[0])
        self.assertIn("90/85", v[0])

    def test_credit_stated_but_over_cap_is_refused(self):
        # the 2026-11-06 record's own prose: (5 - 2.00) * 100 = $300 against
        # its $250 field — the mentor's flag was more prevalent than his
        # one example
        spec = self._spec(
            "Sell the $680 put and buy the $675 put in the December monthly "
            "cycle for a net credit of $2.00 or more.", cap=250.0)
        v = prose_cap_violations(spec)
        self.assertEqual(len(v), 1)
        self.assertIn("risk $300.00", v[0])
        self.assertIn("credit $2", v[0])

    def test_debit_stated_uses_the_debit(self):
        # a debit spread's max loss is the premium paid, not the width
        spec = self._spec(
            "Buy the $100 call and sell the $105 call for a net debit of $1.50.")
        self.assertEqual(prose_cap_violations(spec), [])

    def test_dates_levels_and_walls_do_not_pair(self):
        # "12/17" dates, gamma magnets, and put-wall phrases never pair
        # into a structure — only one-sold-one-bought option legs do
        spec = self._spec(
            "Enter only if MU reclaims and holds above the 690 gamma magnet "
            "before the 12/17 earnings print.")
        self.assertEqual(prose_cap_violations(spec), [])

    def test_fill_approved_refuses_prose_over_cap(self):
        from swarm.paper import fill_approved
        spec = self._spec(
            "Sell the $100 put and buy the $90 put for a net credit of $1.00 or more.")
        as_dict = json.loads(spec.model_dump_json())
        filled, skipped = fill_approved([as_dict], fake_uw())
        self.assertEqual(filled, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("prose-cap", skipped[0]["error"])

    def test_fill_approved_fills_clean_prose(self):
        from swarm.paper import fill_approved
        spec = self._spec(
            "Sell the $100 put and buy the $98 put for a net credit of $1.50 or more.")
        as_dict = json.loads(spec.model_dump_json())
        filled, skipped = fill_approved([as_dict], fake_uw())
        self.assertEqual(filled, [spec.trade_id])
        self.assertEqual(skipped, [])


if __name__ == "__main__":
    unittest.main()
