# Jongga Trading

Signal-based close-betting backtester and live trading service implementation.

## Scope implemented

- Backtest engine (D-day close buy, next trading day open sell)
- Signal parsing (`json.loads` first, regex fallback)
- Output contracts
  - `ledger.csv`
  - `trades.csv`
  - `daily_win_rate.csv`
  - `skipped_signals.csv`
  - `summary.json`
- `python-kis` integration
  - auth via `KisAuth.load` and `PyKis(..., keep_token=True)`
  - quote via `stock.quote()`
  - daily candles via `stock.daily_chart(start=..., end=..., period="day", adjust=False)`
  - order via `stock.buy(...)`, `stock.sell(...)`
- Live reliability requirements
  - idempotent buy key `(signal_date, stock_code)`
  - restart recovery from state file
  - order request/response audit logging

## Structure

- `app/config.py`
- `app/models.py`
- `app/signal_loader.py`
- `app/market_data.py`
- `app/backtester.py`
- `app/ledger_store.py`
- `app/reporter.py`
- `app/live_trader.py`
- `app/nxt_collector.py`
- `app/cli.py`

## Run

### 1) Backtest with python-kis

```bash
python -m app backtest \
  --config configs/backtest.example.json \
  --secret-path /absolute/path/to/secret.json
```

### 2) Backtest with local csv prices (no python-kis)

```bash
python -m app backtest \
  --start-date 2026-01-15 \
  --end-date 2026-03-12 \
  --initial-capital 100000 \
  --signal-dir /path/to/ticker_info \
  --output-dir /path/to/output \
  --price-csv /path/to/price_rows.csv
```

CSV columns must include: `date`, `stock_code` (or `ticker`), `open`, `close`.

To trade only NXT-eligible symbols in CSV mode, add:

```bash
--csv-nxt-only
```

This requires `ats_status` in CSV (typically joined CSV from `collect-backtest`).

### 3) Live buy cycle

```bash
python -m app live-buy --config configs/live.example.json --dry-run
```

### 4) Live sell cycle

```bash
python -m app live-sell --config configs/live.example.json --dry-run
```

### 5) Collect Backtest Data (NXT + KRX + Joined)

```bash
python -m app collect-backtest \
  --signal-dir data/backtest/ticker_info \
  --nxt-csv data/raw/candles_nxt.csv \
  --krx-csv data/raw/candles_regular.csv \
  --joined-csv data/raw/candles_krx_nxt_joined.csv
```

## Use Local `python-kis` Source (No `PYTHONPATH`)

If you want this service to load `pykis` from local source path (for custom edits),
install local repository in editable mode into this project's virtual environment.

Target local source path:

```text
/Users/violet/pykis/python-kis
```

### Steps

1. Move into this project directory.
2. Remove installed `python-kis` package from `.venv`.
3. Install local source in editable mode.
4. Verify import path is from local source.

```bash
cd /Users/violet/jongga_trading
./.venv/bin/pip uninstall -y python-kis
./.venv/bin/pip install -e /Users/violet/pykis/python-kis
./.venv/bin/python -c "import pykis; print(pykis.__file__)"
```

Expected output example:

```text
/Users/violet/pykis/python-kis/pykis/__init__.py
```

This means app runtime imports your local `pykis` source, and you do not need to pass `PYTHONPATH` every run.

### Run After Setup

```bash
./.venv/bin/python -m app live-buy --config configs/live.example.json --dry-run
./.venv/bin/python -m app live-sell --config configs/live.example.json --dry-run
```

### Rollback to Published Package

If you want to stop using local source and return to released package:

```bash
cd /Users/violet/jongga_trading
./.venv/bin/pip uninstall -y python-kis
./.venv/bin/pip install python-kis
./.venv/bin/python -c "import pykis; print(pykis.__file__)"
```

Expected output should point to `.venv/.../site-packages/pykis/__init__.py`.

## Notes

- Live buy logic applies only after configured buy start time (default `16:00`, Asia/Seoul).
- Live sell logic starts at `08:00`.
  - `08:00` to `<09:00`: sell if `current_price >= target_price`
  - `09:00` to `09:01`: force-liquidate remaining positions
  - any time after `08:00`: sell immediately if `current_price < stop_price`
- For NXT preference, this implementation maps to policy-driven order condition (`buy_condition`), defaulting to `"after"`.

## Tests

```bash
python -m unittest discover -s tests -v
```
