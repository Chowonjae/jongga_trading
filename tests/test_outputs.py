from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.backtester import SignalBacktester
from app.ledger_store import write_ledger, write_skipped_signals, write_trades
from app.market_data import InMemoryMarketDataProvider
from app.models import Candle, Signal
from app.reporter import build_daily_win_rate_rows, build_summary, write_daily_win_rate, write_summary


class FakeSignalLoader:
    def __init__(self, grouped):
        self.grouped = grouped

    def load_signals(self, start_date, end_date):
        return {
            day: rows
            for day, rows in self.grouped.items()
            if start_date <= day <= end_date
        }


class OutputContractTest(unittest.TestCase):
    def test_output_files_are_generated(self) -> None:
        grouped = {
            date(2026, 1, 15): [
                Signal(
                    signal_date=date(2026, 1, 15),
                    stock_code="111111",
                    stock_name="Alpha",
                    target_price=Decimal("130"),
                    stop_price=Decimal("90"),
                )
            ]
        }
        market = InMemoryMarketDataProvider(
            {
                "111111": [
                    Candle(date=date(2026, 1, 15), open=Decimal("100"), close=Decimal("100")),
                    Candle(date=date(2026, 1, 16), open=Decimal("110"), close=Decimal("109")),
                ]
            }
        )
        result = SignalBacktester(FakeSignalLoader(grouped), market).run(
            start_date=date(2026, 1, 15),
            end_date=date(2026, 1, 15),
            initial_capital=Decimal("1000"),
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_path = root / "ledger.csv"
            trades_path = root / "trades.csv"
            skipped_path = root / "skipped_signals.csv"
            daily_path = root / "daily_win_rate.csv"
            summary_path = root / "summary.json"

            write_ledger(ledger_path, result.ledger_entries)
            write_trades(trades_path, result.completed_trades)
            write_skipped_signals(skipped_path, result.skipped_signals)
            write_daily_win_rate(daily_path, build_daily_win_rate_rows(result.completed_trades))

            summary = build_summary(
                result,
                ledger_path=ledger_path,
                trades_path=trades_path,
                skipped_signals_path=skipped_path,
                daily_win_rate_path=daily_path,
            )
            write_summary(summary_path, summary)

            self.assertTrue(ledger_path.exists())
            self.assertTrue(trades_path.exists())
            self.assertTrue(skipped_path.exists())
            self.assertTrue(daily_path.exists())
            self.assertTrue(summary_path.exists())

            payload = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["completed_trade_count"], 1)
            self.assertEqual(payload["win_count"], 1)
            self.assertEqual(payload["skipped_signal_count"], 0)


if __name__ == "__main__":
    unittest.main()
