"""Tests for the Massive tool wrappers (swarm.tools.massive_tools).

The shared client is lazy, so importing this module needs no key; tests
patch the module-level client with a MagicMock and assert argument
forwarding and the point-in-time date logic. No network."""
import unittest
from unittest import mock
from unittest.mock import MagicMock

import swarm.tools.massive_tools as mt


def _exp_rows():
    return [{
        "underlying_ticker": "MU", "date": "2026-12-01",
        "underlying_price": 601.25, "call_wall": 640, "put_wall": 595,
        "gamma_flip": 598.5, "gamma_exposure": 1.2e9,
        "put_call_ratio": 0.9, "open_interest_calls": 1000,
        "open_interest_puts": 900,
    }]


def _greeks_rows():
    out = []
    for k, iv in ((595, 0.97), (590, 0.99), (600, 0.93), (605, 0.91)):
        out.append({"ticker": f"O:MU261211P{k:08d}", "strike_price": float(k),
                    "contract_type": "put", "implied_volatility": iv,
                    "delta": -0.2, "open_interest": 5000, "volume": 1200,
                    "date": "2026-12-01", "expiration_date": "2026-12-04",
                    "underlying_price": 601.25})
    # a stale-date row that must be filtered out
    out.append({"ticker": "O:MU261204P00595000", "strike_price": 595.0,
                "contract_type": "put", "implied_volatility": 0.9,
                "delta": -0.2, "open_interest": 1, "volume": 1,
                "date": "2026-11-20", "expiration_date": "2026-12-04",
                "underlying_price": 601.25})
    return out


def _oi_rows():
    return [
        {"ticker": "O:MU261204P00590000", "strike_price": 590.0,
         "contract_type": "put", "open_interest": 8000,
         "date": "2026-12-01", "expiration_date": "2026-12-04"},
        {"ticker": "O:MU261211P00590000", "strike_price": 590.0,
         "contract_type": "put", "open_interest": 300,
         "date": "2026-12-01", "expiration_date": "2026-12-11"},
    ]


class MassiveToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = MagicMock()
        patcher = mock.patch.object(mt, "_client", self.client)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _args(self) -> tuple[str, dict]:
        name, args = self.client.get.call_args[0]
        return name, args

    def test_module_import_spawns_no_client(self) -> None:
        import importlib
        saved = mt._client
        try:
            mt._client = None
            importlib.reload(mt)
            self.assertIsNone(mt._client)
        finally:
            mt._client = saved

    def test_wall_map_passes_date(self) -> None:
        self.client.get.return_value = {"results": _exp_rows()}
        out = mt.get_wall_map.func("MU", date_param="2026-12-01")
        name, args = self._args()
        self.assertEqual(name, "/options/v1/analytics/underlying")
        self.assertEqual(args["underlying_ticker"], "MU")
        self.assertEqual(args["date"], "2026-12-01")
        self.assertIn("gamma_flip", out)
        self.assertIn("598.5", out)

    def test_wall_map_blank_date_uses_latest(self) -> None:
        self.client.get.return_value = {"results": _exp_rows()}
        mt.get_wall_map.func("MU")
        _, args = self._args()
        self.assertNotIn("date", args)
        self.assertEqual(args["sort"], "date.desc")

    def test_iv_snapshot_filters_date_and_expiry(self) -> None:
        # rows carry a 2026-12-04 expiry; nearest expiry from 2026-12-01 +3
        # calendar days is Fri 2026-12-04, so all same-date rows survive
        self.client.get.return_value = {"results": _greeks_rows()}
        out = mt.get_iv_snapshot.func("MU", date_param="2026-12-01")
        _, args = self._args()
        self.assertEqual(args["underlying_ticker"], "MU")
        self.assertEqual(args["date"], "2026-12-01")
        self.assertNotIn("2026-11-20", out)  # stale-date row dropped

    def test_iv_snapshot_blank_date_takes_latest_row_date(self) -> None:
        self.client.get.return_value = {"results": _greeks_rows()}
        mt.get_iv_snapshot.func("MU")
        _, args = self._args()
        self.assertEqual(args["sort"], "date.desc")
        self.assertNotIn("date", args)

    def test_iv_snapshot_atm_window(self) -> None:
        self.client.get.return_value = {"results": _greeks_rows()}
        out = mt.get_iv_snapshot.func("MU", date_param="2026-12-01")
        # strikes 600/595 are nearest the money (601.25) and must appear
        self.assertIn("600.0", out)
        self.assertIn("595.0", out)

    def test_open_interest_passes_root_and_filters_expiry(self) -> None:
        self.client.get.return_value = {"results": _oi_rows()}
        out = mt.get_open_interest.func("MU", expiry="2026-12-04",
                                        date_param="2026-12-01")
        name, args = self._args()
        self.assertEqual(name, "/options/v1/open-interest")
        self.assertEqual(args["root"], "MU")
        self.assertEqual(args["date"], "2026-12-01")
        self.assertIn("8000", out)          # Dec-04 expiry row kept
        self.assertNotIn("300", out)        # Dec-11 expiry row filtered

    def test_open_interest_empty_returns_note(self) -> None:
        self.client.get.return_value = {"results": []}
        out = mt.get_open_interest.func("MU")
        self.assertIn("no open-interest rows", out)


if __name__ == "__main__":
    unittest.main()
