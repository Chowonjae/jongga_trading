# Code Function Reference

## 1) 문서 목적
이 문서는 `/Users/violet/jongga_trading` 프로젝트의 각 파일이 무슨 역할을 하는지,
그리고 파일 안의 클래스/함수(및 핵심 메서드)가 무엇을 담당하는지 설명합니다.

## 2) App 디렉터리 설명

### app/__init__.py
- 역할: `app` 패키지 초기화 파일.
- 클래스/함수: 없음.

### app/__main__.py
- 역할: `python -m app` 실행 시 진입점.
- 구성:
1. `main` import 후 실행

### app/models.py
- 역할: 도메인 모델/결과 모델 정의.
- 클래스:
1. `SkipReason`: 스킵 사유 상수(Enum). `__str__`는 Enum value를 그대로 반환.
2. `Signal`: 신호 1건(`signal_date`, `stock_code`, `stock_name`, `target_price`, `stop_price`).
3. `Candle`: 일봉 1건(`date`, `open`, `close`).
4. `Position`: 백테스트 오픈 포지션 정보.
5. `LedgerEntry`: `ledger.csv` 한 행 모델.
6. `CompletedTrade`: `trades.csv` 한 행 모델.
7. `SkippedSignal`: `skipped_signals.csv` 한 행 모델.
8. `BacktestResult`: 백테스트 전체 결과 집계 모델.
- `BacktestResult` 주요 프로퍼티:
1. `completed_trade_count`: 완료 거래 수
2. `win_count`: 손익이 플러스인 거래 수
3. `win_rate`: 승률
4. `skipped_signal_count`: 스킵된 신호 수
5. `open_position_count`: 미청산 포지션 수
6. `open_position_buy_amount`: 미청산 포지션 원금 합계
- 추가 클래스:
1. `LivePosition`: 라이브 운용 중 보유 포지션 state 저장 모델
2. `OrderAuditRecord`: 주문 감사 로그 레코드 모델

### app/config.py
- 역할: 백테스트/라이브 설정 로딩 및 검증.
- 함수:
1. `_parse_date`: 문자열 날짜 파싱 (`YYYY-MM-DD`)
2. `_parse_time`: 문자열 시간 파싱 (`HH:MM[:SS]`)
3. `_parse_decimal`: 숫자형 문자열/값을 `Decimal`로 변환
4. `ensure_parent`: 파일 저장 전 부모 디렉터리 생성
- 클래스:
1. `BacktestConfig`: 백테스트 설정 데이터
2. `LiveSchedule`: 라이브 시간 정책(매수 시작, 매도 시작, 강제청산 종료)
3. `LiveOrderPolicy`: 주문 방식/재시도/타임아웃/슬리피지 정책
4. `LiveConfig`: 라이브 실행 전체 설정
- 클래스 메서드:
1. `BacktestConfig.from_json`: JSON 파일에서 설정 로딩
2. `BacktestConfig.from_dict`: dict에서 설정 로딩 및 검증
3. `LiveConfig.from_json`: JSON 파일에서 라이브 설정 로딩

### app/signal_loader.py
- 역할: 신호 파일 로딩 및 파싱(JSON 우선, regex fallback).
- 함수:
1. `_parse_filename_date`: 파일명에서 날짜(`YYYYMMDD`) 추출
2. `_to_decimal`: 값 -> `Decimal` 변환
3. `_normalize_code`: 종목코드(6자리) 정규화
4. `_extract_json_signals`: 정상 JSON에서 `signals` 추출
5. `_extract_regex_signals`: 비정형 JSON에서 정규식으로 추출
- 클래스:
1. `SignalLoader`
- 메서드:
1. `__init__`: 신호 디렉터리 설정
2. `_load_file`: 파일 1개를 JSON 또는 regex fallback으로 파싱
3. `load_signals`: 기간 내 파일 전체 로딩(`dict[date, list[Signal]]`)
4. `load_signals_for_date`: 특정 날짜 파일만 로딩

### app/market_data.py
- 역할: 시세 공급자 추상화 + in-memory/csv/pykis 구현.
- 인터페이스:
1. `MarketDataProvider`: `get_close_price`, `get_open_price`, `get_next_trading_day`
- 보조 함수:
1. `_as_decimal`: 숫자 변환 유틸
2. `_bar_to_date`: `python-kis` bar 객체에서 날짜 추출
- 클래스:
1. `InMemoryMarketDataProvider`: 테스트용 메모리 시세 공급자
2. `CsvMarketDataProvider`: CSV를 읽어 `InMemory`로 변환
3. `CandleFetchIssue`: `python-kis` 조회 이슈 기록용 모델
4. `PyKisMarketDataProvider`: `python-kis` 기반 실제 시세 공급자
- `PyKisMarketDataProvider` 핵심 메서드:
1. `prefetch`: 종목/기간 선조회
2. `_fetch_range`: `stock.daily_chart(start, end, period="day", adjust=False)` 호출
3. `_ensure_covered`: 특정 날짜 조회 전 범위 확보
4. `get_close_price/get_open_price/get_next_trading_day`: 백테스트 핵심 조회 API
- 함수:
1. `create_kis_client`: `KisAuth.load` + `PyKis(..., keep_token=True)`로 클라이언트 생성

### app/backtester.py
- 역할: 명세 규칙 기반 백테스트 엔진.
- 클래스:
1. `SignalBacktester`
- 메서드:
1. `__init__`: signal loader + market data provider 주입
2. `run`: 백테스트 전체 실행
- `run` 내부 처리 요약:
1. 기간 내 신호 로딩
2. D+1 시가 매도 먼저 처리
3. D일 종가 매수 처리(균등배분, floor 수량)
4. 스킵 사유 기록
5. ledger/trades/skipped/open position/요약 메트릭 집계

### app/ledger_store.py
- 역할: CSV 산출물 저장.
- 함수:
1. `_ensure_parent`: 저장 경로 부모 디렉터리 생성
2. `_quantize`: 소수점 자리 반올림
3. `_fmt_decimal`: CSV용 숫자 문자열 포맷
4. `_fmt_date`: 날짜 문자열 변환
5. `write_ledger`: `ledger.csv` 저장
6. `write_trades`: `trades.csv` 저장
7. `write_skipped_signals`: `skipped_signals.csv` 저장

### app/reporter.py
- 역할: 일자 승률/요약 JSON 생성.
- 함수:
1. `_quantize`: 반올림 유틸
2. `_to_number`: `Decimal` -> `int/float` 변환
3. `build_daily_win_rate_rows`: `daily_win_rate.csv` 행 생성
4. `write_daily_win_rate`: `daily_win_rate.csv` 저장
5. `build_summary`: `summary.json` payload 생성
6. `write_summary`: `summary.json` 저장

### app/live_trader.py
- 역할: 라이브 매수/매도 사이클 실행 + 상태 복구 + 감사로그.
- 클래스:
1. `LiveTrader`
- 메서드:
1. `__init__`: 설정/의존성 주입 + state 로딩
2. `_now`: 타임존 반영 현재시간 계산
3. `_stock`: `kis.stock(...)` 객체 조회
4. `_to_decimal`: 숫자 변환 유틸
5. `_current_price`: `stock.quote()`에서 현재가 추출
6. `_load_state`: 재기동 시 state 복구
7. `_save_state`: state 저장
8. `_append_audit`: 주문/동기화 로그 JSONL append
9. `_sync_pending_orders`: 신규 주문 전 `account.pending_orders()` 동기화
10. `_build_order_kwargs`: 정책 기반 주문 파라미터 생성
11. `_place_order_with_retry`: 재시도/타임아웃/취소 정책 수행
12. `run_buy_cycle`: 16시 이후 매수 사이클 수행(멱등 키 적용)
13. `run_sell_cycle`: 08:00 이후 매도 사이클 수행(타겟/손절/강제청산)

### app/nxt_collector.py
- 역할: NXT(대체거래소) 데이터 수집 및 CSV 생성.
- 클래스:
1. `NxtFetchResult`: NXT 조회 결과 1건 모델
- 함수:
1. `infer_signal_date_range`: `ticker_info` 파일명 기준 최소/최대 날짜 추론
2. `_fetch_nxt_snapshot`: Nextrade API 조회(`OK`/`NO_DATA`/`ERROR` 상태화)
3. `collect_nxt_data`: 기간 내 신호 종목 대상으로 NXT 데이터 일괄 수집 후 CSV 저장

### app/krx_collector.py
- 역할: KRX 일봉 수집 및 KRX/NXT joined CSV 생성.
- 클래스:
1. `KrxFetchIssue`: KRX 수집 이슈 모델
2. `KrxCandleRow`: KRX 캔들 행 모델
- 함수:
1. `_fetch_krx_candles`: Naver 시세 API에서 종목 일봉 조회
2. `collect_krx_data`: 신호 종목 전체 KRX 수집 후 `candles_regular.csv` 생성
3. `build_joined_market_csv`: `candles_regular.csv` + `candles_nxt.csv`를 결합해 `candles_krx_nxt_joined.csv` 생성

### app/cli.py
- 역할: CLI 서브커맨드 라우팅.
- 함수:
1. `_parse_date`: CLI 문자열 날짜 파싱
2. `_parse_decimal`: CLI 문자열 숫자 파싱
3. `_build_backtest_config`: CLI 인자 + config 파일로 `BacktestConfig` 구성
4. `_run_backtest`: 백테스트 실행 및 파일 산출
5. `_run_live`: 라이브 buy/sell 사이클 실행
6. `_resolve_date_range`: 수집 커맨드 날짜 범위 결정
7. `_run_collect_backtest`: NXT/KRX 수집 + joined 갱신 통합 실행
8. `build_parser`: argparse 서브커맨드 정의
9. `main`: 명령 분기 진입점

## 3) Tests 디렉터리 설명

### tests/test_signal_loader.py
- 역할: 신호 파서 검증.
- 테스트:
1. `test_json_parse_and_date_filter`: 정상 JSON 파싱 + 기간 필터 검증
2. `test_regex_fallback_parse`: 비정형 JSON에서 regex fallback 동작 검증

### tests/test_backtester.py
- 역할: 백테스트 핵심 규칙 검증.
- 테스트:
1. `test_core_buy_sell_flow`: 매수/매도/수익 계산/ledger 생성 검증
2. `test_skip_reasons`: `NEXT_TRADING_DAY_MISSING`, `INSUFFICIENT_CAPITAL_FOR_ONE_SHARE` 등 스킵 규칙 검증

### tests/test_outputs.py
- 역할: 산출물 파일 생성 계약 검증.
- 테스트:
1. `test_output_files_are_generated`: `ledger/trades/skipped/daily_win_rate/summary` 파일 생성 및 summary 핵심 값 검증

### tests/test_market_data_csv.py
- 역할: CSV 시세 매핑 규칙 검증.
- 테스트:
1. `test_joined_csv_buy_and_sell_price_mapping`: 매수 `KRX 종가`, 매도 `max(KRX 시가, NXT 시가)` 매핑 검증
2. `test_next_trading_day_works_with_joined_rows`: 다음 거래일 계산 검증

### tests/test_nxt_collector.py
- 역할: NXT 수집 유틸/CSV 출력 검증.
- 테스트:
1. `test_infer_signal_date_range`: 파일명 기준 날짜 범위 추론 검증
2. `test_collect_nxt_data_writes_csv`: 수집 결과가 CSV로 저장되는지 검증(mock 기반)

### tests/test_krx_collector.py
- 역할: KRX 수집/결합 유틸 검증.
- 테스트:
1. `test_collect_krx_data_writes_csv_and_issue_file`: KRX 수집 결과와 이슈 파일 생성 검증(mock 기반)
2. `test_build_joined_market_csv`: joined CSV 생성 및 비거래일 필터(krx 기준) 검증

## 4) 현재 테스트 목록 (총 11개)
현재 테스트 함수는 아래 11개입니다.
1. `test_backtester.BacktesterTest.test_core_buy_sell_flow`
2. `test_backtester.BacktesterTest.test_skip_reasons`
3. `test_krx_collector.KrxCollectorTest.test_build_joined_market_csv`
4. `test_krx_collector.KrxCollectorTest.test_collect_krx_data_writes_csv_and_issue_file`
5. `test_market_data_csv.CsvMarketDataProviderTest.test_joined_csv_buy_and_sell_price_mapping`
6. `test_market_data_csv.CsvMarketDataProviderTest.test_next_trading_day_works_with_joined_rows`
7. `test_nxt_collector.NxtCollectorTest.test_collect_nxt_data_writes_csv`
8. `test_nxt_collector.NxtCollectorTest.test_infer_signal_date_range`
9. `test_outputs.OutputContractTest.test_output_files_are_generated`
10. `test_signal_loader.SignalLoaderTest.test_json_parse_and_date_filter`
11. `test_signal_loader.SignalLoaderTest.test_regex_fallback_parse`

실행 커맨드:
```bash
python -m unittest discover -s tests -v
```
최근 실행 결과:
- `Ran 11 tests`
- `OK`
