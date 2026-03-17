from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from app.models import CompletedTrade, LedgerEntry, SkippedSignal


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _quantize(value: Decimal, places: int) -> Decimal:
    if places <= 0:
        return value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    quant = Decimal("1").scaleb(-places)
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def _fmt_decimal(value: Decimal | None, places: int | None = None) -> str:
    if value is None:
        return ""
    if places is not None:
        value = _quantize(value, places)
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _fmt_date(value: date) -> str:
    return value.isoformat()


def write_ledger(path: Path, rows: list[LedgerEntry]) -> None:
    _ensure_parent(path)
    ordered = sorted(rows, key=lambda item: (item.exec_date, item.trade_id, item.action))
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "trade_id",
                "action",
                "signal_date",
                "exec_date",
                "session",
                "stock_code",
                "stock_name",
                "price",
                "quantity",
                "amount",
                "cash_before",
                "cash_after",
                "pnl",
                "return",
                "note",
            ],
        )
        writer.writeheader()
        for row in ordered:
            writer.writerow(
                {
                    "trade_id": row.trade_id,
                    "action": row.action,
                    "signal_date": _fmt_date(row.signal_date),
                    "exec_date": _fmt_date(row.exec_date),
                    "session": row.session,
                    "stock_code": row.stock_code,
                    "stock_name": row.stock_name,
                    "price": _fmt_decimal(row.price, 4),
                    "quantity": row.quantity,
                    "amount": _fmt_decimal(row.amount, 2),
                    "cash_before": _fmt_decimal(row.cash_before, 2),
                    "cash_after": _fmt_decimal(row.cash_after, 2),
                    "pnl": _fmt_decimal(row.pnl, 2),
                    "return": _fmt_decimal(row.ret, 8),
                    "note": row.note,
                }
            )


def write_trades(path: Path, rows: list[CompletedTrade]) -> None:
    _ensure_parent(path)
    ordered = sorted(rows, key=lambda item: (item.buy_date, item.trade_id))
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "trade_id",
                "stock_code",
                "stock_name",
                "buy_date",
                "sell_date",
                "buy_price",
                "sell_price",
                "quantity",
                "buy_amount",
                "sell_amount",
                "pnl",
                "return",
            ],
        )
        writer.writeheader()
        for row in ordered:
            writer.writerow(
                {
                    "trade_id": row.trade_id,
                    "stock_code": row.stock_code,
                    "stock_name": row.stock_name,
                    "buy_date": _fmt_date(row.buy_date),
                    "sell_date": _fmt_date(row.sell_date),
                    "buy_price": _fmt_decimal(row.buy_price, 4),
                    "sell_price": _fmt_decimal(row.sell_price, 4),
                    "quantity": row.quantity,
                    "buy_amount": _fmt_decimal(row.buy_amount, 2),
                    "sell_amount": _fmt_decimal(row.sell_amount, 2),
                    "pnl": _fmt_decimal(row.pnl, 2),
                    "return": _fmt_decimal(row.ret, 8),
                }
            )


def write_skipped_signals(path: Path, rows: list[SkippedSignal]) -> None:
    _ensure_parent(path)
    ordered = sorted(rows, key=lambda item: (item.date, item.stock_code, str(item.reason)))
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "date",
                "stock_code",
                "stock_name",
                "reason",
            ],
        )
        writer.writeheader()
        for row in ordered:
            writer.writerow(
                {
                    "date": _fmt_date(row.date),
                    "stock_code": row.stock_code,
                    "stock_name": row.stock_name,
                    "reason": str(row.reason),
                }
            )
