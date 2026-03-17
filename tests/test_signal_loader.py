from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from app.signal_loader import SignalLoader


class SignalLoaderTest(unittest.TestCase):
    def test_json_parse_and_date_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "jongga_v2_results_20260115.json").write_text(
                """
                {
                  "signals": [
                    {"stock_code": "005930", "stock_name": "Samsung", "target_price": 71000, "stop_price": 65000},
                    {"stock_code": "000660", "stock_name": "SK", "target_price": 120000, "stop_price": 110000}
                  ]
                }
                """,
                encoding="utf-8",
            )
            (root / "jongga_v2_results_20260120.json").write_text(
                '{"signals": [{"stock_code": "035420", "stock_name": "Naver", "target_price": 200000, "stop_price": 180000}]}',
                encoding="utf-8",
            )

            loader = SignalLoader(root)
            grouped = loader.load_signals(date(2026, 1, 15), date(2026, 1, 16))

            self.assertEqual(sorted(grouped.keys()), [date(2026, 1, 15)])
            self.assertEqual(len(grouped[date(2026, 1, 15)]), 2)
            first = grouped[date(2026, 1, 15)][0]
            self.assertEqual(first.stock_code, "005930")
            self.assertEqual(str(first.target_price), "71000")

    def test_regex_fallback_parse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "jongga_v2_results_20260115.json").write_text(
                """
                {
                  signals: [
                    {"stock_code":"005930", "stock_name":"Samsung", "target_price":71000, "stop_price":65000},
                    {"stock_code":"005930", "stock_name":"SamsungDup", "target_price":71001, "stop_price":64999},
                    {"stock_code":"000660", "stock_name":"SK", "target_price":120000, "stop_price":110000}
                  ]
                }
                """,
                encoding="utf-8",
            )

            loader = SignalLoader(root)
            rows = loader.load_signals_for_date(date(2026, 1, 15))

            # Duplicate code should be deduplicated by first occurrence.
            self.assertEqual([row.stock_code for row in rows], ["005930", "000660"])
            self.assertEqual(rows[0].stock_name, "Samsung")
            self.assertEqual(str(rows[1].stop_price), "110000")


if __name__ == "__main__":
    unittest.main()
