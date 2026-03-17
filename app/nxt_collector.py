from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from time import sleep
from typing import Any

import requests

from app.signal_loader import SignalLoader


@dataclass
class NxtFetchResult:
    date: date
    stock_code: str
    stock_name: str
    ats_open: str
    ats_high: str
    ats_low: str
    ats_close: str
    ats_volume: str
    ats_value: str
    market: str
    updated_time: str
    source: str
    status: str
    error: str


def infer_signal_date_range(signal_dir: Path) -> tuple[date, date]:
    tokens: list[date] = []
    for path in signal_dir.glob("jongga_v2_results_*.json"):
        stem = path.stem
        token = stem.rsplit("_", 1)[-1]
        if len(token) != 8 or not token.isdigit():
            continue
        tokens.append(date.fromisoformat(f"{token[0:4]}-{token[4:6]}-{token[6:8]}"))

    if not tokens:
        raise ValueError(f"no signal files found in: {signal_dir}")

    return min(tokens), max(tokens)


def _fetch_nxt_snapshot(
    *,
    session: requests.Session,
    stock_code: str,
    stock_name: str,
    trading_day: date,
    timeout_seconds: float,
) -> NxtFetchResult:
    body = {
        "pageIndex": "1",
        "pageUnit": "100",
        "scAggDd": trading_day.strftime("%Y%m%d"),
        "scMktId": "",
        "searchKeyword": stock_code,
    }

    try:
        response = session.post(
            "https://www.nextrade.co.kr/brdinfoTime/brdinfoTimeList.do",
            data=body,
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()

        rows = payload.get("brdinfoTimeList") or []
        if not rows:
            return NxtFetchResult(
                date=trading_day,
                stock_code=stock_code,
                stock_name=stock_name,
                ats_open="",
                ats_high="",
                ats_low="",
                ats_close="",
                ats_volume="",
                ats_value="",
                market="",
                updated_time=str(payload.get("setTime") or ""),
                source="NXT",
                status="NO_DATA",
                error="",
            )

        row = rows[0]
        return NxtFetchResult(
            date=trading_day,
            stock_code=stock_code,
            stock_name=stock_name,
            ats_open=str(row.get("oppr", "")),
            ats_high=str(row.get("hgpr", "")),
            ats_low=str(row.get("lwpr", "")),
            ats_close=str(row.get("curPrc", "")),
            ats_volume=str(row.get("accTdQty", "")),
            ats_value=str(row.get("accTrval", "")),
            market=str(row.get("mktNm", "")),
            updated_time=str(payload.get("setTime") or ""),
            source="NXT",
            status="OK",
            error="",
        )
    except Exception as exc:  # noqa: BLE001
        return NxtFetchResult(
            date=trading_day,
            stock_code=stock_code,
            stock_name=stock_name,
            ats_open="",
            ats_high="",
            ats_low="",
            ats_close="",
            ats_volume="",
            ats_value="",
            market="",
            updated_time="",
            source="NXT",
            status="ERROR",
            error=str(exc),
        )


def collect_nxt_data(
    *,
    signal_dir: Path,
    output_csv: Path,
    start_date: date,
    end_date: date,
    timeout_seconds: float,
    sleep_ms: int,
) -> dict[str, Any]:
    loader = SignalLoader(signal_dir)
    grouped = loader.load_signals(start_date, end_date)

    targets: list[tuple[date, str, str]] = []
    seen: set[tuple[date, str]] = set()
    for day in sorted(grouped.keys()):
        for signal in grouped[day]:
            key = (day, signal.stock_code)
            if key in seen:
                continue
            seen.add(key)
            targets.append((day, signal.stock_code, signal.stock_name))

    output_csv.parent.mkdir(parents=True, exist_ok=True)

    rows: list[NxtFetchResult] = []
    session = requests.Session()
    for day, code, name in targets:
        rows.append(
            _fetch_nxt_snapshot(
                session=session,
                stock_code=code,
                stock_name=name,
                trading_day=day,
                timeout_seconds=timeout_seconds,
            )
        )
        if sleep_ms > 0:
            sleep(sleep_ms / 1000)

    with output_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "date",
                "stock_code",
                "stock_name",
                "ats_open",
                "ats_high",
                "ats_low",
                "ats_close",
                "ats_volume",
                "ats_value",
                "market",
                "updated_time",
                "source",
                "status",
                "error",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "date": row.date.isoformat(),
                    "stock_code": row.stock_code,
                    "stock_name": row.stock_name,
                    "ats_open": row.ats_open,
                    "ats_high": row.ats_high,
                    "ats_low": row.ats_low,
                    "ats_close": row.ats_close,
                    "ats_volume": row.ats_volume,
                    "ats_value": row.ats_value,
                    "market": row.market,
                    "updated_time": row.updated_time,
                    "source": row.source,
                    "status": row.status,
                    "error": row.error,
                }
            )

    ok_count = len([row for row in rows if row.status == "OK"])
    no_data_count = len([row for row in rows if row.status == "NO_DATA"])
    error_count = len([row for row in rows if row.status == "ERROR"])

    return {
        "signal_day_count": len(grouped),
        "target_count": len(targets),
        "ok_count": ok_count,
        "no_data_count": no_data_count,
        "error_count": error_count,
        "output_csv": str(output_csv),
    }
