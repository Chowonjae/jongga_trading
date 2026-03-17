# Backtest Execution A to Z (CSV vs KIS)

이 문서는 현재 코드 기준으로 `python -m app backtest` 실행 시 내부 로직이 어떻게 흘러가는지,  
`CSV 기반 백테스트`와 `KIS(python-kis) 기반 백테스트`를 A부터 Z까지 순서대로 정리한 문서입니다.

## 1. 공통 진입점

1. 엔트리포인트 진입  
   - 파일: `app/__main__.py`
   - `main()` 호출
2. CLI 파싱  
   - 파일: `app/cli.py`
   - `build_parser()`로 `backtest` 서브커맨드 인자 파싱
3. 백테스트 실행 함수 호출  
   - 파일: `app/cli.py`
   - `main()` -> `_run_backtest(args)`
4. 백테스트 설정 구성  
   - 파일: `app/cli.py`
   - `_build_backtest_config(args)`  
   - `--config`가 있으면 `BacktestConfig.from_json()` 사용, 없으면 CLI 인자로 직접 생성
   - 날짜/초기자본/경로 검증 후 `BacktestConfig` 확정
5. 시그널 로더 준비  
   - 파일: `app/cli.py`, `app/signal_loader.py`
   - `SignalLoader(config.signal_dir)` 생성

이후 6번에서 `--price-csv` 유무에 따라 경로가 분기됩니다.

---

## 2. CSV 기반 백테스트 로직 (A to Z)

조건: `--price-csv <csv경로>`를 넘긴 경우

### A. 데이터 공급자 생성

6. CSV 마켓데이터 공급자 생성  
   - 파일: `app/cli.py`
   - `_run_backtest()` 내부에서 `CsvMarketDataProvider.from_csv(Path(args.price_csv))` 호출

7. CSV 로드 및 인메모리 캔들 생성  
   - 파일: `app/market_data.py`
   - `CsvMarketDataProvider.from_csv()`가 전체 CSV를 읽어 `candles_by_code` 구성
   - 각 row 처리 규칙:
     - 종목코드: `stock_code` 또는 `ticker`
     - 날짜: `date`
     - 매수가(종가): `krx_close` 우선, 없으면 `close`
     - 매도가(익일 시가): `max(krx_open, nxt_open)` 규칙  
       - `krx_open`: `krx_open` 우선, 없으면 `open`  
       - `nxt_open`: `ats_status == "OK"`이고 `ats_open > 0`일 때만 후보 포함
   - 결과적으로 `Candle(date, open=sell_open, close=buy_close)`로 저장

### B. 백테스트 엔진 실행

8. 백테스터 생성  
   - 파일: `app/cli.py`
   - `SignalBacktester(signal_loader, market_data_provider)`

9. 백테스트 실행  
   - 파일: `app/cli.py`
   - `SignalBacktester.run(start_date, end_date, initial_capital, lookahead_days)`

10. 시그널 로드  
    - 파일: `app/backtester.py`, `app/signal_loader.py`
    - `signal_loader.load_signals(start_date, end_date)` 호출
    - 파일 패턴 `jongga_v2_results_YYYYMMDD.json`만 읽음
    - 파싱 순서: JSON 파싱 시도 -> 실패 시 regex fallback

11. 사전 prefetch 시도  
    - 파일: `app/backtester.py`
    - `provider.prefetch(...)`가 있으면 호출
    - CSV 공급자는 `prefetch`가 없으므로 실제 동작 없음

12. 날짜 루프 + 포지션 청산/진입  
    - 파일: `app/backtester.py`
    - 각 거래일 처리:
      - 기존 포지션 청산: `get_open_price(종목, 당일)` 사용
      - 신규 진입: `get_close_price(종목, 시그널일)` 사용
      - 익일 매도일 결정: `get_next_trading_day(종목, 시그널일)` 사용
      - 수량 산정: 당일 가용 현금 균등배분 후 `floor`
      - 거래/스킵 사유 누적

13. 결과 집계  
    - 파일: `app/backtester.py`
    - `BacktestResult` 생성 (`final_capital`, `completed_trades`, `skipped_signals` 등)

### C. 산출물 생성

14. 출력 디렉토리 생성  
    - 파일: `app/cli.py`
    - `config.output_dir.mkdir(parents=True, exist_ok=True)`

15. CSV/JSON 파일 쓰기  
    - 파일: `app/cli.py`, `app/ledger_store.py`, `app/reporter.py`
    - `ledger.csv`
    - `trades.csv`
    - `skipped_signals.csv`
    - `daily_win_rate.csv`
    - `summary.json`

16. 콘솔 요약 출력  
    - 파일: `app/cli.py`
    - `print(json.dumps(summary, ensure_ascii=False, indent=2))`

---

## 3. KIS 기반 백테스트 로직 (A to Z)

조건: `--price-csv`를 넘기지 않은 경우

### A. KIS 클라이언트 및 공급자 생성

6. 시크릿 체크  
   - 파일: `app/cli.py`
   - `config.secret_path`가 없으면 예외 발생

7. KIS 클라이언트 생성  
   - 파일: `app/cli.py`, `app/market_data.py`
   - `create_kis_client(secret_path, virtual_secret_path)`
   - `virtual_secret_path`가 있으면 `PyKis(real_auth, virtual_auth, keep_token=True)`, 없으면 `PyKis(real_auth, keep_token=True)`

8. KIS 마켓데이터 공급자 생성  
   - 파일: `app/cli.py`, `app/market_data.py`
   - `PyKisMarketDataProvider(kis, market=config.market, lookahead_days=config.lookahead_days)`

### B. 백테스트 엔진 실행

9. 백테스터 생성/실행  
   - 파일: `app/cli.py`, `app/backtester.py`
   - `SignalBacktester(...).run(...)`

10. 시그널 로드  
    - CSV 방식과 동일

11. 사전 prefetch 수행  
    - 파일: `app/backtester.py`, `app/market_data.py`
    - `PyKisMarketDataProvider.prefetch(symbols, start_date, end_date+lookahead)` 호출
    - 종목별 `_fetch_range()`로 KIS `daily_chart(...)` 요청
    - 받은 bar를 내부 캔들 캐시에 등록

12. 날짜 루프 + 포지션 청산/진입  
    - 파일: `app/backtester.py`
    - 로직 자체는 CSV 방식과 동일
    - 차이점은 가격 조회 소스:
      - `get_close_price()`, `get_open_price()`, `get_next_trading_day()`가 필요 시 `_ensure_covered()`를 통해 KIS 추가 조회 수행

13. 결과 집계  
    - CSV 방식과 동일
    - 단, `PyKisMarketDataProvider.fetch_issues` 개수가 `candle_fetch_issue_count`에 반영됨

### C. 산출물 생성

14~16. 출력 파일 생성/요약 출력  
   - CSV 방식과 동일 (`ledger.csv`, `trades.csv`, `skipped_signals.csv`, `daily_win_rate.csv`, `summary.json`)

---

## 4. 두 방식의 핵심 차이점

| 구분 | CSV 기반 백테스트 | KIS 기반 백테스트 |
|---|---|---|
| 실행 분기 조건 | `--price-csv` 사용 | `--price-csv` 미사용 |
| 가격 데이터 소스 | 로컬 CSV | KIS API(`daily_chart`) |
| 인증 필요 여부 | 불필요 | `secret_path` 필수 (`virtual_secret_path` 선택) |
| NXT 반영 방식 | CSV 컬럼(`ats_open`, `ats_status`)로 직접 반영 | 현재 코드상 NXT 조인 없음 (KIS 차트 값 사용) |
| 매수 가격 | `krx_close`(없으면 `close`) | KIS 일봉 `close` |
| 매도 가격 | `max(krx_open, nxt_open)` 규칙 | KIS 일봉 `open` |
| 성능/재현성 | 빠르고 재현성 높음(고정 데이터) | 실행 시점/조회 상태에 영향 가능 |
| 실패 포인트 | CSV 파일 없음/컬럼 불일치 | 모듈 미설치, 인증 오류, API/네트워크 오류 |
| `candle_fetch_issue_count` | 보통 0 | API 조회 이슈 수 반영 |

---

## 5. 실행 커맨드 예시

### CSV 기반

```bash
python -m app backtest \
  --start-date 2026-01-15 \
  --end-date 2026-03-12 \
  --initial-capital 100000 \
  --signal-dir data/backtest/ticker_info \
  --output-dir data/backtest/signal_backtest \
  --price-csv data/raw/candles_krx_nxt_joined.csv
```

### KIS 기반

```bash
python -m app backtest \
  --config configs/backtest.example.json \
  --secret-path secret.json \
  --virtual-secret-path virtual_secret.json
```

참고: 백테스트(`backtest`)는 주문 실행 로직이 아니라 시뮬레이션 로직입니다.
