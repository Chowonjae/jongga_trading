from __future__ import annotations

import csv
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from app.nxt_collector import NxtFetchResult, collect_nxt_data, infer_signal_date_range


class NxtCollectorTest(unittest.TestCase):
    def test_infer_signal_date_range(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "jongga_v2_results_20260116.json").write_text('{"signals": []}', encoding="utf-8")
            (root / "jongga_v2_results_20260115.json").write_text('{"signals": []}', encoding="utf-8")

            start, end = infer_signal_date_range(root)
            self.assertEqual(start, date(2026, 1, 15))
            self.assertEqual(end, date(2026, 1, 16))

    def test_collect_nxt_data_writes_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            signal_dir = root / "signals"
            signal_dir.mkdir(parents=True, exist_ok=True)
            out_csv = root / "candles_nxt.csv"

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

            fake_row = NxtFetchResult(
                date=date(2026, 1, 15),
                stock_code="005930",
                stock_name="Samsung",
                ats_open="70000",
                ats_high="70100",
                ats_low="69900",
                ats_close="70050",
                ats_volume="12345",
                ats_value="864197250",
                market="NXT",
                updated_time="2026-01-15 08:01:00",
                source="NXT",
                status="OK",
                error="",
            )

            with patch("app.nxt_collector._fetch_nxt_snapshot", return_value=fake_row):
                summary = collect_nxt_data(
                    signal_dir=signal_dir,
                    output_csv=out_csv,
                    start_date=date(2026, 1, 15),
                    end_date=date(2026, 1, 15),
                    timeout_seconds=1.0,
                    sleep_ms=0,
                )

            self.assertEqual(summary["target_count"], 1)
            self.assertEqual(summary["ok_count"], 1)
            self.assertTrue(out_csv.exists())

            with out_csv.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["stock_code"], "005930")
            self.assertEqual(rows[0]["status"], "OK")


if __name__ == "__main__":
    unittest.main()
