"""Tests for the IB bridge (swarm.execute.ib_adapter). No network: the
ib_insync connection is mocked; only gate logic, safety guards, and
combo construction run for real."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock

from swarm.execute import ib_adapter as ib


class GateTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _order(self, name, underlying, entry_date, status="closed"):
        (self.dir / f"{name}.json").write_text(json.dumps({
            "trade_id": name, "underlying": underlying,
            "entry_date": entry_date, "status": status}))

    def test_gate_defaults_to_zero(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            state = ib.activation_state(self.dir)  # empty orders dir
        self.assertEqual(state["closed_trades"], 0)
        self.assertFalse(state["env_flag"])
        self.assertFalse(state["ready"])

    def test_gate_needs_both_positions_and_env(self) -> None:
        for i in range(29):  # 29 distinct (entry_date, underlying)
            self._order(f"r{i:02d}", "T", f"2026-01-{i + 1:02d}")
        with mock.patch.dict("os.environ", {"IB_TRANSMIT": "1"}):
            self.assertFalse(ib.activation_state(self.dir)["ready"])  # 29 < 30
        self._order("r29", "T", "2026-01-30")
        with mock.patch.dict("os.environ", {"IB_TRANSMIT": "1"}):
            self.assertTrue(ib.activation_state(self.dir)["ready"])   # 30
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertFalse(ib.activation_state(self.dir)["ready"])  # flag off

    def test_gate_counts_positions_once_not_records(self) -> None:
        # Phase 23 (mentor round 3): summary.json's raw record count
        # triple-counted the MU position; the gate dedupes by
        # (entry_date, underlying) — the repo's position-once convention.
        # The three MU records share the Nov 25 entry (the backdated
        # fills were re-executed at the 11-25 close, Phase 8).
        self._order("2026-11-03_MU", "MU", "2026-11-25")   # backdated dup
        self._order("2026-11-06_MU", "MU", "2026-11-25")   # backdated dup
        self._order("2026-11-25_MU", "MU", "2026-11-25")   # the position
        self._order("2026-11-25_SMTC", "SMTC", "2026-11-25")
        (self.dir / "dryrun_X.json").write_text(json.dumps(
            {"trade_id": "dryrun_X", "transmitted": False}))  # foreign file
        self._order("open_X", "X", "2026-12-01", status="open")
        with mock.patch.dict("os.environ", {}, clear=True):
            state = ib.activation_state(self.dir)
        self.assertEqual(state["closed_trades"], 2)   # MU once + SMTC
        self.assertFalse(state["ready"])

    def test_execute_real_raises_until_gate_met(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ib.IBActivationGateError):
                ib.execute_real(None)


class SafetyTests(unittest.TestCase):
    def test_connect_refuses_non_paper_account(self) -> None:
        fake_ib = MagicMock()
        fake_ib.managedAccounts.return_value = ["U1234567"]  # live account
        with mock.patch("ib_insync.IB", return_value=fake_ib):
            with self.assertRaises(RuntimeError) as cm:
                ib._connect()
            self.assertIn("PAPER-ONLY", str(cm.exception))
        fake_ib.disconnect.assert_called_once()

    def test_connect_accepts_du_paper_account(self) -> None:
        fake_ib = MagicMock()
        fake_ib.managedAccounts.return_value = ["DUR235755"]
        with mock.patch("ib_insync.IB", return_value=fake_ib):
            connected = ib._connect()
        self.assertIs(connected, fake_ib)


class ComboTests(unittest.TestCase):
    def test_legs_are_the_debit_mirror_for_a_sell_order(self) -> None:
        # TWS combo convention (mentor-corrected Dec 8): a SELL order
        # applies on top of the leg actions. For the order to net to
        # SELL-short / BUY-long (the credit spread), the legs must be
        # the debit mirror: BUY the higher strike, SELL the lower.
        class Leg:
            def __init__(self, **kw):
                self.__dict__.update(kw)
        with mock.patch("ib_insync.ComboLeg", Leg):
            legs = ib.build_combo_legs(111, 222)  # 111=short(595), 222=long(590)
        self.assertEqual(legs[0].action, "BUY")   # order SELL x BUY 595 -> sell 595
        self.assertEqual(legs[0].conId, 111)
        self.assertEqual(legs[1].action, "SELL")  # order SELL x SELL 590 -> buy 590
        self.assertEqual(legs[1].conId, 222)
        self.assertEqual(legs[0].ratio, 1)


class DryRunTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
    def test_dry_run_builds_and_reports_without_transmission(self) -> None:
        fake_ib = MagicMock()
        fake_ib.managedAccounts.return_value = ["DUR235755"]

        def qualify(*contracts):
            for i, c in enumerate(contracts):
                c.conId = 1000 + i
            return list(contracts)
        fake_ib.qualifyContracts.side_effect = qualify
        fake_ib.whatIfOrder.return_value.initMarginChange = "206.00"

        out = self.dir / "dryrun.json"
        with mock.patch("ib_insync.IB", return_value=fake_ib):
            report = ib.dry_run_listed("2026-11-25_MU", 2.30, report_path=out)
        self.assertIn("595/590P", report["structure"])
        self.assertEqual(report["conids"], [1000, 1001])
        self.assertFalse(report["transmitted"])
        self.assertEqual(report["ib_init_margin_change"], 206.0)
        self.assertIsNone(report["ib_whatif_error"])  # mocked happy path
        self.assertIn("expected_margin_note", report)
        self.assertTrue(out.exists())  # evidence file persisted
        # whatIf, never placeOrder
        fake_ib.whatIfOrder.assert_called_once()
        fake_ib.placeOrder.assert_not_called()
        fake_ib.disconnect.assert_called()

    def test_dry_run_rejects_unknown_structure(self) -> None:
        with self.assertRaises(ValueError):
            ib.dry_run_listed("2026-01-01_NOPE", 1.0)


if __name__ == "__main__":
    unittest.main()
