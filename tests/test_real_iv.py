"""Real EOD IV as an opt-in gate mode (Phase 16) — network fully mocked.

The proxy default is frozen by the UNMODIFIED existing suite (the None
path is byte-identical); these tests pin only the opt-in behavior:
iv_lookup threading, per-entry fallback, iv_source counting, the
side-by-side audit_suffix write, and real_iv's pure reduction of canned
Massive analytics rows.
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

    def test_atm_row_nearest_underlying_chosen(self):
        cli = _mock_client({"2026-12-04": DEC04_ROWS})
        with mock.patch.object(real_iv, "PolygonClient", return_value=cli):
            m = real_iv.build_iv_map("MU", self.DAYS, dte_list=(7,))
        # 11-25 (spot 100): strike 98 is nearest among usable rows
        self.assertEqual(m[("2026-11-25", "2026-12-04")], 0.60)
        # 11-26 (spot 104): strike 105 is 1 away, 102 is 2 away
        self.assertEqual(m[("2026-11-26", "2026-12-04")], 0.75)
        # 11-22 had no rows: nothing stored, never an error
        self.assertNotIn(("2026-11-22", "2026-12-04"), m)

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
    def test_hit_and_miss(self):
        cli = _mock_client({"2026-12-04": DEC04_ROWS})
        with mock.patch.object(real_iv, "PolygonClient", return_value=cli):
            look = real_iv.iv_lookup_for("MU", [date(2026, 11, 25)], dte_list=(7,))
        self.assertEqual(look(date(2026, 11, 25), 7), 0.60)  # (day, expiry) hit
        self.assertIsNone(look(date(2026, 11, 25), 30))      # expiry 12-25: no rows
        self.assertIsNone(look(date(2026, 11, 22), 7))      # day had no row
        self.assertIsNone(look(date(2026, 1, 5), 7))        # outside coverage


class GateThreadingTests(unittest.TestCase):
    def test_fixed_iv_changes_results(self):
        s = _series()
        base = simulate_archetype(s, "bull_put_spread", 7)
        alt = simulate_archetype(s, "bull_put_spread", 7,
                                 iv_lookup=lambda d, dt: 0.9)
        self.assertNotEqual(alt, base)
        self.assertTrue(all(math.isfinite(r) for r in alt))

    def test_none_lookup_is_the_proxy_path(self):
        s = _series()
        base = simulate_archetype(s, "bull_put_spread", 7)
        self.assertEqual(
            simulate_archetype(s, "bull_put_spread", 7, iv_lookup=None), base)
        self.assertEqual(
            simulate_archetype(s, "bull_put_spread", 7,
                               iv_lookup=lambda d, dt: None), base)

    def test_evaluate_none_lookup_equals_default(self):
        s = _series()
        self.assertEqual(
            evaluate(s, "bull_put_spread", 7, iv_lookup=lambda d, dt: None),
            evaluate(s, "bull_put_spread", 7))

    def test_lookup_sees_entry_day_and_dte(self):
        s = _series(60)
        seen = []

        def look(day, dte):
            seen.append((day, dte))
            return None

        simulate_archetype(s, "bull_put_spread", 7, iv_lookup=look)
        self.assertIn((s.dates[20], 7), seen)
        self.assertTrue(all(dt == 7 for _, dt in seen))

    def test_mixed_lookup_counts_sources(self):
        s = _series()
        counts = {}

        def look(day, dte):
            return 0.9 if day.day % 2 == 0 else None

        rs = simulate_archetype(s, "bull_put_spread", 7,
                                iv_lookup=look, iv_counts=counts)
        self.assertGreater(counts.get("real", 0), 0)
        self.assertGreater(counts.get("proxy_fallback", 0), 0)
        # only surviving (priced) entries are tallied
        self.assertEqual(counts["real"] + counts["proxy_fallback"], len(rs))


class RunGateIVSourceTests(unittest.TestCase):
    def _gate(self, look):
        s = _series()
        with mock.patch("swarm.backtest.gate.UWMCPClient"), \
                mock.patch.object(CloseSeries, "from_uw", return_value=s):
            return run_gate("MU", "bull_put_spread", iv_lookup=look)

    def test_report_carries_iv_source_when_lookup_given(self):
        rep = self._gate(lambda d, dt: 0.9 if d.day % 2 == 0 else None)
        self.assertIn("iv_source", rep)
        tallied = rep["iv_source"]["real"] + rep["iv_source"]["proxy_fallback"]
        # aggregated across all four profile simulations
        self.assertEqual(tallied, sum(p["n"] for p in rep["profiles"].values()))
        self.assertGreater(rep["iv_source"]["real"], 0)
        self.assertGreater(rep["iv_source"]["proxy_fallback"], 0)

    def test_report_has_no_iv_source_by_default(self):
        self.assertNotIn("iv_source", self._gate(None))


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
                              iv_lookup=lambda d, dt: 0.4, audit_suffix="_realiv")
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
