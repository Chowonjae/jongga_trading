from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import LiveConfig, LiveOrderPolicy
from app.live_trader import LiveTrader
from app.models import LivePosition


class _StubSignalLoader:
    def load_signals_for_date(self, _: date) -> list:
        return []


class _StubMarketDataProvider:
    def get_close_price(self, stock_code: str, on_date: date) -> Decimal | None:  # noqa: ARG002
        return None


class _StubQuote:
    def __init__(self, price: Decimal):
        self.price = price


class _StubStock:
    def __init__(self, price: Decimal):
        self._price = price

    def quote(self) -> _StubQuote:
        return _StubQuote(self._price)


class _StubKis:
    def __init__(self, prices: dict[str, Decimal]):
        self._prices = prices

    def stock(self, stock_code: str, market: str | None = None) -> _StubStock:  # noqa: ARG002
        return _StubStock(self._prices[stock_code])


class LiveTraderSellRuleTest(unittest.TestCase):
    def _build_trader(
        self,
        *,
        tmp: Path,
        current_price: Decimal,
        target_price: Decimal = Decimal("110"),
        stop_price: Decimal = Decimal("90"),
        buy_price: Decimal = Decimal("100"),
    ) -> LiveTrader:
        config = LiveConfig(
            signal_dir=tmp / "signals",
            state_path=tmp / "live_state.json",
            audit_log_path=tmp / "order_audit_log.jsonl",
            secret_path=tmp / "secret.json",
            dry_run=True,
            policy=LiveOrderPolicy(
                buy_order_type="market",
                sell_order_type="market",
                buy_condition=None,
                sell_condition=None,
            ),
        )

        trader = LiveTrader(
            config=config,
            signal_loader=_StubSignalLoader(),
            market_data_provider=_StubMarketDataProvider(),
            kis_client=_StubKis({"005930": current_price}),
        )
        trader._open_positions = [
            LivePosition(
                signal_date=date(2026, 1, 15),
                stock_code="005930",
                stock_name="Samsung",
                quantity=1,
                buy_price=buy_price,
                buy_amount=buy_price,
                target_price=target_price,
                stop_price=stop_price,
                bought_at=datetime(2026, 1, 15, 16, 0, tzinfo=ZoneInfo("Asia/Seoul")),
                broker_order_id="DRYRUN-BUY-2026-01-15-005930",
            )
        ]
        return trader

    def _read_last_audit_row(self, path: Path) -> dict:
        rows = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertGreater(len(rows), 0)
        return json.loads(rows[-1])

    def test_sell_in_target_window_when_current_is_above_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trader = self._build_trader(tmp=Path(tmp), current_price=Decimal("115"))

            result = trader.run_sell_cycle(now=datetime(2026, 1, 16, 8, 30))

            self.assertEqual(result["sold_count"], 1)
            self.assertEqual(result["open_position_count"], 0)
            last_row = self._read_last_audit_row(Path(tmp) / "order_audit_log.jsonl")
            self.assertEqual(last_row["request"]["reason"], "TARGET_WINDOW")

    def test_do_not_sell_in_target_window_when_current_is_below_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trader = self._build_trader(tmp=Path(tmp), current_price=Decimal("105"))

            result = trader.run_sell_cycle(now=datetime(2026, 1, 16, 8, 30))

            self.assertEqual(result["sold_count"], 0)
            self.assertEqual(result["open_position_count"], 1)

    def test_stop_loss_still_has_priority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trader = self._build_trader(tmp=Path(tmp), current_price=Decimal("85"))

            result = trader.run_sell_cycle(now=datetime(2026, 1, 16, 8, 30))

            self.assertEqual(result["sold_count"], 1)
            self.assertEqual(result["open_position_count"], 0)
            last_row = self._read_last_audit_row(Path(tmp) / "order_audit_log.jsonl")
            self.assertEqual(last_row["request"]["reason"], "STOP_LOSS")


if __name__ == "__main__":
    unittest.main()
