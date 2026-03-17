from __future__ import annotations

import csv
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from app.krx_collector import KrxCandleRow, build_joined_market_csv, collect_krx_data


class KrxCollectorTest(unittest.TestCase):
    def test_collect_krx_data_writes_csv_and_issue_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            signal_dir = root / "signals"
            signal_dir.mkdir(parents=True, exist_ok=True)
            out_csv = root / "candles_regular.csv"

            (signal_dir / "jongga_v2_results_20260115.json").write_text(
                json.dumps(
                    {
                        "signals": [
                            {
                                "stock_code": "005930",
                                "stock_name": "Samsung",
                                "target_price": 71000,
                                "stop_price": 65000,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            fake_rows = [
                KrxCandleRow(date=date(2026, 1, 15), stock_code="005930", open="70000", close="71000"),
                KrxCandleRow(date=date(2026, 1, 16), stock_code="005930", open="72000", close="73000"),
            ]

            with patch("app.krx_collector._fetch_krx_candles", return_value=fake_rows):
                summary = collect_krx_data(
                    signal_dir=signal_dir,
                    output_csv=out_csv,
                    start_date=date(2026, 1, 15),
                    end_date=date(2026, 1, 15),
                    lookahead_days=3,
                    timeout_seconds=1.0,
                    sleep_ms=0,
                )

            self.assertEqual(summary["signal_day_count"], 1)
            self.assertEqual(summary["symbol_count"], 1)
            self.assertEqual(summary["row_count"], 2)
            self.assertEqual(summary["issue_count"], 0)
            self.assertTrue(out_csv.exists())

            with out_csv.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["stock_code"], "005930")

            issue_csv = out_csv.parent / "candle_fetch_issues.csv"
            self.assertTrue(issue_csv.exists())

    def test_build_joined_market_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            krx_csv = root / "candles_regular.csv"
            nxt_csv = root / "candles_nxt.csv"
            joined_csv = root / "joined.csv"

            krx_csv.write_text(
                "\n".join(
                    [
                        "date,stock_code,open,close,source",
                        "2026-01-15,005930,70000,71000,KRX",
                        "2026-01-16,005930,72000,73000,KRX",
                    ]
                ),
                encoding="utf-8",
            )
            nxt_csv.write_text(
                "\n".join(
                    [
                        "date,stock_code,stock_name,ats_open,ats_high,ats_low,ats_close,ats_volume,ats_value,market,updated_time,source,status,error",
                        "2026-01-15,005930,Samsung,70500,71200,70100,71100,123,999,NXT,2026-01-15 20:05,NXT,OK,",
                        "2026-01-17,005930,Samsung,70600,71300,70200,71200,124,1000,NXT,2026-01-17 20:05,NXT,OK,",
                    ]
                ),
                encoding="utf-8",
            )

            summary = build_joined_market_csv(krx_csv=krx_csv, nxt_csv=nxt_csv, output_csv=joined_csv)

            self.assertEqual(summary["joined_row_count"], 2)
            self.assertEqual(summary["joined_with_nxt_status_count"], 1)
            self.assertTrue(joined_csv.exists())

            with joined_csv.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["date"], "2026-01-15")
            self.assertEqual(rows[0]["ats_status"], "OK")
            self.assertEqual(rows[1]["date"], "2026-01-16")
            self.assertEqual(rows[1]["ats_status"], "")


if __name__ == "__main__":
    unittest.main()
