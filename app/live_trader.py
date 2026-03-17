from __future__ import annotations

import json
import time as time_module
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.config import LiveConfig, ensure_parent
from app.models import LivePosition, Signal


class LiveTrader:
    def __init__(
        self,
        *,
        config: LiveConfig,
        signal_loader,
        market_data_provider,
        kis_client: Any,
    ):
        self.config = config
        self.signal_loader = signal_loader
        self.market_data_provider = market_data_provider
        self.kis = kis_client
        self._tz = ZoneInfo(config.timezone)

        self._open_positions: list[LivePosition] = []
        self._processed_buy_keys: set[str] = set()
        self._load_state()

    def _now(self, now: datetime | None = None) -> datetime:
        if now is None:
            return datetime.now(tz=self._tz)
        if now.tzinfo is None:
            return now.replace(tzinfo=self._tz)
        return now.astimezone(self._tz)

    def _stock(self, stock_code: str):
        if self.config.market:
            return self.kis.stock(stock_code, market=self.config.market)
        return self.kis.stock(stock_code)

    def _to_decimal(self, value: Any) -> Decimal | None:
        try:
            if value is None:
                return None
            return Decimal(str(value))
        except Exception:  # noqa: BLE001
            return None

    def _current_price(self, stock: Any) -> Decimal | None:
        quote = stock.quote()
        for attr in ("close", "price", "current_price", "stck_prpr"):
            value = getattr(quote, attr, None)
            decimal = self._to_decimal(value)
            if decimal is not None:
                return decimal
        return None

    def _to_positive_int(self, value: Any) -> int:
        decimal = self._to_decimal(value)
        if decimal is None or decimal <= 0:
            return 0
        return int(decimal)

    def _get_orderable_qty(self, balance: Any, stock_code: str) -> int:
        if balance is None or not hasattr(balance, "stock"):
            return 0

        try:
            holding = balance.stock(stock_code)
        except Exception:  # noqa: BLE001
            return 0

        if holding is None:
            return 0

        orderable = getattr(holding, "orderable", None)
        if orderable is None:
            orderable = getattr(holding, "quantity", None)
        return self._to_positive_int(orderable)

    def _load_state(self) -> None:
        path = self.config.state_path
        if not path.exists():
            self._open_positions = []
            self._processed_buy_keys = set()
            return

        payload = json.loads(path.read_text(encoding="utf-8"))
        self._processed_buy_keys = set(payload.get("processed_buy_keys", []))
        positions = []
        for row in payload.get("open_positions", []):
            try:
                positions.append(
                    LivePosition(
                        signal_date=date.fromisoformat(row["signal_date"]),
                        stock_code=row["stock_code"],
                        stock_name=row["stock_name"],
                        quantity=int(row["quantity"]),
                        buy_price=Decimal(str(row["buy_price"])),
                        buy_amount=Decimal(str(row["buy_amount"])),
                        target_price=Decimal(str(row["target_price"])),
                        stop_price=Decimal(str(row["stop_price"])),
                        bought_at=datetime.fromisoformat(row["bought_at"]),
                        broker_order_id=row.get("broker_order_id"),
                    )
                )
            except Exception:  # noqa: BLE001
                continue
        self._open_positions = positions

    def _save_state(self) -> None:
        ensure_parent(self.config.state_path)
        payload = {
            "processed_buy_keys": sorted(self._processed_buy_keys),
            "open_positions": [
                {
                    "signal_date": item.signal_date.isoformat(),
                    "stock_code": item.stock_code,
                    "stock_name": item.stock_name,
                    "quantity": item.quantity,
                    "buy_price": str(item.buy_price),
                    "buy_amount": str(item.buy_amount),
                    "target_price": str(item.target_price),
                    "stop_price": str(item.stop_price),
                    "bought_at": item.bought_at.isoformat(),
                    "broker_order_id": item.broker_order_id,
                }
                for item in self._open_positions
            ],
        }
        self.config.state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _append_audit(
        self,
        *,
        mode: str,
        stock_code: str | None,
        stock_name: str | None,
        request: dict[str, Any],
        response: dict[str, Any] | None,
        success: bool,
        message: str,
    ) -> None:
        ensure_parent(self.config.audit_log_path)
        row = {
            "timestamp": self._now().isoformat(),
            "mode": mode,
            "stock_code": stock_code,
            "stock_name": stock_name,
            "request": request,
            "response": response,
            "success": success,
            "message": message,
        }
        with self.config.audit_log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _sync_pending_orders(self) -> None:
        if self.config.dry_run:
            self._append_audit(
                mode="SYNC",
                stock_code=None,
                stock_name=None,
                request={"dry_run": True},
                response={"pending_count": 0},
                success=True,
                message="dry-run sync",
            )
            return

        try:
            account = self.kis.account()
            pending = list(account.pending_orders())
            self._append_audit(
                mode="SYNC",
                stock_code=None,
                stock_name=None,
                request={"action": "pending_orders"},
                response={
                    "pending_count": len(pending),
                    "order_numbers": [getattr(order, "number", None) for order in pending],
                },
                success=True,
                message="synchronized pending orders",
            )
        except Exception as exc:  # noqa: BLE001
            self._append_audit(
                mode="SYNC",
                stock_code=None,
                stock_name=None,
                request={"action": "pending_orders"},
                response=None,
                success=False,
                message=f"pending sync failed: {exc}",
            )

    def _build_order_kwargs(
        self,
        *,
        side: str,
        qty: int,
        price: Decimal | None,
    ) -> dict[str, Any]:
        policy = self.config.policy
        if side == "BUY":
            order_type = policy.buy_order_type
            condition = policy.buy_condition
        else:
            order_type = policy.sell_order_type
            condition = policy.sell_condition

        kwargs: dict[str, Any] = {"qty": qty}
        if condition:
            kwargs["condition"] = condition

        if order_type == "limit":
            if price is None:
                raise ValueError("limit order requires a price")
            kwargs["price"] = int(price)

        return kwargs

    def _place_order_with_retry(
        self,
        *,
        stock: Any,
        side: str,
        stock_code: str,
        stock_name: str,
        qty: int,
        reference_price: Decimal,
    ) -> tuple[bool, str | None, str]:
        policy = self.config.policy

        for attempt in range(policy.retry_count + 1):
            try:
                kwargs = self._build_order_kwargs(
                    side=side,
                    qty=qty,
                    price=reference_price,
                )
                if side == "BUY":
                    order = stock.buy(**kwargs)
                else:
                    order = stock.sell(**kwargs)

                order_id = getattr(order, "number", None)
                response = {
                    "order_id": order_id,
                    "pending": bool(getattr(order, "pending", False)),
                    "attempt": attempt,
                }
                self._append_audit(
                    mode=side,
                    stock_code=stock_code,
                    stock_name=stock_name,
                    request={"qty": qty, "kwargs": kwargs},
                    response=response,
                    success=True,
                    message="order submitted",
                )

                if bool(getattr(order, "pending", False)) and policy.cancel_on_timeout:
                    time_module.sleep(policy.timeout_seconds)
                    try:
                        order.cancel()
                        self._append_audit(
                            mode=side,
                            stock_code=stock_code,
                            stock_name=stock_name,
                            request={"order_id": order_id},
                            response={"cancelled": True},
                            success=True,
                            message="pending order cancelled after timeout",
                        )
                    except Exception as cancel_exc:  # noqa: BLE001
                        self._append_audit(
                            mode=side,
                            stock_code=stock_code,
                            stock_name=stock_name,
                            request={"order_id": order_id},
                            response=None,
                            success=False,
                            message=f"cancel failed: {cancel_exc}",
                        )

                    if attempt < policy.retry_count:
                        time_module.sleep(policy.retry_delay_seconds)
                        continue
                    return False, order_id, "order remained pending"

                return True, order_id, "order submitted"
            except Exception as exc:  # noqa: BLE001
                self._append_audit(
                    mode=side,
                    stock_code=stock_code,
                    stock_name=stock_name,
                    request={"qty": qty, "reference_price": str(reference_price), "attempt": attempt},
                    response=None,
                    success=False,
                    message=f"order failed: {exc}",
                )
                if attempt < policy.retry_count:
                    time_module.sleep(policy.retry_delay_seconds)
                    continue
                return False, None, str(exc)

        return False, None, "retry exhausted"

    def run_buy_cycle(self, now: datetime | None = None) -> dict[str, Any]:
        now_kst = self._now(now)
        schedule = self.config.schedule
        today = now_kst.date()

        if today.weekday() >= 5:
            return {"status": "skipped", "reason": "weekend", "date": today.isoformat()}

        if now_kst.time() < schedule.buy_start_time:
            return {
                "status": "skipped",
                "reason": "before_buy_window",
                "date": today.isoformat(),
                "buy_start_time": schedule.buy_start_time.isoformat(timespec="minutes"),
            }

        self._sync_pending_orders()

        signals = self.signal_loader.load_signals_for_date(today)
        bought_count = 0
        skipped_count = 0

        for signal in signals:
            key = f"{signal.signal_date.isoformat()}|{signal.stock_code}"
            if key in self._processed_buy_keys:
                skipped_count += 1
                continue

            if signal.target_price <= 0 or signal.stop_price <= 0:
                skipped_count += 1
                self._append_audit(
                    mode="BUY",
                    stock_code=signal.stock_code,
                    stock_name=signal.stock_name,
                    request={"reason": "invalid_target_or_stop"},
                    response=None,
                    success=False,
                    message="target_price or stop_price invalid",
                )
                continue

            stock = self._stock(signal.stock_code)
            current_price = self._current_price(stock)
            close_price = self.market_data_provider.get_close_price(signal.stock_code, today)
            if current_price is None or close_price is None or close_price <= 0 or current_price <= 0:
                skipped_count += 1
                self._append_audit(
                    mode="BUY",
                    stock_code=signal.stock_code,
                    stock_name=signal.stock_name,
                    request={"reason": "price_missing", "current": str(current_price), "close": str(close_price)},
                    response=None,
                    success=False,
                    message="unable to evaluate buy condition",
                )
                continue

            # Rule from spec: buy only when current <= close.
            if current_price > close_price:
                skipped_count += 1
                self._append_audit(
                    mode="BUY",
                    stock_code=signal.stock_code,
                    stock_name=signal.stock_name,
                    request={"current": str(current_price), "close": str(close_price)},
                    response=None,
                    success=False,
                    message="buy condition not met (current > close)",
                )
                continue

            qty = self.config.policy.buy_quantity_per_signal
            if qty <= 0:
                skipped_count += 1
                self._append_audit(
                    mode="BUY",
                    stock_code=signal.stock_code,
                    stock_name=signal.stock_name,
                    request={"qty": qty},
                    response=None,
                    success=False,
                    message="buy quantity must be positive",
                )
                continue

            if self.config.dry_run:
                success = True
                order_id = f"DRYRUN-BUY-{today.isoformat()}-{signal.stock_code}"
                message = "dry-run buy"
                self._append_audit(
                    mode="BUY",
                    stock_code=signal.stock_code,
                    stock_name=signal.stock_name,
                    request={"qty": qty, "dry_run": True},
                    response={"order_id": order_id},
                    success=True,
                    message=message,
                )
            else:
                success, order_id, message = self._place_order_with_retry(
                    stock=stock,
                    side="BUY",
                    stock_code=signal.stock_code,
                    stock_name=signal.stock_name,
                    qty=qty,
                    reference_price=current_price,
                )

            if not success:
                skipped_count += 1
                continue

            buy_amount = current_price * Decimal(qty)
            if buy_amount <= 0:
                skipped_count += 1
                continue

            self._open_positions.append(
                LivePosition(
                    signal_date=today,
                    stock_code=signal.stock_code,
                    stock_name=signal.stock_name,
                    quantity=qty,
                    buy_price=current_price,
                    buy_amount=buy_amount,
                    target_price=signal.target_price,
                    stop_price=signal.stop_price,
                    bought_at=now_kst,
                    broker_order_id=order_id,
                )
            )
            self._processed_buy_keys.add(key)
            bought_count += 1

        self._save_state()
        return {
            "status": "ok",
            "mode": "buy",
            "date": today.isoformat(),
            "signal_count": len(signals),
            "bought_count": bought_count,
            "skipped_count": skipped_count,
            "open_position_count": len(self._open_positions),
        }

    def run_sell_cycle(self, now: datetime | None = None) -> dict[str, Any]:
        now_kst = self._now(now)
        schedule = self.config.schedule
        now_time = now_kst.time()

        if now_time < schedule.sell_start_time:
            return {
                "status": "skipped",
                "reason": "before_sell_window",
                "time": now_time.isoformat(timespec="minutes"),
                "sell_start_time": schedule.sell_start_time.isoformat(timespec="minutes"),
            }

        self._sync_pending_orders()

        balance_snapshot = None
        orderable_by_code: dict[str, int] = {}
        if not self.config.dry_run:
            try:
                account = self.kis.account()
                balance_snapshot = account.balance()
            except Exception as exc:  # noqa: BLE001
                self._append_audit(
                    mode="SYNC",
                    stock_code=None,
                    stock_name=None,
                    request={"action": "balance"},
                    response=None,
                    success=False,
                    message=f"balance sync failed: {exc}",
                )

        sold_count = 0
        remaining_positions: list[LivePosition] = []

        in_target_window = schedule.sell_start_time <= now_time < schedule.sell_target_end_time
        in_force_window = schedule.sell_target_end_time <= now_time <= schedule.force_liquidate_end_time

        for position in self._open_positions:
            stock = self._stock(position.stock_code)
            current_price = self._current_price(stock)
            if current_price is None or current_price <= 0:
                remaining_positions.append(position)
                self._append_audit(
                    mode="SELL",
                    stock_code=position.stock_code,
                    stock_name=position.stock_name,
                    request={"reason": "price_missing"},
                    response=None,
                    success=False,
                    message="unable to evaluate sell condition",
                )
                continue

            sell_reason = ""
            if current_price < position.stop_price:
                sell_reason = "STOP_LOSS"
            elif in_target_window and current_price >= position.target_price:
                sell_reason = "TARGET_WINDOW"
            elif in_force_window:
                sell_reason = "FORCE_LIQUIDATE"

            if not sell_reason:
                remaining_positions.append(position)
                continue

            state_qty = max(int(position.quantity), 0)
            if state_qty <= 0:
                self._append_audit(
                    mode="SELL",
                    stock_code=position.stock_code,
                    stock_name=position.stock_name,
                    request={"state_qty": position.quantity, "reason": "invalid_state_qty"},
                    response=None,
                    success=True,
                    message="position removed (non-positive state quantity)",
                )
                continue

            if self.config.dry_run:
                sell_qty = state_qty
                success = True
                order_id = f"DRYRUN-SELL-{now_kst.date().isoformat()}-{position.stock_code}"
                message = "dry-run sell"
                self._append_audit(
                    mode="SELL",
                    stock_code=position.stock_code,
                    stock_name=position.stock_name,
                    request={"state_qty": state_qty, "sell_qty": sell_qty, "dry_run": True, "reason": sell_reason},
                    response={"order_id": order_id},
                    success=True,
                    message=message,
                )
            else:
                if balance_snapshot is None:
                    remaining_positions.append(position)
                    self._append_audit(
                        mode="SELL",
                        stock_code=position.stock_code,
                        stock_name=position.stock_name,
                        request={"state_qty": state_qty, "reason": sell_reason},
                        response=None,
                        success=False,
                        message="sell skipped (balance unavailable)",
                    )
                    continue

                orderable_qty = orderable_by_code.get(position.stock_code)
                if orderable_qty is None:
                    orderable_qty = self._get_orderable_qty(balance_snapshot, position.stock_code)
                    orderable_by_code[position.stock_code] = orderable_qty
                if orderable_qty <= 0:
                    self._append_audit(
                        mode="SELL",
                        stock_code=position.stock_code,
                        stock_name=position.stock_name,
                        request={"state_qty": state_qty, "orderable_qty": orderable_qty, "reason": sell_reason},
                        response={"order_id": None},
                        success=True,
                        message="position removed (no orderable balance)",
                    )
                    continue

                sell_qty = min(state_qty, orderable_qty)
                success, order_id, message = self._place_order_with_retry(
                    stock=stock,
                    side="SELL",
                    stock_code=position.stock_code,
                    stock_name=position.stock_name,
                    qty=sell_qty,
                    reference_price=current_price,
                )
                if success:
                    orderable_by_code[position.stock_code] = max(orderable_qty - sell_qty, 0)

            self._append_audit(
                mode="SELL",
                stock_code=position.stock_code,
                stock_name=position.stock_name,
                request={
                    "state_qty": state_qty,
                    "orderable_qty": orderable_qty if not self.config.dry_run else None,
                    "sell_qty": sell_qty,
                    "buy_price": str(position.buy_price),
                    "current_price": str(current_price),
                    "target_price": str(position.target_price),
                    "stop_price": str(position.stop_price),
                    "reason": sell_reason,
                },
                response={"order_id": order_id},
                success=success,
                message=message,
            )

            if success:
                sold_count += 1
            else:
                remaining_positions.append(position)

        self._open_positions = remaining_positions
        self._save_state()

        return {
            "status": "ok",
            "mode": "sell",
            "time": now_time.isoformat(timespec="minutes"),
            "sold_count": sold_count,
            "open_position_count": len(self._open_positions),
            "target_window": in_target_window,
            "force_window": in_force_window,
        }
