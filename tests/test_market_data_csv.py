from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from app.market_data import CsvMarketDataProvider


class CsvMarketDataProviderTest(unittest.TestCase):
    def test_joined_csv_buy_and_sell_price_mapping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "joined.csv"
            csv_path.write_text(
                "\n".join(
                    [
                        "date,stock_code,krx_open,krx_close,ats_open,ats_status",
                        "2026-01-15,005930,100,90,110,OK",
                        "2026-01-16,005930,120,95,,NO_DATA",
                    ]
                ),
                encoding="utf-8",
            )

            provider = CsvMarketDataProvider.from_csv(csv_path)

            # Buy uses KRX close.
            self.assertEqual(str(provider.get_close_price("005930", date(2026, 1, 15))), "90")

            # Sell uses max(KRX open, NXT open[OK]).
            self.assertEqual(str(provider.get_open_price("005930", date(2026, 1, 15))), "110")

            # If NXT is unavailable, fallback to KRX open.
            self.assertEqual(str(provider.get_open_price("005930", date(2026, 1, 16))), "120")

    def test_next_trading_day_works_with_joined_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "joined.csv"
            csv_path.write_text(
                "\n".join(
                    [
                        "date,stock_code,krx_open,krx_close,ats_open,ats_status",
                        "2026-01-15,000660,100,90,101,OK",
                        "2026-01-16,000660,102,91,,NO_DATA",
                        "2026-01-20,000660,103,92,104,OK",
                    ]
                ),
                encoding="utf-8",
            )

            provider = CsvMarketDataProvider.from_csv(csv_path)
            self.assertEqual(provider.get_next_trading_day("000660", date(2026, 1, 15)), date(2026, 1, 16))
            self.assertEqual(provider.get_next_trading_day("000660", date(2026, 1, 16)), date(2026, 1, 20))

    def test_nxt_only_filters_to_nxt_eligible_stock_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "joined.csv"
            csv_path.write_text(
                "\n".join(
                    [
                        "date,stock_code,krx_open,krx_close,ats_open,ats_status",
                        "2026-01-15,005930,100,90,110,OK",
                        "2026-01-16,005930,120,95,,NO_DATA",
                        "2026-01-15,035420,200,190,,NO_DATA",
                        "2026-01-16,035420,210,200,,NO_DATA",
                    ]
                ),
                encoding="utf-8",
            )

            provider = CsvMarketDataProvider.from_csv(csv_path, nxt_only=True)

            self.assertEqual(str(provider.get_close_price("005930", date(2026, 1, 15))), "90")
            self.assertEqual(str(provider.get_close_price("005930", date(2026, 1, 16))), "95")
            self.assertIsNone(provider.get_close_price("035420", date(2026, 1, 15)))
            self.assertIsNone(provider.get_close_price("035420", date(2026, 1, 16)))

    def test_nxt_only_requires_ats_status_column(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "prices.csv"
            csv_path.write_text(
                "\n".join(
                    [
                        "date,stock_code,open,close",
                        "2026-01-15,005930,100,90",
                    ]
                ),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                CsvMarketDataProvider.from_csv(csv_path, nxt_only=True)


if __name__ == "__main__":
    unittest.main()
