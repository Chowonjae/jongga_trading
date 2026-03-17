# Live-Buy Function Flow

이 문서는 `python -m app live-buy ...` 실행 시, 사용자 입력부터 KIS API 응답 처리까지 실제 호출되는 함수들을 순서대로 정리한 문서입니다.

## 1) CLI 진입

1. `app/__main__.py:main()`
2. `app/cli.py:main()`
3. `app/cli.py:build_parser()`로 `live-buy` 인자 파싱
4. `app/cli.py:_run_live(args, mode="buy")`

## 2) 런타임 객체 생성

1. `LiveConfig.from_json(...)`  
   - 파일: `app/config.py`
   - 역할: `signal_dir`, `state_path`, `audit_log_path`, `secret_path`, 스케줄/정책 로드
2. `SignalLoader(config.signal_dir)`  
   - 파일: `app/signal_loader.py`
3. `create_kis_client(config.secret_path, config.virtual_secret_path)`  
   - 파일: `app/market_data.py`
   - 내부: `KisAuth.load(...)`, `PyKis(...)`
4. `PyKisMarketDataProvider(kis, market=..., lookahead_days=10)`  
   - 파일: `app/market_data.py`
5. `LiveTrader(...)` 생성  
   - 파일: `app/live_trader.py`
   - 내부에서 `LiveTrader._load_state()` 실행 (이전 포지션/처리키 복구)

## 3) live-buy 실행 본체

1. `LiveTrader.run_buy_cycle(now=...)`
2. `LiveTrader._now()`로 기준 시각 계산
3. 주말/매수시간 전 여부 체크
4. `LiveTrader._sync_pending_orders()`
   - 내부: `self.kis.account().pending_orders()`
   - pykis 최종 국내 미체결 API:  
     - `pykis.api.account.pending_order.domestic_pending_orders(...)`
     - `self.fetch("/uapi/domestic-stock/v1/trading/inquire-psbl-rvsecncl", api="TTTC0084R", ...)`
5. `self.signal_loader.load_signals_for_date(today)`
   - 파일명 규칙: `jongga_v2_results_YYYYMMDD.json`
   - 내부 호출:
     - `_load_file(...)`
     - `_extract_json_signals(...)` (JSON 파싱)
     - 실패 시 `_extract_regex_signals(...)` fallback

## 4) 종목별 루프에서 호출되는 함수

각 signal마다 아래 순서로 진행:

1. `LiveTrader._stock(stock_code)`  
   - 내부: `self.kis.stock(stock_code, market=...)` 또는 `self.kis.stock(stock_code)`
2. `LiveTrader._current_price(stock)`
   - 내부: `stock.quote()`
   - pykis 호출 체인:
     - `product_quote(...)` -> `quote(...)` -> `domestic_quote(...)`
   - 최종 현재가 API:
     - `self.fetch("/uapi/domestic-stock/v1/quotations/inquire-price", api="FHKST01010100", params={...})`
3. `self.market_data_provider.get_close_price(stock_code, today)`
   - `PyKisMarketDataProvider._ensure_covered(...)` -> `_fetch_range(...)` 필요 시 호출
   - `_fetch_range(...)` 내부에서 `stock.daily_chart(...)` 호출해 D일 종가 캐시 준비
4. 매수 조건 검사
   - `target_price/stop_price` 유효성
   - `current_price <= close_price`
   - `buy_quantity_per_signal > 0`
5. 주문 실행 분기
   - `dry_run=True`: 모의 주문 ID만 생성
   - `dry_run=False`: `LiveTrader._place_order_with_retry(...)`

## 5) 실제 주문 호출 체인 (dry_run=False)

1. `LiveTrader._place_order_with_retry(...)`
2. `LiveTrader._build_order_kwargs(...)`
3. `stock.buy(**kwargs)`
4. pykis 호출 체인:
   - `account_product_buy(...)`
   - `account_product_order(...)`
   - `order(...)`
   - `domestic_order(...)`
5. 최종 주문 API:
   - `self.fetch("/uapi/domestic-stock/v1/trading/order-cash", api=..., body={...}, method="POST")`
6. 응답 객체(`KisDomesticOrder`)에서 `number`, `pending` 읽음
7. `pending=True` + 정책상 취소 필요 시 `order.cancel()` 호출

## 6) 실행 결과 반영/반환

1. 성공 주문 시 `LivePosition` 추가
2. `processed_buy_keys`에 `signal_date|stock_code` 추가
3. `LiveTrader._append_audit(...)`로 JSONL 로그 누적
4. `LiveTrader._save_state()`로 상태 파일 저장
5. `_run_live(...)`에서 최종 결과 dict를 `print(json.dumps(...))` 출력

## 7) live-buy에서 최종적으로 갱신되는 데이터

1. `state_path` JSON: 오픈 포지션/중복방지 키
2. `audit_log_path` JSONL: SYNC/BUY 요청-응답 로그
3. STDOUT JSON: 이번 실행 요약 (`bought_count`, `skipped_count` 등)

