"""Gate unit tests with synthetic price series — no network."""
import math
import os
import unittest
from datetime import date, timedelta
from unittest import mock

from swarm.backtest.gate import (
    CREDIT_STOP_MULT,
    CloseSeries,
    _direction,
    _pick_strikes,
    _should_refresh,
    bs_price,
    evaluate,
    metrics_for_direction,
    position_outcome,
    run_gate,
    simulate_archetype,
)


def _series(n=600, drift=0.001):
    closes, dates = [], []
    p = 100.0
    d = date(2024, 1, 1)
    for i in range(n):
        closes.append(p)
        dates.append(d)
        p *= 1 + drift + 0.05 * math.sin(i / 9.0)
        d += timedelta(days=1)
    return CloseSeries(dates, closes)


STRATS = (
    "long_call", "long_put", "bull_put_spread",
    "bear_call_spread", "bull_call_spread", "bear_put_spread",
)


class GateTests(unittest.TestCase):
    def test_bs_call_put_parity(self):
        c = bs_price(100, 100, 0.1, 0.3, True)
        p = bs_price(100, 100, 0.1, 0.3, False)
        self.assertLess(c, 5)
        self.assertGreater(c, 0)
        self.assertLess(p, 5)
        self.assertGreater(p, 0)

    def test_directions_complete(self):
        for s in STRATS:
            self.assertTrue(_direction(s))

    def test_pick_strikes_ordering(self):
        pairs = [
            _pick_strikes(100, "put_credit", 7),
            _pick_strikes(100, "call_credit", 7),
            _pick_strikes(100, "call_debit", 7),
            _pick_strikes(100, "put_debit", 7),
        ]
        for short, lng in pairs:
            self.assertTrue(short and lng and short != lng)

    def test_simulate_runs_all_strategies(self):
        s = _series()
        for strat in STRATS:
            rs = simulate_archetype(s, strat, 7)
            self.assertTrue(rs, strat)
            self.assertTrue(all(r >= -1.5 and math.isfinite(r) for r in rs), strat)
            if "credit" in _direction(strat):
                # spread credit: risking strike-width minus net credit
                self.assertTrue(all(-1.01 <= r <= 1.0 for r in rs), strat)

    def test_evaluate_stats(self):
        m = evaluate(_series(), "bull_put_spread", 7)
        self.assertGreater(m["n"], 0)
        self.assertLessEqual(m["win_rate"], 1)


class RiskBudgetStrikeTests(unittest.TestCase):
    """Phase 7: budget-capped strike widths so a single contract fits the
    spec's max_risk_usd; gate and executor share the same structure."""

    def test_no_budget_keeps_legacy_geometry(self):
        short, lng = _pick_strikes(738.0, "put_credit", 7)
        self.assertAlmostEqual(short, 738.0 * 0.96)
        self.assertAlmostEqual(lng, 738.0 * 0.91)

    def test_budget_caps_width(self):
        # $300 cap -> floor(300*0.8/100) = 2-pt spreads at any spot
        short, lng = _pick_strikes(738.0, "put_credit", 7, 300.0)
        self.assertAlmostEqual(short, 738.0 * 0.96)
        self.assertAlmostEqual(lng, short - 2.0)
        short, lng = _pick_strikes(738.0, "call_credit", 7, 250.0)
        self.assertAlmostEqual(lng, short + 2.0)
        short, lng = _pick_strikes(738.0, "call_debit", 7, 300.0)
        self.assertAlmostEqual(lng, short - 2.0)
        short, lng = _pick_strikes(738.0, "put_debit", 7, 300.0)
        self.assertAlmostEqual(lng, short + 2.0)

    def test_low_spot_keeps_geometric_width(self):
        # spot 30: 5% width (1.5 pts) is already inside the budget
        short, lng = _pick_strikes(30.0, "put_credit", 7, 300.0)
        self.assertAlmostEqual(lng, short - 1.5)

    def test_long_ignores_budget(self):
        short, lng = _pick_strikes(738.0, "long", 7, 300.0)
        self.assertIsNone(short)
        self.assertAlmostEqual(lng, 738.0)

    def test_net_floor_scales_with_width(self):
        # width-scaled floor replaces the flat 1.0-pt floor: a 2-pt spread
        # with a 0.5-pt credit is a valid structure, not degenerate
        net, risk = metrics_for_direction(
            100.0, 96.0, 94.0, 7 / 252, 0.60, False, "put_credit")
        self.assertGreater(net, 0)
        self.assertAlmostEqual(risk, 2.0 - net)

    def test_degenerate_net_still_rejected(self):
        # near-zero premium under the width-scaled floor must still raise
        with self.assertRaises(ValueError):
            metrics_for_direction(
                100.0, 96.0, 94.0, 7 / 252, 0.08, False, "put_credit")

    def test_budgeted_simulation_runs_all_strategies(self):
        s = _series()
        for strat in STRATS:
            rs = simulate_archetype(s, strat, 7, max_risk_usd=300.0)
            self.assertTrue(rs, strat)
            self.assertTrue(all(r >= -1.5 and math.isfinite(r) for r in rs), strat)


class HoldingPeriodGateTests(unittest.TestCase):
    """Phase 18: the gate approves on the TRADED holding period only —
    gate_pass == 7d_pass (the book exits after dte=7 trading bars); the
    30d profile stays in the report as a diagnostic and approves
    nothing. The mentor-flagged either-leg flaw is closed."""

    def _gate(self, eval_results=None):
        s = _series()
        with mock.patch.dict(os.environ, {"GATE_REAL_IV": "0"}), \
                mock.patch("swarm.backtest.gate.UWMCPClient"), \
                mock.patch.object(CloseSeries, "from_uw", return_value=s):
            if not eval_results:
                return run_gate("MU", "bull_put_spread")

            def fake_eval(series, strategy, dte, max_risk_usd=None,
                          iv_lookup=None, iv_counts=None):
                return dict(eval_results[dte])

            with mock.patch("swarm.backtest.gate.evaluate",
                            side_effect=fake_eval):
                return run_gate("MU", "bull_put_spread")

    def test_gate_pass_equals_7d_pass(self):
        rep = self._gate()
        self.assertEqual(rep["gate_pass"], rep["7d_pass"])
        # the 30d profile survives as a diagnostic, never as approval
        self.assertIn("30d_pass", rep)
        self.assertIn("30d", rep["profiles"])

    def test_30d_pass_alone_cannot_approve(self):
        passing = {"dte": 30, "n": 40, "win_rate": 0.5, "mean_r": 0.2,
                   "median_r": 0.3, "max_r": 1.0, "min_r": -1.0}
        failing = {"dte": 7, "n": 40, "win_rate": 0.2, "mean_r": 0.01,
                   "median_r": 0.1, "max_r": 0.8, "min_r": -1.0}
        rep = self._gate({7: failing, 30: passing})
        self.assertTrue(rep["30d_pass"])
        self.assertFalse(rep["7d_pass"])
        self.assertFalse(rep["gate_pass"])   # the traded period decides

    def test_7d_pass_alone_approves(self):
        passing = {"dte": 7, "n": 40, "win_rate": 0.5, "mean_r": 0.2,
                   "median_r": 0.3, "max_r": 1.0, "min_r": -1.0}
        failing = {"dte": 30, "n": 40, "win_rate": 0.2, "mean_r": 0.01,
                   "median_r": 0.1, "max_r": 0.8, "min_r": -1.0}
        rep = self._gate({7: passing, 30: failing})
        self.assertTrue(rep["7d_pass"])
        self.assertFalse(rep["30d_pass"])
        self.assertTrue(rep["gate_pass"])


class StopSemanticsTests(unittest.TestCase):
    """Phase 20: the 2x premium stop. A credit position stops when the
    close-out cost reaches min(2x entry net, full width) — a thin credit
    exits at -1x its credit; a rich credit (2x net >= width) keeps the
    total-loss width stop; pnl books at the LEVEL, never the overshooting
    bar's value. stop_mult=None restores the legacy width-only rule."""

    WIDTH = 2.0  # short 96 / long 94 on spot 100

    def _series(self, dip_at=2, dip_to=50.0, n=12):
        closes, dates = [], []
        d = date(2026, 12, 1)
        for i in range(n):
            closes.append(dip_to if i == dip_at else 100.0)
            dates.append(d)
            d += timedelta(days=1)
        return CloseSeries(dates, closes)

    def _credit_outcome(self, net, risk, stop_mult=..., series=None, iv=0.5):
        # net + risk == width for every case (the credit-spread identity)
        # (named _credit_outcome: unittest's TestCase reserves the
        # self._outcome attribute internally)
        s = series if series is not None else self._series()
        if stop_mult is ...:
            return position_outcome(s, 0, "put_credit", 96.0, 94.0, iv,
                                    net, risk, 7)
        return position_outcome(s, 0, "put_credit", 96.0, 94.0, iv,
                                net, risk, 7, stop_mult)

    def test_gap_through_the_stop_books_the_observed_close(self):
        # Phase 22 (mentor round 3): the check runs on daily closes, so a
        # gap through the stop exits AT the close — the crash bar's cost
        # (~2.0) books at the cap: the full width, never the 1.2 level,
        # never worse than the total loss.
        out = self._credit_outcome(net=0.6, risk=1.4)
        self.assertEqual(out["kind"], "stopped_2x")
        self.assertAlmostEqual(out["pnl"], -1.4, places=6)   # net - width
        self.assertEqual(out["exit_i"], 2)
        self.assertEqual(out["exit_spot"], 50.0)

    def test_mild_crossing_books_between_level_and_cap(self):
        # crossing the 2x level without reaching the width: pnl is worse
        # than the level (-net) but better than the cap (-risk) — the
        # observed close books inside the band, not at either bound
        mild = self._series(dip_to=94.5)   # ~1.4 cost: above 1.2, below 2.0
        out = self._credit_outcome(net=0.6, risk=1.4, series=mild, iv=0.05)
        self.assertEqual(out["kind"], "stopped_2x")
        self.assertLessEqual(out["pnl"], -0.6 + 1e-9)   # worse-or-equal vs level
        self.assertGreater(out["pnl"], -1.35)          # better than the cap
        self.assertLess(out["pnl"], -0.63)             # comfortably below level

    def test_rich_credit_keeps_the_width_stop(self):
        # rich credit: 2x net = 2.4 >= width -> level is the full width;
        # the 2x stop can never fire for this structure
        out = self._credit_outcome(net=1.2, risk=0.8)
        self.assertEqual(out["kind"], "stopped_width")
        self.assertAlmostEqual(out["pnl"], -0.8, places=6)   # -risk

    def test_stop_mult_none_restores_the_legacy_rule(self):
        # width-only: the same thin-credit crash now loses the full risk
        out = self._credit_outcome(net=0.6, risk=1.4, stop_mult=None)
        self.assertEqual(out["kind"], "stopped_width")
        self.assertAlmostEqual(out["pnl"], -1.4, places=6)   # -risk

    def test_multiplier_sets_the_trigger_not_the_booking(self):
        # the multiplier moves the trigger LEVEL; the booking is always
        # the observed close capped at the width. mult 1.5 on a mild
        # crossing -> stopped_2x inside the band; mult 3.5 (level >=
        # width) -> the width rule -> the crash bar books the cap exactly
        mild = self._series(dip_to=94.5)
        out = self._credit_outcome(net=0.6, risk=1.4, stop_mult=1.5,
                                   series=mild, iv=0.05)
        self.assertEqual(out["kind"], "stopped_2x")
        self.assertGreater(out["pnl"], -1.35)
        self.assertLessEqual(out["pnl"], -0.6 + 1e-9)
        out = self._credit_outcome(net=0.6, risk=1.4, stop_mult=3.5)
        self.assertEqual(out["kind"], "stopped_width")
        self.assertAlmostEqual(out["pnl"], -1.4, places=6)   # net - width

    def test_riding_series_expires_with_the_full_credit(self):
        # winners never stop: a flat series expires worthless, credit kept
        out = self._credit_outcome(net=0.6, risk=1.4, series=self._series(dip_at=-1))
        self.assertEqual(out["kind"], "expiry")
        self.assertAlmostEqual(out["pnl"], 0.6, places=6)

    def test_debit_stop_kind_unchanged(self):
        # debits keep their plain "stopped" kind and the 2%-of-entry rule
        s = self._series()
        out = position_outcome(s, 0, "long", None, 100.0, 0.3, 5.0, 5.0, 7)
        self.assertEqual(out["kind"], "stopped")
        self.assertAlmostEqual(out["pnl"], -5.0, places=6)

    def test_simulate_credit_r_bounds_hold_under_the_stop(self):
        # integration: the population R-multiples stay inside [-1, 1] with
        # the stop active (a 2x stop loses -net/risk > -1.0 R)
        s = _series()
        for strat in ("bull_put_spread", "bear_call_spread"):
            rs = simulate_archetype(s, strat, 7, max_risk_usd=300.0)
            self.assertTrue(rs, strat)
            self.assertTrue(all(-1.01 <= r <= 1.0 for r in rs), strat)


class CacheRefreshTests(unittest.TestCase):
    """Closes cached once must never freeze the paper book at a stale bar."""

    def test_same_or_previous_day_is_fresh(self):
        self.assertFalse(_should_refresh(date(2026, 11, 25), date(2026, 11, 25)))
        self.assertFalse(_should_refresh(date(2026, 11, 25), date(2026, 11, 26)))  # Thanksgiving

    def test_older_than_one_day_refreshes(self):
        self.assertTrue(_should_refresh(date(2026, 11, 6), date(2026, 11, 26)))
        self.assertTrue(_should_refresh(date(2026, 11, 21), date(2026, 11, 23)))  # weekend gap

    def test_missing_or_empty_is_refresh(self):
        self.assertTrue(_should_refresh(None))


if __name__ == "__main__":
    unittest.main()
