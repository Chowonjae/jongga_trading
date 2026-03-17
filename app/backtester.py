from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal

from app.models import (
    BacktestResult,
    CompletedTrade,
    LedgerEntry,
    Position,
    Signal,
    SkipReason,
    SkippedSignal,
)


class SignalBacktester:
    def __init__(self, signal_loader, market_data_provider):
        self.signal_loader = signal_loader
        self.market_data_provider = market_data_provider

    def run(
        self,
        *,
        start_date: date,
        end_date: date,
        initial_capital: Decimal,
        lookahead_days: int = 10,
    ) -> BacktestResult:
        signals_by_date = self.signal_loader.load_signals(start_date, end_date)
        signal_days = sorted(signals_by_date.keys())

        weekday_signal_day_count = len([day for day in signal_days if day.weekday() < 5])
        total_signal_day_count = len(signal_days)

        symbols = sorted(
            {
                signal.stock_code
                for day, signals in signals_by_date.items()
                if day.weekday() < 5
                for signal in signals
            }
        )

        prefetch = getattr(self.market_data_provider, "prefetch", None)
        if callable(prefetch) and symbols:
            prefetch(symbols, start_date, end_date + timedelta(days=lookahead_days))

        cash = Decimal(initial_capital)
        trade_id_seq = 1
        open_positions: list[Position] = []
        ledger_entries: list[LedgerEntry] = []
        completed_trades: list[CompletedTrade] = []
        skipped_signals: list[SkippedSignal] = []

        pending_dates = set(signal_days)
        processed_dates: set[date] = set()

        while pending_dates:
            current_date = min(pending_dates)
            pending_dates.remove(current_date)
            processed_dates.add(current_date)

            remaining_positions: list[Position] = []
            for position in open_positions:
                if position.sell_date != current_date:
                    remaining_positions.append(position)
                    continue

                sell_price = self.market_data_provider.get_open_price(position.stock_code, current_date)
                if sell_price is None:
                    skipped_signals.append(
                        SkippedSignal(
                            date=position.buy_date,
                            stock_code=position.stock_code,
                            stock_name=position.stock_name,
                            reason=SkipReason.SELL_PRICE_MISSING,
                        )
                    )
                    remaining_positions.append(position)
                    continue
                if sell_price <= 0:
                    skipped_signals.append(
                        SkippedSignal(
                            date=position.buy_date,
                            stock_code=position.stock_code,
                            stock_name=position.stock_name,
                            reason=SkipReason.SELL_PRICE_INVALID,
                        )
                    )
                    remaining_positions.append(position)
                    continue

                cash_before = cash
                sell_amount = sell_price * Decimal(position.quantity)
                cash += sell_amount
                pnl = sell_amount - position.buy_amount
                ret = (pnl / position.buy_amount) if position.buy_amount != 0 else Decimal("0")

                ledger_entries.append(
                    LedgerEntry(
                        trade_id=position.trade_id,
                        action="SELL",
                        signal_date=position.buy_date,
                        exec_date=current_date,
                        session="OPEN",
                        stock_code=position.stock_code,
                        stock_name=position.stock_name,
                        price=sell_price,
                        quantity=position.quantity,
                        amount=sell_amount,
                        cash_before=cash_before,
                        cash_after=cash,
                        pnl=pnl,
                        ret=ret,
                        note="SELL_NEXT_DAY_OPEN",
                    )
                )
                completed_trades.append(
                    CompletedTrade(
                        trade_id=position.trade_id,
                        stock_code=position.stock_code,
                        stock_name=position.stock_name,
                        buy_date=position.buy_date,
                        sell_date=current_date,
                        buy_price=position.buy_price,
                        sell_price=sell_price,
                        quantity=position.quantity,
                        buy_amount=position.buy_amount,
                        sell_amount=sell_amount,
                        pnl=pnl,
                        ret=ret,
                    )
                )

            open_positions = remaining_positions

            if current_date.weekday() >= 5:
                continue

            day_signals = signals_by_date.get(current_date, [])
            if not day_signals:
                continue

            tradable: list[tuple[Signal, Decimal, date]] = []
            for signal in day_signals:
                close_price = self.market_data_provider.get_close_price(signal.stock_code, current_date)
                if close_price is None:
                    skipped_signals.append(
                        SkippedSignal(
                            date=current_date,
                            stock_code=signal.stock_code,
                            stock_name=signal.stock_name,
                            reason=SkipReason.BUY_PRICE_MISSING,
                        )
                    )
                    continue
                if close_price <= 0:
                    skipped_signals.append(
                        SkippedSignal(
                            date=current_date,
                            stock_code=signal.stock_code,
                            stock_name=signal.stock_name,
                            reason=SkipReason.BUY_PRICE_INVALID,
                        )
                    )
                    continue

                next_day = self.market_data_provider.get_next_trading_day(signal.stock_code, current_date)
                if next_day is None:
                    skipped_signals.append(
                        SkippedSignal(
                            date=current_date,
                            stock_code=signal.stock_code,
                            stock_name=signal.stock_name,
                            reason=SkipReason.NEXT_TRADING_DAY_MISSING,
                        )
                    )
                    continue

                tradable.append((signal, close_price, next_day))

            if not tradable:
                continue

            allocation = cash / Decimal(len(tradable))
            for signal, close_price, next_day in tradable:
                qty = int((allocation / close_price).to_integral_value(rounding=ROUND_DOWN))
                if qty <= 0:
                    skipped_signals.append(
                        SkippedSignal(
                            date=current_date,
                            stock_code=signal.stock_code,
                            stock_name=signal.stock_name,
                            reason=SkipReason.INSUFFICIENT_CAPITAL_FOR_ONE_SHARE,
                        )
                    )
                    continue

                buy_amount = close_price * Decimal(qty)
                if buy_amount > cash:
                    skipped_signals.append(
                        SkippedSignal(
                            date=current_date,
                            stock_code=signal.stock_code,
                            stock_name=signal.stock_name,
                            reason=SkipReason.INSUFFICIENT_CASH_AFTER_FLOOR,
                        )
                    )
                    continue

                cash_before = cash
                cash -= buy_amount

                position = Position(
                    trade_id=trade_id_seq,
                    stock_code=signal.stock_code,
                    stock_name=signal.stock_name,
                    buy_date=current_date,
                    sell_date=next_day,
                    buy_price=close_price,
                    quantity=qty,
                    buy_amount=buy_amount,
                    target_price=signal.target_price,
                    stop_price=signal.stop_price,
                )
                open_positions.append(position)

                ledger_entries.append(
                    LedgerEntry(
                        trade_id=trade_id_seq,
                        action="BUY",
                        signal_date=current_date,
                        exec_date=current_date,
                        session="CLOSE",
                        stock_code=signal.stock_code,
                        stock_name=signal.stock_name,
                        price=close_price,
                        quantity=qty,
                        amount=buy_amount,
                        cash_before=cash_before,
                        cash_after=cash,
                        pnl=None,
                        ret=None,
                        note=f"SELL_ON_{next_day.isoformat()}",
                    )
                )

                if next_day not in processed_dates:
                    pending_dates.add(next_day)
                trade_id_seq += 1

        final_capital = cash
        total_profit = final_capital - initial_capital
        total_return = (total_profit / initial_capital) if initial_capital != 0 else Decimal("0")

        candle_fetch_issue_count = 0
        if hasattr(self.market_data_provider, "fetch_issue_count"):
            candle_fetch_issue_count = int(getattr(self.market_data_provider, "fetch_issue_count"))

        return BacktestResult(
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            final_capital=final_capital,
            total_profit=total_profit,
            total_return=total_return,
            completed_trades=completed_trades,
            ledger_entries=ledger_entries,
            skipped_signals=skipped_signals,
            open_positions=open_positions,
            weekday_signal_day_count=weekday_signal_day_count,
            total_signal_day_count=total_signal_day_count,
            candle_fetch_issue_count=candle_fetch_issue_count,
        )
