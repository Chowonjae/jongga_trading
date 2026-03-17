from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal


def _parse_date(value: str, field_name: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD, got: {value}") from exc


def _parse_time(value: str, field_name: str) -> time:
    try:
        return time.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be HH:MM[:SS], got: {value}") from exc


def _parse_decimal(value: Any, field_name: str) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"{field_name} must be numeric, got: {value}") from exc


@dataclass(frozen=True)
class BacktestConfig:
    signal_dir: Path
    output_dir: Path
    start_date: date
    end_date: date
    initial_capital: Decimal
    secret_path: Path | None = None
    virtual_secret_path: Path | None = None
    market: str | None = None
    lookahead_days: int = 10

    @classmethod
    def from_json(cls, path: Path) -> "BacktestConfig":
        payload = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_dict(payload)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "BacktestConfig":
        config = cls(
            signal_dir=Path(payload.get("signal_dir", "data/backtest/ticker_info")),
            output_dir=Path(payload.get("output_dir", "data/backtest/signal_backtest")),
            start_date=_parse_date(payload["start_date"], "start_date"),
            end_date=_parse_date(payload["end_date"], "end_date"),
            initial_capital=_parse_decimal(payload.get("initial_capital", "10000000"), "initial_capital"),
            secret_path=Path(payload["secret_path"]) if payload.get("secret_path") else None,
            virtual_secret_path=Path(payload["virtual_secret_path"]) if payload.get("virtual_secret_path") else None,
            market=payload.get("market"),
            lookahead_days=int(payload.get("lookahead_days", 10)),
        )
        if config.end_date < config.start_date:
            raise ValueError("end_date must be on or after start_date")
        return config


@dataclass(frozen=True)
class LiveSchedule:
    buy_start_time: time = time(16, 0)
    sell_start_time: time = time(8, 0)
    sell_target_end_time: time = time(9, 0)
    force_liquidate_end_time: time = time(9, 1)


@dataclass(frozen=True)
class LiveOrderPolicy:
    buy_order_type: Literal["market", "limit"] = "market"
    sell_order_type: Literal["market", "limit"] = "market"
    buy_quantity_per_signal: int = 1
    buy_condition: str | None = "after"
    sell_condition: str | None = None
    retry_count: int = 2
    retry_delay_seconds: float = 1.0
    timeout_seconds: float = 4.0
    cancel_on_timeout: bool = True
    max_slippage_ratio: Decimal = Decimal("0.02")
    nxt_preferred: bool = True


@dataclass(frozen=True)
class LiveConfig:
    signal_dir: Path = Path("data/backtest/ticker_info")
    state_path: Path = Path("data/state/live_state.json")
    audit_log_path: Path = Path("data/state/order_audit_log.jsonl")
    secret_path: Path = Path("secret.json")
    virtual_secret_path: Path | None = None
    market: str | None = None
    timezone: str = "Asia/Seoul"
    dry_run: bool = False
    schedule: LiveSchedule = field(default_factory=LiveSchedule)
    policy: LiveOrderPolicy = field(default_factory=LiveOrderPolicy)

    @classmethod
    def from_json(cls, path: Path) -> "LiveConfig":
        payload = json.loads(path.read_text(encoding="utf-8"))
        schedule_payload = payload.get("schedule", {})
        policy_payload = payload.get("policy", {})
        return cls(
            signal_dir=Path(payload.get("signal_dir", "data/backtest/ticker_info")),
            state_path=Path(payload.get("state_path", "data/state/live_state.json")),
            audit_log_path=Path(payload.get("audit_log_path", "data/state/order_audit_log.jsonl")),
            secret_path=Path(payload.get("secret_path", "secret.json")),
            virtual_secret_path=Path(payload["virtual_secret_path"]) if payload.get("virtual_secret_path") else None,
            market=payload.get("market"),
            timezone=payload.get("timezone", "Asia/Seoul"),
            dry_run=bool(payload.get("dry_run", False)),
            schedule=LiveSchedule(
                buy_start_time=_parse_time(schedule_payload.get("buy_start_time", "16:00"), "schedule.buy_start_time"),
                sell_start_time=_parse_time(schedule_payload.get("sell_start_time", "08:00"), "schedule.sell_start_time"),
                sell_target_end_time=_parse_time(
                    schedule_payload.get("sell_target_end_time", "09:00"),
                    "schedule.sell_target_end_time",
                ),
                force_liquidate_end_time=_parse_time(
                    schedule_payload.get("force_liquidate_end_time", "09:01"),
                    "schedule.force_liquidate_end_time",
                ),
            ),
            policy=LiveOrderPolicy(
                buy_order_type=policy_payload.get("buy_order_type", "market"),
                sell_order_type=policy_payload.get("sell_order_type", "market"),
                buy_quantity_per_signal=int(policy_payload.get("buy_quantity_per_signal", 1)),
                buy_condition=policy_payload.get("buy_condition", "after"),
                sell_condition=policy_payload.get("sell_condition"),
                retry_count=int(policy_payload.get("retry_count", 2)),
                retry_delay_seconds=float(policy_payload.get("retry_delay_seconds", 1.0)),
                timeout_seconds=float(policy_payload.get("timeout_seconds", 4.0)),
                cancel_on_timeout=bool(policy_payload.get("cancel_on_timeout", True)),
                max_slippage_ratio=_parse_decimal(
                    policy_payload.get("max_slippage_ratio", "0.02"),
                    "policy.max_slippage_ratio",
                ),
                nxt_preferred=bool(policy_payload.get("nxt_preferred", True)),
            ),
        )


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
