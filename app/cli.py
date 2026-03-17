from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from app.backtester import SignalBacktester
from app.config import BacktestConfig, LiveConfig
from app.ledger_store import write_ledger, write_skipped_signals, write_trades
from app.live_trader import LiveTrader
from app.market_data import (
    CsvMarketDataProvider,
    PyKisMarketDataProvider,
    create_kis_client,
)
from app.krx_collector import build_joined_market_csv, collect_krx_data
from app.nxt_collector import collect_nxt_data, infer_signal_date_range
from app.reporter import build_daily_win_rate_rows, build_summary, write_daily_win_rate, write_summary
from app.signal_loader import SignalLoader


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _parse_decimal(value: str) -> Decimal:
    return Decimal(value)


def _build_backtest_config(args: argparse.Namespace) -> BacktestConfig:
    if args.config:
        config = BacktestConfig.from_json(Path(args.config))
    else:
        if not args.start_date or not args.end_date:
            raise ValueError("start_date and end_date are required when --config is not used")
        config = BacktestConfig(
            signal_dir=Path(args.signal_dir or "data/backtest/ticker_info"),
            output_dir=Path(args.output_dir or "data/backtest/signal_backtest"),
            start_date=_parse_date(args.start_date),
            end_date=_parse_date(args.end_date),
            initial_capital=_parse_decimal(args.initial_capital or "10000000"),
            secret_path=Path(args.secret_path) if args.secret_path else None,
            virtual_secret_path=Path(args.virtual_secret_path) if args.virtual_secret_path else None,
            market=args.market,
            lookahead_days=args.lookahead_days,
        )

    if args.start_date:
        config = replace(config, start_date=_parse_date(args.start_date))
    if args.end_date:
        config = replace(config, end_date=_parse_date(args.end_date))
    if args.initial_capital:
        config = replace(config, initial_capital=_parse_decimal(args.initial_capital))
    if args.signal_dir:
        config = replace(config, signal_dir=Path(args.signal_dir))
    if args.output_dir:
        config = replace(config, output_dir=Path(args.output_dir))
    if args.secret_path:
        config = replace(config, secret_path=Path(args.secret_path))
    if args.virtual_secret_path:
        config = replace(config, virtual_secret_path=Path(args.virtual_secret_path))
    if args.market:
        config = replace(config, market=args.market)
    if args.lookahead_days:
        config = replace(config, lookahead_days=args.lookahead_days)

    if config.end_date < config.start_date:
        raise ValueError("end_date must be on or after start_date")
    return config


def _run_backtest(args: argparse.Namespace) -> None:
    config = _build_backtest_config(args)
    signal_loader = SignalLoader(config.signal_dir)

    if args.csv_nxt_only and not args.price_csv:
        raise ValueError("--csv-nxt-only requires --price-csv")

    if args.price_csv:
        market_data_provider = CsvMarketDataProvider.from_csv(
            Path(args.price_csv),
            nxt_only=bool(args.csv_nxt_only),
        )
    else:
        if config.secret_path is None:
            raise ValueError("secret_path is required when using python-kis market data")
        kis = create_kis_client(config.secret_path, config.virtual_secret_path)
        market_data_provider = PyKisMarketDataProvider(
            kis,
            market=config.market,
            lookahead_days=config.lookahead_days,
        )

    backtester = SignalBacktester(signal_loader=signal_loader, market_data_provider=market_data_provider)
    result = backtester.run(
        start_date=config.start_date,
        end_date=config.end_date,
        initial_capital=config.initial_capital,
        lookahead_days=config.lookahead_days,
    )

    output_dir = config.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    ledger_path = output_dir / "ledger.csv"
    trades_path = output_dir / "trades.csv"
    skipped_path = output_dir / "skipped_signals.csv"
    daily_win_rate_path = output_dir / "daily_win_rate.csv"
    summary_path = output_dir / "summary.json"

    write_ledger(ledger_path, result.ledger_entries)
    write_trades(trades_path, result.completed_trades)
    write_skipped_signals(skipped_path, result.skipped_signals)

    daily_rows = build_daily_win_rate_rows(result.completed_trades)
    write_daily_win_rate(daily_win_rate_path, daily_rows)

    summary = build_summary(
        result,
        ledger_path=ledger_path,
        trades_path=trades_path,
        skipped_signals_path=skipped_path,
        daily_win_rate_path=daily_win_rate_path,
    )
    write_summary(summary_path, summary)

    print(json.dumps(summary, ensure_ascii=False, indent=2))


def _run_live(args: argparse.Namespace, mode: str) -> None:
    config = LiveConfig.from_json(Path(args.config))
    if args.dry_run:
        config = replace(config, dry_run=True)

    signal_loader = SignalLoader(config.signal_dir)
    kis = create_kis_client(config.secret_path, config.virtual_secret_path)
    market_data_provider = PyKisMarketDataProvider(
        kis,
        market=config.market,
        lookahead_days=10,
    )

    trader = LiveTrader(
        config=config,
        signal_loader=signal_loader,
        market_data_provider=market_data_provider,
        kis_client=kis,
    )

    now = datetime.fromisoformat(args.now) if args.now else None
    if mode == "buy":
        result = trader.run_buy_cycle(now=now)
    else:
        result = trader.run_sell_cycle(now=now)

    print(json.dumps(result, ensure_ascii=False, indent=2))


def _resolve_date_range(signal_dir: Path, start_date: str | None, end_date: str | None) -> tuple[date, date]:
    if start_date and end_date:
        start = _parse_date(start_date)
        end = _parse_date(end_date)
    else:
        start, end = infer_signal_date_range(signal_dir)
        if start_date:
            start = _parse_date(start_date)
        if end_date:
            end = _parse_date(end_date)

    if end < start:
        raise ValueError("end_date must be on or after start_date")
    return start, end


def _run_collect_backtest(args: argparse.Namespace) -> None:
    signal_dir = Path(args.signal_dir)
    start_date, end_date = _resolve_date_range(signal_dir, args.start_date, args.end_date)

    nxt_csv = Path(args.nxt_csv)
    krx_csv = Path(args.krx_csv)
    joined_csv = Path(args.joined_csv)

    nxt_summary = collect_nxt_data(
        signal_dir=signal_dir,
        output_csv=nxt_csv,
        start_date=start_date,
        end_date=end_date,
        timeout_seconds=float(args.nxt_timeout_seconds),
        sleep_ms=int(args.nxt_sleep_ms),
    )

    krx_summary = collect_krx_data(
        signal_dir=signal_dir,
        output_csv=krx_csv,
        start_date=start_date,
        end_date=end_date,
        lookahead_days=int(args.lookahead_days),
        timeout_seconds=float(args.krx_timeout_seconds),
        sleep_ms=int(args.krx_sleep_ms),
    )

    joined_summary = build_joined_market_csv(
        krx_csv=krx_csv,
        nxt_csv=nxt_csv,
        output_csv=joined_csv,
    )

    summary = {
        "mode": "collect-backtest",
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "nxt": nxt_summary,
        "krx": krx_summary,
        "joined": joined_summary,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Jongga signal backtest and live service")
    subparsers = parser.add_subparsers(dest="command", required=True)

    backtest = subparsers.add_parser("backtest", help="run signal-based backtest")
    backtest.add_argument("--config", type=str, help="backtest config json path")
    backtest.add_argument("--start-date", type=str, help="start date YYYY-MM-DD")
    backtest.add_argument("--end-date", type=str, help="end date YYYY-MM-DD")
    backtest.add_argument("--initial-capital", type=str, help="initial capital")
    backtest.add_argument("--signal-dir", type=str, help="signal json directory")
    backtest.add_argument("--output-dir", type=str, help="output directory")
    backtest.add_argument("--secret-path", type=str, help="pykis secret.json path")
    backtest.add_argument("--virtual-secret-path", type=str, help="pykis virtual secret path")
    backtest.add_argument("--market", type=str, help="market override")
    backtest.add_argument("--lookahead-days", type=int, default=10, help="lookahead for next trading day")
    backtest.add_argument(
        "--price-csv",
        type=str,
        help="optional csv market data path; when set, python-kis is not used",
    )
    backtest.add_argument(
        "--csv-nxt-only",
        action="store_true",
        help="csv mode only: trade only stocks that have ats_status=OK in price csv",
    )

    live_buy = subparsers.add_parser("live-buy", help="run buy cycle")
    live_buy.add_argument("--config", required=True, type=str, help="live config json path")
    live_buy.add_argument("--dry-run", action="store_true", help="run without real order placement")
    live_buy.add_argument("--now", type=str, help="override now timestamp (ISO8601)")

    live_sell = subparsers.add_parser("live-sell", help="run sell cycle")
    live_sell.add_argument("--config", required=True, type=str, help="live config json path")
    live_sell.add_argument("--dry-run", action="store_true", help="run without real order placement")
    live_sell.add_argument("--now", type=str, help="override now timestamp (ISO8601)")

    collect_backtest = subparsers.add_parser(
        "collect-backtest",
        help="collect NXT + KRX data and refresh joined csv",
    )
    collect_backtest.add_argument(
        "--signal-dir",
        type=str,
        default="data/backtest/ticker_info",
        help="signal json directory",
    )
    collect_backtest.add_argument(
        "--nxt-csv",
        type=str,
        default="data/raw/candles_nxt.csv",
        help="nxt output csv path",
    )
    collect_backtest.add_argument(
        "--krx-csv",
        type=str,
        default="data/raw/candles_regular.csv",
        help="krx output csv path",
    )
    collect_backtest.add_argument(
        "--joined-csv",
        type=str,
        default="data/raw/candles_krx_nxt_joined.csv",
        help="joined output csv path",
    )
    collect_backtest.add_argument("--start-date", type=str, help="start date YYYY-MM-DD")
    collect_backtest.add_argument("--end-date", type=str, help="end date YYYY-MM-DD")
    collect_backtest.add_argument(
        "--lookahead-days",
        type=int,
        default=14,
        help="extra days to fetch after end-date for KRX data",
    )
    collect_backtest.add_argument(
        "--nxt-timeout-seconds",
        type=float,
        default=20.0,
        help="NXT request timeout",
    )
    collect_backtest.add_argument(
        "--krx-timeout-seconds",
        type=float,
        default=20.0,
        help="KRX request timeout",
    )
    collect_backtest.add_argument(
        "--nxt-sleep-ms",
        type=int,
        default=80,
        help="delay between NXT requests",
    )
    collect_backtest.add_argument(
        "--krx-sleep-ms",
        type=int,
        default=80,
        help="delay between KRX requests",
    )

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "backtest":
        _run_backtest(args)
    elif args.command == "live-buy":
        _run_live(args, mode="buy")
    elif args.command == "live-sell":
        _run_live(args, mode="sell")
    elif args.command == "collect-backtest":
        _run_collect_backtest(args)
    else:
        raise ValueError(f"unsupported command: {args.command}")


if __name__ == "__main__":
    main()
