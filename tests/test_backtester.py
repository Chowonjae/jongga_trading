from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from app.backtester import SignalBacktester
from app.market_data import InMemoryMarketDataProvider
from app.models import Candle, Signal, SkipReason


class FakeSignalLoader:
    def __init__(self, grouped):
        self.grouped = grouped

    def load_signals(self, start_date, end_date):
        return {
            day: rows
            for day, rows in self.grouped.items()
            if start_date <= day <= end_date
        }


class BacktesterTest(unittest.TestCase):
    def test_core_buy_sell_flow(self) -> None:
        grouped = {
            date(2026, 1, 15): [
                Signal(
                    signal_date=date(2026, 1, 15),
                    stock_code="111111",
                    stock_name="Alpha",
                    target_price=Decimal("130"),
                    stop_price=Decimal("90"),
                ),
                Signal(
                    signal_date=date(2026, 1, 15),
                    stock_code="222222",
                    stock_name="Beta",
                    target_price=Decimal("70"),
                    stop_price=Decimal("45"),
                ),
            ]
        }

        market = InMemoryMarketDataProvider(
            {
                "111111": [
                    Candle(date=date(2026, 1, 15), open=Decimal("95"), close=Decimal("100")),
                    Candle(date=date(2026, 1, 16), open=Decimal("110"), close=Decimal("109")),
                ],
                "222222": [
                    Candle(date=date(2026, 1, 15), open=Decimal("48"), close=Decimal("50")),
                    Candle(date=date(2026, 1, 16), open=Decimal("40"), close=Decimal("41")),
                ],
            }
        )

        result = SignalBacktester(FakeSignalLoader(grouped), market).run(
            start_date=date(2026, 1, 15),
            end_date=date(2026, 1, 15),
            initial_capital=Decimal("1000"),
            lookahead_days=10,
        )

        self.assertEqual(result.completed_trade_count, 2)
        self.assertEqual(result.win_count, 1)
        self.assertEqual(result.open_position_count, 0)
        self.assertEqual(result.final_capital, Decimal("950"))
        self.assertEqual(result.total_profit, Decimal("-50"))

        # Buy + sell for each symbol.
        self.assertEqual(len(result.ledger_entries), 4)

    def test_skip_reasons(self) -> None:
        grouped = {
            date(2026, 1, 15): [
                Signal(
                    signal_date=date(2026, 1, 15),
                    stock_code="333333",
                    stock_name="Gamma",
                    target_price=Decimal("20"),
                    stop_price=Decimal("10"),
                ),
                Signal(
                    signal_date=date(2026, 1, 15),
                    stock_code="444444",
                    stock_name="Delta",
                    target_price=Decimal("20"),
                    stop_price=Decimal("10"),
                ),
            ]
        }

        market = InMemoryMarketDataProvider(
            {
                "333333": [
                    Candle(date=date(2026, 1, 15), open=Decimal("100"), close=Decimal("100")),
                ],
                "444444": [
                    Candle(date=date(2026, 1, 15), open=Decimal("100"), close=Decimal("100")),
                    Candle(date=date(2026, 1, 16), open=Decimal("100"), close=Decimal("100")),
                ],
            }
        )

        result = SignalBacktester(FakeSignalLoader(grouped), market).run(
            start_date=date(2026, 1, 15),
            end_date=date(2026, 1, 15),
            initial_capital=Decimal("50"),
            lookahead_days=10,
        )

        reasons = {str(item.reason) for item in result.skipped_signals}
        self.assertIn(str(SkipReason.NEXT_TRADING_DAY_MISSING), reasons)
        self.assertIn(str(SkipReason.INSUFFICIENT_CAPITAL_FOR_ONE_SHARE), reasons)


if __name__ == "__main__":
    unittest.main()
