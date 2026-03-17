# FIELD TEST CHECKLIST

## 1) 테스트 목적
- 라이브 매수/매도 로직이 명세대로 동작하는지 확인
- 주문 중복, 미체결, 부분체결, API 실패 시 복구 동작 확인
- 실거래 전 운영 안정성(로그, 상태파일, 알림) 확인

## 2) 사전 준비
- [ ] 서버 시간이 KST 기준으로 정확한지 확인 (NTP 동기화)
- [ ] `secret.json`/`virtual_secret.json` 권한 점검 (`chmod 600`)
- [ ] 테스트 시작 전 `data/state/live_state.json` 백업
- [ ] 테스트 시작 전 `data/state/order_audit_log.jsonl` 백업 또는 신규 파일로 분리
- [ ] `configs/live.example.json` 또는 실사용 설정에서 `buy_condition`, `sell_condition` 값 재확인
- [ ] 실거래 전 최소 1일 `--dry-run`으로 동일 스케줄 리허설

## 3) 기능 체크 (핵심 시나리오)
- [ ] 매수 조건: `current_price <= close_price`일 때만 매수 시도
- [ ] 목표가 매도 조건: `08:00~09:00` 구간에 `current_price >= target_price`면 매도
- [ ] 손절 매도 조건: `current_price < stop_price`면 즉시 매도
- [ ] 강제청산 조건: `09:00~09:01` 구간 남은 포지션 매도 시도
- [ ] `buy_quantity_per_signal` 수량이 주문 요청에 반영되는지 확인
- [ ] 동일 신호(`signal_date|stock_code`) 중복 매수가 방지되는지 확인

## 4) 체결/수량 정합성 체크
- [ ] 주문 성공(접수)과 체결 완료를 구분해 기록되는지 확인
- [ ] 부분체결 발생 시 다음 실행에서 잔고(`balance`) 기준으로 매도 수량이 계산되는지 확인
- [ ] `orderable_qty == 0`일 때 포지션 자동 정리되는지 확인
- [ ] `orderable_qty < state_qty`일 때 `orderable_qty`만큼 매도 후 상태가 정리되는지 확인

## 5) 장애/예외 테스트
- [ ] 시세 조회 실패(None/0) 시 매도 로직이 안전하게 스킵되는지 확인
- [ ] 주문 API 타임아웃 시 취소/재시도(`retry_count`, `timeout_seconds`) 동작 확인
- [ ] `balance()` 실패 시 무리하게 매도하지 않고 감사 로그에 남는지 확인
- [ ] 프로세스 강제 종료 후 재시작 시 상태 파일 기반으로 정상 복구되는지 확인

## 6) 로그/감사 점검
- [ ] `order_audit_log.jsonl`에 `mode`, `request`, `response`, `success`, `message`가 남는지 확인
- [ ] 실패 건이 발생했을 때 원인 파악 가능한 수준으로 로그가 남는지 확인
- [ ] 테스트 종료 후 로그/상태 백업과 보관 정책 확인

## 7) 실거래 전 최종 게이트
- [ ] 드라이런 리허설에서 치명 오류 0건
- [ ] 필수 시나리오(목표가/손절/강제청산) 통과
- [ ] 운영자 수동 중지 절차(크론 중지, 프로세스 종료) 문서화 완료
- [ ] 당일 비상 연락/대응 절차 확인

