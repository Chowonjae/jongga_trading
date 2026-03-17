from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.models import Signal

FILE_DATE_RE = re.compile(r"jongga_v2_results_(?P<date>\d{8})\.json$")
CODE_RE = re.compile(r'"stock_code"\s*:\s*"(?P<code>\d{6})"')
NAME_RE = re.compile(r'"stock_name"\s*:\s*"(?P<name>[^"]*)"')
TARGET_RE = re.compile(r'"target_price"\s*:\s*"?(?P<value>-?\d+(?:\.\d+)?)"?')
STOP_RE = re.compile(r'"stop_price"\s*:\s*"?(?P<value>-?\d+(?:\.\d+)?)"?')


def _parse_filename_date(path: Path) -> date | None:
    match = FILE_DATE_RE.search(path.name)
    if not match:
        return None
    token = match.group("date")
    return date.fromisoformat(f"{token[0:4]}-{token[4:6]}-{token[6:8]}")


def _to_decimal(value: object, default: Decimal = Decimal("0")) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception:  # noqa: BLE001
        return default


def _normalize_code(value: object) -> str:
    token = str(value or "").strip()
    if len(token) == 6 and token.isdigit():
        return token
    return ""


def _extract_json_signals(content: str, signal_date: date) -> list[Signal]:
    payload = json.loads(content)
    if isinstance(payload, dict):
        candidates = payload.get("signals", [])
    elif isinstance(payload, list):
        candidates = payload
    else:
        candidates = []

    signals: list[Signal] = []
    seen_codes: set[str] = set()
    for row in candidates:
        if not isinstance(row, dict):
            continue
        code = _normalize_code(row.get("stock_code"))
        name = str(row.get("stock_name", "")).strip()
        target_price = _to_decimal(row.get("target_price"))
        stop_price = _to_decimal(row.get("stop_price"))

        if not code or not name:
            continue
        if code in seen_codes:
            continue

        signals.append(
            Signal(
                signal_date=signal_date,
                stock_code=code,
                stock_name=name,
                target_price=target_price,
                stop_price=stop_price,
            )
        )
        seen_codes.add(code)

    return signals


def _extract_regex_signals(content: str, signal_date: date) -> list[Signal]:
    codes = [match.group("code") for match in CODE_RE.finditer(content)]
    names = [match.group("name") for match in NAME_RE.finditer(content)]
    targets = [match.group("value") for match in TARGET_RE.finditer(content)]
    stops = [match.group("value") for match in STOP_RE.finditer(content)]

    count = min(len(codes), len(names))
    if count == 0:
        return []

    signals: list[Signal] = []
    seen_codes: set[str] = set()
    for index in range(count):
        code = _normalize_code(codes[index])
        if not code or code in seen_codes:
            continue

        target = _to_decimal(targets[index]) if index < len(targets) else Decimal("0")
        stop = _to_decimal(stops[index]) if index < len(stops) else Decimal("0")
        signals.append(
            Signal(
                signal_date=signal_date,
                stock_code=code,
                stock_name=names[index],
                target_price=target,
                stop_price=stop,
            )
        )
        seen_codes.add(code)

    return signals


class SignalLoader:
    def __init__(self, signal_dir: Path):
        self.signal_dir = signal_dir

    def _load_file(self, path: Path, signal_date: date) -> list[Signal]:
        content = path.read_text(encoding="utf-8")
        try:
            return _extract_json_signals(content, signal_date)
        except json.JSONDecodeError:
            return _extract_regex_signals(content, signal_date)

    def load_signals(self, start_date: date, end_date: date) -> dict[date, list[Signal]]:
        grouped: dict[date, list[Signal]] = {}
        for path in sorted(self.signal_dir.glob("jongga_v2_results_*.json")):
            signal_date = _parse_filename_date(path)
            if signal_date is None:
                continue
            if signal_date < start_date or signal_date > end_date:
                continue
            grouped[signal_date] = self._load_file(path, signal_date)
        return grouped

    def load_signals_for_date(self, signal_date: date) -> list[Signal]:
        name = f"jongga_v2_results_{signal_date.strftime('%Y%m%d')}.json"
        path = self.signal_dir / name
        if not path.exists():
            return []
        return self._load_file(path, signal_date)
