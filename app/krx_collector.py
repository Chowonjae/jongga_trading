from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from time import sleep
from typing import Any

import requests

from app.signal_loader import SignalLoader

CANDLE_RE = re.compile(
    r'\["(?P<date>\d{8})",\s*(?P<open>-?\d+),\s*(?P<high>-?\d+),\s*(?P<low>-?\d+),\s*(?P<close>-?\d+),\s*(?P<volume>-?\d+)'
)


@dataclass
class KrxFetchIssue:
    stock_code: str
    reason: str
    detail: str


@dataclass
class KrxCandleRow:
    date: date
    stock_code: str
    open: str
    close: str
    source: str = "KRX"


def _fetch_krx_candles(
    *,
    session: requests.Session,
    stock_code: str,
    start_key: str,
    end_key: str,
    timeout_seconds: float,
) -> list[KrxCandleRow]:
    url = (
        "https://api.finance.naver.com/siseJson.naver"
        f"?symbol={stock_code}&requestType=1&startTime={start_key}&endTime={end_key}&timeframe=day"
    )

    response = session.get(url, timeout=timeout_seconds)
    response.raise_for_status()

    rows: list[KrxCandleRow] = []
    for match in CANDLE_RE.finditer(response.text):
        token = match.group("date")
        trading_day = date.fromisoformat(f"{token[0:4]}-{token[4:6]}-{token[6:8]}")
        rows.append(
            KrxCandleRow(
                date=trading_day,
                stock_code=stock_code,
                open=match.group("open"),
                close=match.group("close"),
            )
        )
    return rows


def collect_krx_data(
    *,
    signal_dir: Path,
    output_csv: Path,
    start_date: date,
    end_date: date,
    lookahead_days: int,
    timeout_seconds: float,
    sleep_ms: int,
) -> dict[str, Any]:
    loader = SignalLoader(signal_dir)
    grouped = loader.load_signals(start_date, end_date)

    symbols = sorted({signal.stock_code for signals in grouped.values() for signal in signals})
    start_key = start_date.strftime("%Y%m%d")
    end_key = (end_date + timedelta(days=lookahead_days)).strftime("%Y%m%d")

    rows: list[KrxCandleRow] = []
    issues: list[KrxFetchIssue] = []
    session = requests.Session()

    for stock_code in symbols:
        try:
            fetched = _fetch_krx_candles(
                session=session,
                stock_code=stock_code,
                start_key=start_key,
                end_key=end_key,
                timeout_seconds=timeout_seconds,
            )
            if not fetched:
                issues.append(KrxFetchIssue(stock_code=stock_code, reason="NO_DATA", detail="empty response"))
            rows.extend(fetched)
        except Exception as exc:  # noqa: BLE001
            issues.append(KrxFetchIssue(stock_code=stock_code, reason="FETCH_ERROR", detail=str(exc)))

        if sleep_ms > 0:
            sleep(sleep_ms / 1000)

    unique: dict[tuple[str, str], KrxCandleRow] = {}
    for row in rows:
        unique[(row.date.isoformat(), row.stock_code)] = row

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["date", "stock_code", "open", "close", "source"])
        writer.writeheader()
        for _, row in sorted(unique.items(), key=lambda item: (item[1].date, item[1].stock_code)):
            writer.writerow(
                {
                    "date": row.date.isoformat(),
                    "stock_code": row.stock_code,
                    "open": row.open,
                    "close": row.close,
                    "source": row.source,
                }
            )

    issue_path = output_csv.parent / "candle_fetch_issues.csv"
    with issue_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["stock_code", "reason", "detail"])
        writer.writeheader()
        for issue in issues:
            writer.writerow(
                {
                    "stock_code": issue.stock_code,
                    "reason": issue.reason,
                    "detail": issue.detail,
                }
            )

    return {
        "signal_day_count": len(grouped),
        "symbol_count": len(symbols),
        "row_count": len(unique),
        "issue_count": len(issues),
        "output_csv": str(output_csv),
        "issue_csv": str(issue_path),
    }


def build_joined_market_csv(
    *,
    krx_csv: Path,
    nxt_csv: Path,
    output_csv: Path,
) -> dict[str, Any]:
    krx_map: dict[tuple[str, str], dict[str, str]] = {}
    krx_dates: set[str] = set()

    if krx_csv.exists():
        with krx_csv.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                key = (str(row.get("date") or ""), str(row.get("stock_code") or row.get("ticker") or ""))
                if not key[0] or not key[1]:
                    continue
                krx_map[key] = row
                krx_dates.add(key[0])

    nxt_map: dict[tuple[str, str], dict[str, str]] = {}
    if nxt_csv.exists():
        with nxt_csv.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                key = (str(row.get("date") or ""), str(row.get("stock_code") or ""))
                if not key[0] or not key[1]:
                    continue
                nxt_map[key] = row

    keys = sorted(set(krx_map) | set(nxt_map))
    keys = [key for key in keys if key[0] in krx_dates]

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "date",
                "stock_code",
                "krx_open",
                "krx_close",
                "ats_open",
                "ats_high",
                "ats_low",
                "ats_close",
                "ats_volume",
                "ats_value",
                "ats_market",
                "ats_status",
            ],
        )
        writer.writeheader()

        for day, code in keys:
            krx = krx_map.get((day, code), {})
            nxt = nxt_map.get((day, code), {})
            writer.writerow(
                {
                    "date": day,
                    "stock_code": code,
                    "krx_open": krx.get("open", ""),
                    "krx_close": krx.get("close", ""),
                    "ats_open": nxt.get("ats_open", ""),
                    "ats_high": nxt.get("ats_high", ""),
                    "ats_low": nxt.get("ats_low", ""),
                    "ats_close": nxt.get("ats_close", ""),
                    "ats_volume": nxt.get("ats_volume", ""),
                    "ats_value": nxt.get("ats_value", ""),
                    "ats_market": nxt.get("market", ""),
                    "ats_status": nxt.get("status", ""),
                }
            )

    with_nxt = 0
    for day, code in keys:
        nxt = nxt_map.get((day, code), {})
        if str(nxt.get("status") or "").strip():
            with_nxt += 1

    return {
        "joined_row_count": len(keys),
        "joined_with_nxt_status_count": with_nxt,
        "joined_output_csv": str(output_csv),
    }
