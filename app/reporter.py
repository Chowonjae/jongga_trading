from __future__ import annotations

import csv
import json
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from app.models import BacktestResult, CompletedTrade


def _quantize(value: Decimal, places: int) -> Decimal:
    if places <= 0:
        return value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return value.quantize(Decimal("1").scaleb(-places), rounding=ROUND_HALF_UP)


def _to_number(value: Decimal, places: int) -> float | int:
    quantized = _quantize(value, places)
    if places <= 0:
        return int(quantized)
    return float(quantized)


def build_daily_win_rate_rows(trades: list[CompletedTrade]) -> list[dict[str, Any]]:
    grouped: dict[str, list[CompletedTrade]] = defaultdict(list)
    for trade in trades:
        grouped[trade.buy_date.isoformat()].append(trade)

    rows: list[dict[str, Any]] = []
    for day in sorted(grouped.keys()):
        items = grouped[day]
        trade_count = len(items)
        win_count = len([item for item in items if item.pnl > 0])
        loss_count = trade_count - win_count
        total_pnl = sum((item.pnl for item in items), Decimal("0"))
        avg_return = (
            sum((item.ret for item in items), Decimal("0")) / Decimal(trade_count)
            if trade_count
            else Decimal("0")
        )
        win_rate = Decimal(win_count) / Decimal(trade_count) if trade_count else Decimal("0")
        rows.append(
            {
                "date": day,
                "trade_count": trade_count,
                "win_count": win_count,
                "loss_count": loss_count,
                "win_rate": _to_number(win_rate, 8),
                "avg_return": _to_number(avg_return, 8),
                "total_pnl": _to_number(total_pnl, 2),
            }
        )
    return rows


def write_daily_win_rate(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "date",
                "trade_count",
                "win_count",
                "loss_count",
                "win_rate",
                "avg_return",
                "total_pnl",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def build_summary(
    result: BacktestResult,
    *,
    ledger_path: Path,
    trades_path: Path,
    skipped_signals_path: Path,
    daily_win_rate_path: Path,
) -> dict[str, Any]:
    return {
        "start_date": result.start_date.isoformat(),
        "end_date": result.end_date.isoformat(),
        "initial_capital": _to_number(result.initial_capital, 2),
        "final_capital": _to_number(result.final_capital, 2),
        "total_profit": _to_number(result.total_profit, 2),
        "total_return": _to_number(result.total_return, 8),
        "completed_trade_count": result.completed_trade_count,
        "win_count": result.win_count,
        "win_rate": _to_number(result.win_rate, 8),
        "skipped_signal_count": result.skipped_signal_count,
        "open_position_count": result.open_position_count,
        "open_position_buy_amount": _to_number(result.open_position_buy_amount, 2),
        "weekday_signal_day_count": result.weekday_signal_day_count,
        "total_signal_day_count": result.total_signal_day_count,
        "candle_fetch_issue_count": result.candle_fetch_issue_count,
        "ledger_path": str(ledger_path),
        "trades_path": str(trades_path),
        "skipped_signals_path": str(skipped_signals_path),
        "daily_win_rate_path": str(daily_win_rate_path),
    }


def write_summary(path: Path, summary: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
