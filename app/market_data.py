from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from app.models import Candle


class MarketDataProvider(Protocol):
    def get_close_price(self, stock_code: str, on_date: date) -> Decimal | None:
        ...

    def get_open_price(self, stock_code: str, on_date: date) -> Decimal | None:
        ...

    def get_next_trading_day(self, stock_code: str, on_date: date) -> date | None:
        ...


def _as_decimal(value: object | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except Exception:  # noqa: BLE001
        return None


def _is_positive(value: Decimal | None) -> bool:
    return value is not None and value > 0


def _bar_to_date(bar: object) -> date | None:
    timestamp = getattr(bar, "time_kst", None) or getattr(bar, "time", None)
    if timestamp is None:
        return None
    if isinstance(timestamp, datetime):
        return timestamp.date()
    if isinstance(timestamp, date):
        return timestamp
    text = str(timestamp)
    try:
        return date.fromisoformat(text[0:10])
    except ValueError:
        return None


class InMemoryMarketDataProvider:
    def __init__(self, candles_by_code: dict[str, list[Candle]]):
        self._candles_by_code: dict[str, list[Candle]] = {}
        self._candle_map: dict[str, dict[date, Candle]] = {}
        self._trading_days: dict[str, list[date]] = {}

        for code, candles in candles_by_code.items():
            ordered = sorted(candles, key=lambda item: item.date)
            self._candles_by_code[code] = ordered
            self._candle_map[code] = {candle.date: candle for candle in ordered}
            self._trading_days[code] = [candle.date for candle in ordered]

    def get_close_price(self, stock_code: str, on_date: date) -> Decimal | None:
        candle = self._candle_map.get(stock_code, {}).get(on_date)
        return candle.close if candle else None

    def get_open_price(self, stock_code: str, on_date: date) -> Decimal | None:
        candle = self._candle_map.get(stock_code, {}).get(on_date)
        return candle.open if candle else None

    def get_next_trading_day(self, stock_code: str, on_date: date) -> date | None:
        for trading_day in self._trading_days.get(stock_code, []):
            if trading_day > on_date:
                return trading_day
        return None


class CsvMarketDataProvider(InMemoryMarketDataProvider):
    @classmethod
    def from_csv(cls, path: Path, *, nxt_only: bool = False) -> "CsvMarketDataProvider":
        candles_by_code: dict[str, list[Candle]] = defaultdict(list)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = set(reader.fieldnames or [])
            rows = list(reader)

        nxt_eligible_codes: set[str] = set()
        if nxt_only:
            if "ats_status" not in fieldnames:
                raise ValueError("nxt_only requires 'ats_status' column in price csv")
            for row in rows:
                code = str(row.get("stock_code") or row.get("ticker") or "").strip()
                status = str(row.get("ats_status") or "").strip().upper()
                if code and status == "OK":
                    nxt_eligible_codes.add(code)

        for row in rows:
            code = str(row.get("stock_code") or row.get("ticker") or "").strip()
            if nxt_only and code not in nxt_eligible_codes:
                continue

            if not code:
                continue
            day_text = str(row.get("date") or "").strip()
            if not day_text:
                continue

            try:
                day = date.fromisoformat(day_text)
            except ValueError:
                continue

            # Buy price source: KRX close.
            close_price = _as_decimal(row.get("krx_close"))
            if close_price is None:
                close_price = _as_decimal(row.get("close"))
            if close_price is None:
                continue

            # Sell price source: max(KRX open, NXT open).
            krx_open = _as_decimal(row.get("krx_open"))
            if krx_open is None:
                krx_open = _as_decimal(row.get("open"))

            ats_status = str(row.get("ats_status") or "").strip().upper()
            ats_open = _as_decimal(row.get("ats_open"))
            nxt_open = ats_open if ats_status == "OK" and _is_positive(ats_open) else None

            candidates: list[Decimal] = []
            if _is_positive(krx_open):
                candidates.append(krx_open)
            if _is_positive(nxt_open):
                candidates.append(nxt_open)

            if candidates:
                sell_open = max(candidates)
            elif krx_open is not None:
                sell_open = krx_open
            else:
                sell_open = Decimal("0")

            candles_by_code[code].append(Candle(date=day, open=sell_open, close=close_price))

        return cls(candles_by_code)


@dataclass
class CandleFetchIssue:
    stock_code: str
    reason: str
    detail: str


class PyKisMarketDataProvider:
    def __init__(self, kis: Any, market: str | None = None, lookahead_days: int = 10):
        self.kis = kis
        self.market = market
        self.lookahead_days = lookahead_days

        self._candles: dict[str, dict[date, Candle]] = defaultdict(dict)
        self._trading_days: dict[str, list[date]] = defaultdict(list)
        self._loaded_range: dict[str, tuple[date, date]] = {}
        self.fetch_issues: list[CandleFetchIssue] = []

    @property
    def fetch_issue_count(self) -> int:
        return len(self.fetch_issues)

    def prefetch(self, stock_codes: list[str], start_date: date, end_date: date) -> None:
        for code in stock_codes:
            self._fetch_range(code, start_date, end_date)

    def _stock(self, stock_code: str) -> Any:
        if self.market:
            return self.kis.stock(stock_code, market=self.market)
        return self.kis.stock(stock_code)

    def _register_candle(self, stock_code: str, candle: Candle) -> None:
        self._candles[stock_code][candle.date] = candle

    def _refresh_trading_days(self, stock_code: str) -> None:
        self._trading_days[stock_code] = sorted(self._candles[stock_code].keys())

    def _fetch_range(self, stock_code: str, start_date: date, end_date: date) -> None:
        if end_date < start_date:
            return
        try:
            stock = self._stock(stock_code)
            chart = stock.daily_chart(start=start_date, end=end_date, period="day", adjust=False)
            bars = getattr(chart, "bars", None) or []
            if not bars:
                self.fetch_issues.append(
                    CandleFetchIssue(stock_code=stock_code, reason="NO_BARS", detail=f"{start_date}..{end_date}")
                )
                return

            for bar in bars:
                bar_date = _bar_to_date(bar)
                open_price = _as_decimal(getattr(bar, "open", None))
                close_price = _as_decimal(getattr(bar, "close", None))
                if bar_date is None or open_price is None or close_price is None:
                    continue

                self._register_candle(
                    stock_code,
                    Candle(date=bar_date, open=open_price, close=close_price),
                )

            self._refresh_trading_days(stock_code)
            current = self._loaded_range.get(stock_code)
            if current is None:
                self._loaded_range[stock_code] = (start_date, end_date)
            else:
                self._loaded_range[stock_code] = (min(current[0], start_date), max(current[1], end_date))
        except Exception as exc:  # noqa: BLE001
            self.fetch_issues.append(
                CandleFetchIssue(stock_code=stock_code, reason="FETCH_ERROR", detail=str(exc))
            )

    def _ensure_covered(self, stock_code: str, target_date: date) -> None:
        loaded = self._loaded_range.get(stock_code)
        if loaded and loaded[0] <= target_date <= loaded[1]:
            return

        start = target_date - timedelta(days=45)
        end = target_date + timedelta(days=max(self.lookahead_days, 10))
        self._fetch_range(stock_code, start, end)

    def get_close_price(self, stock_code: str, on_date: date) -> Decimal | None:
        self._ensure_covered(stock_code, on_date)
        candle = self._candles.get(stock_code, {}).get(on_date)
        return candle.close if candle else None

    def get_open_price(self, stock_code: str, on_date: date) -> Decimal | None:
        self._ensure_covered(stock_code, on_date)
        candle = self._candles.get(stock_code, {}).get(on_date)
        return candle.open if candle else None

    def get_next_trading_day(self, stock_code: str, on_date: date) -> date | None:
        self._ensure_covered(stock_code, on_date)
        probe_end = on_date + timedelta(days=self.lookahead_days)
        self._fetch_range(stock_code, on_date, probe_end)

        for trading_day in self._trading_days.get(stock_code, []):
            if trading_day > on_date:
                return trading_day

        # One extra wider probe before deciding missing.
        probe_end = on_date + timedelta(days=self.lookahead_days * 3)
        self._fetch_range(stock_code, on_date, probe_end)
        for trading_day in self._trading_days.get(stock_code, []):
            if trading_day > on_date:
                return trading_day

        return None


def create_kis_client(secret_path: Path, virtual_secret_path: Path | None = None) -> Any:
    from pykis import KisAuth, PyKis

    if virtual_secret_path:
        return PyKis(
            KisAuth.load(str(secret_path)),
            KisAuth.load(str(virtual_secret_path)),
            keep_token=True,
        )
    return PyKis(KisAuth.load(str(secret_path)), keep_token=True)
