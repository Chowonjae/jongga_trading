from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Literal

ActionType = Literal["BUY", "SELL"]
SessionType = Literal["CLOSE", "OPEN"]


class SkipReason(str, Enum):
    BUY_PRICE_MISSING = "BUY_PRICE_MISSING"
    BUY_PRICE_INVALID = "BUY_PRICE_INVALID"
    NEXT_TRADING_DAY_MISSING = "NEXT_TRADING_DAY_MISSING"
    INSUFFICIENT_CAPITAL_FOR_ONE_SHARE = "INSUFFICIENT_CAPITAL_FOR_ONE_SHARE"
    INSUFFICIENT_CASH_AFTER_FLOOR = "INSUFFICIENT_CASH_AFTER_FLOOR"
    SELL_PRICE_MISSING = "SELL_PRICE_MISSING"
    SELL_PRICE_INVALID = "SELL_PRICE_INVALID"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Signal:
    signal_date: date
    stock_code: str
    stock_name: str
    target_price: Decimal
    stop_price: Decimal


@dataclass(frozen=True)
class Candle:
    date: date
    open: Decimal
    close: Decimal


@dataclass
class Position:
    trade_id: int
    stock_code: str
    stock_name: str
    buy_date: date
    sell_date: date
    buy_price: Decimal
    quantity: int
    buy_amount: Decimal
    target_price: Decimal
    stop_price: Decimal


@dataclass
class LedgerEntry:
    trade_id: int
    action: ActionType
    signal_date: date
    exec_date: date
    session: SessionType
    stock_code: str
    stock_name: str
    price: Decimal
    quantity: int
    amount: Decimal
    cash_before: Decimal
    cash_after: Decimal
    pnl: Decimal | None
    ret: Decimal | None
    note: str


@dataclass
class CompletedTrade:
    trade_id: int
    stock_code: str
    stock_name: str
    buy_date: date
    sell_date: date
    buy_price: Decimal
    sell_price: Decimal
    quantity: int
    buy_amount: Decimal
    sell_amount: Decimal
    pnl: Decimal
    ret: Decimal


@dataclass
class SkippedSignal:
    date: date
    stock_code: str
    stock_name: str
    reason: SkipReason | str


@dataclass
class BacktestResult:
    start_date: date
    end_date: date
    initial_capital: Decimal
    final_capital: Decimal
    total_profit: Decimal
    total_return: Decimal
    completed_trades: list[CompletedTrade] = field(default_factory=list)
    ledger_entries: list[LedgerEntry] = field(default_factory=list)
    skipped_signals: list[SkippedSignal] = field(default_factory=list)
    open_positions: list[Position] = field(default_factory=list)
    weekday_signal_day_count: int = 0
    total_signal_day_count: int = 0
    candle_fetch_issue_count: int = 0

    @property
    def completed_trade_count(self) -> int:
        return len(self.completed_trades)

    @property
    def win_count(self) -> int:
        return len([trade for trade in self.completed_trades if trade.pnl > 0])

    @property
    def win_rate(self) -> Decimal:
        if not self.completed_trades:
            return Decimal("0")
        return Decimal(self.win_count) / Decimal(len(self.completed_trades))

    @property
    def skipped_signal_count(self) -> int:
        return len(self.skipped_signals)

    @property
    def open_position_count(self) -> int:
        return len(self.open_positions)

    @property
    def open_position_buy_amount(self) -> Decimal:
        return sum((position.buy_amount for position in self.open_positions), Decimal("0"))


@dataclass
class LivePosition:
    signal_date: date
    stock_code: str
    stock_name: str
    quantity: int
    buy_price: Decimal
    buy_amount: Decimal
    target_price: Decimal
    stop_price: Decimal
    bought_at: datetime
    broker_order_id: str | None = None


@dataclass
class OrderAuditRecord:
    timestamp: datetime
    mode: Literal["BUY", "SELL", "SYNC"]
    stock_code: str | None
    stock_name: str | None
    request: dict
    response: dict | None
    success: bool
    message: str
