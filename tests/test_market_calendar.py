"""Tests for the market-calendar guard (swarm.market_calendar). Pure —
the network fetch is patched, only the date logic runs."""
import unittest
from datetime import date
from unittest import mock

from swarm import market_calendar as mc

HOLIDAYS = [
    {"date": "2026-12-24", "exchange": "NYSE", "name": "Christmas",
     "status": "closed"},
    {"date": "2026-12-24", "exchange": "NASDAQ", "name": "Christmas",
     "status": "closed"},
    {"date": "2026-12-24", "exchange": "OTC", "name": "Christmas",
     "status": "closed"},
    {"close": "2026-12-24T18:00:00.000Z", "date": "2026-11-27",
     "exchange": "NYSE", "name": "Day after Thanksgiving",
     "open": "2026-11-27T14:30:00.000Z", "status": "early-close"},
]


class ClosedDatesTests(unittest.TestCase):
    def test_parsing_takes_closed_only_for_exchange(self) -> None:
        closed = mc.closed_dates("NYSE", holidays=HOLIDAYS)
        self.assertEqual(closed, {date(2026, 12, 24)})

    def test_early_close_is_not_closed(self) -> None:
        closed = mc.closed_dates("NYSE", holidays=HOLIDAYS)
        self.assertNotIn(date(2026, 11, 27), closed)  # half-day tape exists

    def test_malformed_rows_skipped(self) -> None:
        closed = mc.closed_dates("NYSE", holidays=[
            {"date": "not-a-date", "exchange": "NYSE", "status": "closed"},
            {"exchange": "NYSE", "status": "closed"},  # no date
        ])
        self.assertEqual(closed, set())

    def test_network_fetch_is_patchable(self) -> None:
        with mock.patch.object(mc, "_holidays", return_value=HOLIDAYS):
            self.assertIn(date(2026, 12, 24), mc.closed_dates())


class IsTradingDayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.closed = {date(2026, 12, 24)}  # Thu Dec 24, Christmas

    def test_weekend_is_not_a_trading_day(self) -> None:
        self.assertFalse(mc.is_trading_day(date(2026, 12, 26), self.closed))

    def test_market_holiday_is_not_a_trading_day(self) -> None:
        self.assertFalse(mc.is_trading_day(date(2026, 12, 24), self.closed))

    def test_early_close_is_a_trading_day(self) -> None:
        self.assertTrue(mc.is_trading_day(date(2026, 11, 27), set()))

    def test_ordinary_weekday_is_a_trading_day(self) -> None:
        self.assertTrue(mc.is_trading_day(date(2026, 12, 2), self.closed))


if __name__ == "__main__":
    unittest.main()
