"""Real EOD IV as the gate/fill pricing basis (Phases 16 -> 19) — network
fully mocked.

Phase 19 flips the default: run_gate builds a strike-aware lookup unless
GATE_REAL_IV="0" (the proxy escape hatch — pinned byte-identical here),
the ladder is 3-rung (strike_real -> atm_real -> proxy_fallback), the
lookup signature carries the anchor strike (strikes are picked BEFORE the
IV), and fill_approved wires entry_iv_for. These tests pin the ladder,
the strike-forwarding reorder, the 3-key iv_source tally, the coverage
warning, the env-default build, and real_iv's pure reduction of canned
Massive analytics rows.

Phase 16 note: the 2-key iv_source pins ("real"/"proxy_fallback") were
deliberately superseded — like test_paper.py in Phase 7, this file's
older pins move with the behavior they pinned.
"""
import json
import math
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from swarm.backtest import real_iv
from swarm.backtest.gate import (
    CloseSeries,
    evaluate,
    gate_spec,
    run_gate,
    simulate_archetype,
)


def _series(n=600, drift=0.001):
    """Same synthetic shape as tests/test_gate.py's _series (kept local so
    this file never imports another test module)."""
    closes, dates = [], []
    p = 100.0
    d = date(2024, 1, 1)
    for i in range(n):
        closes.append(p)
        dates.append(d)
        p *= 1 + drift + 0.05 * math.sin(i / 9.0)
        d += timedelta(days=1)
    return CloseSeries(dates, closes)


def _row(day, strike, iv, underlying=100.0, expiry="2026-12-04"):
    return {"date": day, "expiration_date": expiry, "contract_type": "put",
            "strike_price": strike, "implied_volatility": iv,
            "underlying_price": underlying}


DEC04_ROWS = [
    _row("2026-11-25", 90.0, 0.50),
    _row("2026-11-25", 98.0, 0.60),
    _row("2026-11-25", 99.0, None),   # nearest the money but unusable: skipped
    _row("2026-11-25", 103.0, 0.70),
    _row("2026-11-26", 102.0, 0.65, underlying=104.0),
    _row("2026-11-26", 105.0, 0.75, underlying=104.0),
]


def _mock_client(rows_by_expiry):
    cli = mock.MagicMock()

    def fake_get(path, params):
        assert path == "/options/v1/analytics"
        return {"results": rows_by_expiry.get(params["expiration_date"], [])}

    cli.get.side_effect = fake_get
    return cli


class BuildIVMapTests(unittest.TestCase):
    # both days' next 7+ Friday is 2026-12-04; +30 days lands on 2026-12-25
    DAYS = [date(2026, 11, 22), date(2026, 11, 25)]

    def test_reduce_day_keeps_atm_and_band_strikes(self):
        cli = _mock_client({"2026-12-04": DEC04_ROWS})
        with mock.patch.object(real_iv, "PolygonClient", return_value=cli):
            m = real_iv.build_iv_map("MU", self.DAYS, dte_list=(7,))
        e = m[("2026-11-25", "2026-12-04")]
        # 11-25 (spot 100): strike 98 nearest among usable rows -> ATM
        self.assertEqual(e["atm"], 0.60)
        # Phase 19: the band's rows are kept keyed by strike, not collapsed
        self.assertEqual(e["strikes"], {90.0: 0.50, 98.0: 0.60, 103.0: 0.70})
        # 11-26 (spot 104): strike 105 is nearest -> ATM; band [93.6, 114.4]
        e2 = m[("2026-11-26", "2026-12-04")]
        self.assertEqual(e2["atm"], 0.75)
        self.assertEqual(e2["strikes"], {102.0: 0.65, 105.0: 0.75})
        # 11-22 had no rows: nothing stored, never an error
        self.assertNotIn(("2026-11-22", "2026-12-04"), m)

    def test_band_drops_rows_outside_the_geometry_range(self):
        far = [_row("2026-11-25", 89.0, 0.40),
               _row("2026-11-25", 100.0, 0.55),
               _row("2026-11-25", 130.0, 0.95)]
        cli = _mock_client({"2026-12-04": far,
                            "2026-12-25": [_row("2026-11-25", 130.0, 0.95)]})
        with mock.patch.object(real_iv, "PolygonClient", return_value=cli):
            m = real_iv.build_iv_map("MU", self.DAYS, dte_list=(7, 30))
        e = m[("2026-11-25", "2026-12-04")]
        # 89 (< 0.90x100) and 130 (> 1.10x100): the gate never trades there,
        # so they are not kept as anchors ...
        self.assertEqual(e["strikes"], {100.0: 0.55})
        # ... but the ATM level still comes from ALL usable rows
        self.assertEqual(e["atm"], 0.55)
        # a day whose ONLY row sits far outside the band: ATM still answers
        self.assertEqual(m[("2026-11-25", "2026-12-25")],
                         {"atm": 0.95, "strikes": {}})

    def test_one_call_per_distinct_expiry(self):
        cli = _mock_client({"2026-12-04": DEC04_ROWS})
        with mock.patch.object(real_iv, "PolygonClient", return_value=cli):
            real_iv.build_iv_map("MU", self.DAYS, dte_list=(7,))
        # both days share expiry 2026-12-04 -> exactly one batched call
        self.assertEqual(cli.get.call_count, 1)
        path, params = cli.get.call_args[0]
        self.assertEqual(params["underlying_ticker"], "MU")
        self.assertEqual(params["expiration_date"], "2026-12-04")
        self.assertEqual(params["contract_type"], "put")
        self.assertEqual(params["date.gte"], "2026-11-22")
        self.assertEqual(params["date.lte"], "2026-11-25")
        self.assertEqual(params["limit"], 50000)
        self.assertEqual(params["sort"], "date.asc")

    def test_each_dte_adds_its_own_expiry_calls(self):
        cli = _mock_client({"2026-12-04": DEC04_ROWS, "2026-12-25": []})
        with mock.patch.object(real_iv, "PolygonClient", return_value=cli):
            m = real_iv.build_iv_map("MU", self.DAYS, dte_list=(7, 30))
        expiries = {c[0][1]["expiration_date"] for c in cli.get.call_args_list}
        self.assertEqual(expiries, {"2026-12-04", "2026-12-25"})
        # an expiry with no rows is skipped silently: no keys, no crash
        self.assertNotIn(("2026-11-25", "2026-12-25"), m)

    def test_empty_days_build_empty_map(self):
        self.assertEqual(real_iv.build_iv_map("MU", []), {})


class LookupTests(unittest.TestCase):
    def _look(self, rows=None):
        cli = _mock_client({"2026-12-04": rows if rows is not None else DEC04_ROWS})
        with mock.patch.object(real_iv, "PolygonClient", return_value=cli):
            return real_iv.iv_lookup_for("MU", [date(2026, 11, 25)], dte_list=(7,))

    def test_strike_real_within_grid_tolerance(self):
        look = self._look()
        # MU @ 90: strike_step 1.0 (sub-$200) -> +/-2.0 tolerance; row at 90
        self.assertEqual(look(date(2026, 11, 25), 7, 90.0), (0.50, "strike_real"))
        # anchor 99.5: nearest row 98 is 1.5 away -> within tolerance
        self.assertEqual(look(date(2026, 11, 25), 7, 99.5), (0.60, "strike_real"))

    def test_atm_real_beyond_grid_tolerance(self):
        look = self._look()
        # anchor 107: nearest row 103 is 4 away (tolerance +/-2) -> ATM rung
        self.assertEqual(look(date(2026, 11, 25), 7, 107.0), (0.60, "atm_real"))

    def test_tolerance_scales_with_price_level(self):
        rows = [_row("2026-11-25", 503.0, 0.44, underlying=520.0),
                _row("2026-11-25", 560.0, 0.41, underlying=520.0)]
        look = self._look(rows=rows)
        # anchor 507: strike_step at 507 is 5.0 (>= $500) -> +/-10; row 503 anchors
        self.assertEqual(look(date(2026, 11, 25), 7, 507.0), (0.44, "strike_real"))
        # anchor 530: nearest row 503 is 27 away -> beyond +/-10 -> ATM rung
        self.assertEqual(look(date(2026, 11, 25), 7, 530.0), (0.44, "atm_real"))

    def test_total_misses_return_none(self):
        look = self._look()
        self.assertIsNone(look(date(2026, 11, 25), 30, 90.0))  # expiry 12-25: no rows
        self.assertIsNone(look(date(2026, 11, 22), 7, 90.0))   # day had no row
        self.assertIsNone(look(date(2026, 1, 5), 7, 90.0))     # outside coverage

    def test_none_strike_falls_to_the_atm_rung(self):
        look = self._look()
        self.assertEqual(look(date(2026, 11, 25), 7, None), (0.60, "atm_real"))


class GateThreadingTests(unittest.TestCase):
    def test_fixed_iv_changes_results(self):
        s = _series()
        base = simulate_archetype(s, "bull_put_spread", 7)
        alt = simulate_archetype(s, "bull_put_spread", 7,
                                iv_lookup=lambda d, dt, k: (0.9, "strike_real"))
        self.assertNotEqual(alt, base)
        self.assertTrue(all(math.isfinite(r) for r in alt))

    def test_none_lookup_is_the_proxy_path(self):
        s = _series()
        base = simulate_archetype(s, "bull_put_spread", 7)
        self.assertEqual(
            simulate_archetype(s, "bull_put_spread", 7, iv_lookup=None), base)
        self.assertEqual(
            simulate_archetype(s, "bull_put_spread", 7,
                               iv_lookup=lambda d, dt, k: None), base)

    def test_evaluate_none_lookup_equals_default(self):
        s = _series()
        self.assertEqual(
            evaluate(s, "bull_put_spread", 7, iv_lookup=lambda d, dt, k: None),
            evaluate(s, "bull_put_spread", 7))

    def test_lookup_sees_day_dte_and_anchor_strike(self):
        # Phase 19 reorder: strikes are picked BEFORE the IV lookup, and the
        # lookup receives the traded short strike as its anchor
        s = _series(60)
        seen = []

        def look(day, dte, strike):
            seen.append((day, dte, strike))
            return None

        simulate_archetype(s, "bull_put_spread", 7, iv_lookup=look)
        self.assertIn((s.dates[20], 7, s.closes[20] * 0.96), seen)
        self.assertTrue(all(dt == 7 for _, dt, _ in seen))
        idx = {d: i for i, d in enumerate(s.dates)}
        self.assertTrue(all(abs(k - s.closes[idx[d]] * 0.96) < 1e-9
                            for d, _, k in seen))

    def test_long_strategy_anchors_at_spot(self):
        # longs have no short leg: the anchor is the long strike = spot
        s = _series(60)
        seen = []

        def look(day, dte, strike):
            seen.append((day, strike))
            return None

        simulate_archetype(s, "long_call", 7, iv_lookup=look)
        idx = {d: i for i, d in enumerate(s.dates)}
        self.assertTrue(all(abs(k - s.closes[idx[d]]) < 1e-9 for d, k in seen))

    def test_mixed_lookup_counts_sources(self):
        s = _series()
        counts = {}

        def look(day, dte, strike):
            return (0.9, "strike_real") if day.day % 2 == 0 else None

        rs = simulate_archetype(s, "bull_put_spread", 7,
                                iv_lookup=look, iv_counts=counts)
        self.assertGreater(counts.get("strike_real", 0), 0)
        self.assertGreater(counts.get("proxy_fallback", 0), 0)
        # only surviving (priced) entries are tallied
        self.assertEqual(counts["strike_real"] + counts["proxy_fallback"], len(rs))

    def test_atm_rung_tallied_alone(self):
        s = _series()
        counts = {}
        rs = simulate_archetype(s, "bull_put_spread", 7,
                                iv_lookup=lambda d, dt, k: (0.7, "atm_real"),
                                iv_counts=counts)
        self.assertEqual(counts.get("atm_real"), len(rs))
        self.assertEqual(counts.get("strike_real", 0), 0)
        self.assertEqual(counts.get("proxy_fallback", 0), 0)


class RunGateIVSourceTests(unittest.TestCase):
    def _gate(self, look):
        s = _series()
        with mock.patch.dict(os.environ, {"GATE_REAL_IV": "0"}), \
                mock.patch("swarm.backtest.gate.UWMCPClient"), \
                mock.patch.object(CloseSeries, "from_uw", return_value=s):
            return run_gate("MU", "bull_put_spread", iv_lookup=look)

    def test_report_carries_3_key_iv_source_when_lookup_given(self):
        rep = self._gate(
            lambda d, dt, k: (0.9, "strike_real") if d.day % 2 == 0 else None)
        self.assertEqual(set(rep["iv_source"]), set(real_iv.IV_SOURCE_KEYS))
        tallied = sum(rep["iv_source"].values())
        # aggregated across all four profile simulations
        self.assertEqual(tallied, sum(p["n"] for p in rep["profiles"].values()))
        self.assertGreater(rep["iv_source"]["strike_real"], 0)
        self.assertGreater(rep["iv_source"]["proxy_fallback"], 0)
        # Phase 18: approval follows the traded period, not the 30d leg
        self.assertEqual(rep["gate_pass"], rep["7d_pass"])

    def test_env_zero_keeps_the_proxy_escape_hatch(self):
        # GATE_REAL_IV="0" without a lookup: no iv_source, no warning — the
        # pre-Phase-19 proxy default, byte-identical (pinned)
        rep = self._gate(None)
        self.assertNotIn("iv_source", rep)
        self.assertNotIn("coverage_warning", rep)

    def test_coverage_warning_when_fallback_share_high(self):
        rep = self._gate(lambda d, dt, k: (0.8, "atm_real"))
        self.assertIn("coverage_warning", rep)
        self.assertIn("atm_real", rep["coverage_warning"])

    def test_no_coverage_warning_when_strike_anchored(self):
        rep = self._gate(lambda d, dt, k: (0.8, "strike_real"))
        self.assertNotIn("coverage_warning", rep)


class GateRealIVDefaultTests(unittest.TestCase):
    """Phase 19: real IV is the DEFAULT — run_gate builds the strike-aware
    lookup itself unless GATE_REAL_IV="0" (the escape hatch pinned above)."""

    def _run(self, strategy="bull_put_spread", fake=None):
        s = _series()
        fake = fake or (lambda d, dt, k: (0.8, "strike_real"))
        with mock.patch.dict(os.environ, {"GATE_REAL_IV": "1"}), \
                mock.patch("swarm.backtest.gate.UWMCPClient"), \
                mock.patch.object(CloseSeries, "from_uw", return_value=s), \
                mock.patch("swarm.backtest.real_iv.iv_lookup_for",
                           return_value=fake) as build:
            rep = run_gate("MU", strategy)
        return rep, build, s

    def test_default_builds_strike_aware_lookup(self):
        rep, build, s = self._run()
        self.assertTrue(build.called)
        args, kwargs = build.call_args
        self.assertEqual(args[0], "MU")
        self.assertEqual(args[1], s.dates)          # ALL series days
        self.assertEqual(kwargs["dte_list"], (7, 30))
        self.assertEqual(kwargs["contract_type"], "put")
        self.assertIn("iv_source", rep)
        self.assertEqual(rep["iv_source"]["strike_real"],
                         sum(p["n"] for p in rep["profiles"].values()))

    def test_call_structures_pull_call_rows(self):
        rep, build, s = self._run(strategy="bear_call_spread")
        self.assertEqual(build.call_args.kwargs["contract_type"], "call")
        self.assertIn("iv_source", rep)


class GateSpecSuffixTests(unittest.TestCase):
    """audit_suffix writes <id>_realiv.json side by side; the default
    suffix "" writes today's exact filename. Runs inside a tmp cwd so no
    real audit under data/backtests/ is ever touched."""

    CANNED = {
        "ticker": "MU", "strategy": "bull_put_spread", "profiles": {},
        "7d_pass": True, "30d_pass": True, "gate_pass": True,
        "7d_recent_pass": True, "30d_recent_pass": True,
    }
    SPEC = {"underlying": "MU", "strategy": "bull_put_spread",
            "trade_id": "2099-01-01_TEST", "max_risk_usd": 300}

    def test_suffix_writes_side_by_side_without_touching_default(self):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with mock.patch("swarm.backtest.gate.run_gate",
                                return_value=dict(self.CANNED)):
                    gate_spec(dict(self.SPEC), None,
                              iv_lookup=lambda d, dt, k: (0.4, "strike_real"),
                              audit_suffix="_realiv")
                    gate_spec(dict(self.SPEC), None)  # default suffix ""
                out = Path(tmp) / "data" / "backtests"
                realiv = json.loads(
                    (out / "2099-01-01_TEST_realiv.json").read_text())
                default = json.loads(
                    (out / "2099-01-01_TEST.json").read_text())
            finally:
                os.chdir(cwd)
        # side-by-side: both files exist, each carrying its own report
        self.assertEqual(realiv["trade_id"], "2099-01-01_TEST")
        self.assertEqual(default["trade_id"], "2099-01-01_TEST")
        self.assertEqual(realiv["ticker"], default["ticker"])


if __name__ == "__main__":
    unittest.main()
