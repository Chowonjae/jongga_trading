# CRON DEPLOYMENT CHECKLIST

## 1) 배포 전 준비
- [ ] 서버 경로 확인: `/Users/violet/jongga_trading`
- [ ] 가상환경 확인: `/Users/violet/jongga_trading/.venv/bin/python`
- [ ] 설정 파일 분리: 실거래용 config와 테스트용 config 분리
- [ ] 비밀키 파일 권한 최소화 (`chmod 600 secret.json virtual_secret.json`)
- [ ] 로그 저장 디렉토리 생성 (`data/state`, `logs`)
- [ ] 수동 실행으로 사전 검증
  - [ ] `python -m app live-buy --config <config>`
  - [ ] `python -m app live-sell --config <config>`

## 2) 크론 운영 원칙
- [ ] 모든 크론 명령은 절대경로 사용
- [ ] `cd` 후 실행 (상대경로 의존 방지)
- [ ] 표준출력/에러를 파일로 분리 저장
- [ ] 중복 실행 방지 락 적용 (`flock`)
- [ ] 비정상 장기 실행 방지 `timeout` 적용

## 3) 중복 실행 방지 템플릿
```bash
/usr/bin/flock -n /tmp/jongga-live-sell.lock \
/usr/bin/timeout 50s \
/Users/violet/jongga_trading/.venv/bin/python -m app live-sell --config /Users/violet/jongga_trading/configs/live.example.json
```

## 4) crontab 예시 (평일 기준)
```cron
# SHELL/ENV
SHELL=/bin/bash
PATH=/usr/local/bin:/usr/bin:/bin

# SELL: 08:00~08:59 매분
* 8 * * 1-5 cd /Users/violet/jongga_trading && /usr/bin/flock -n /tmp/jongga-live-sell.lock /usr/bin/timeout 50s ./.venv/bin/python -m app live-sell --config configs/live.example.json >> logs/live-sell.log 2>&1

# SELL: 09:00~09:01 매분 (강제청산 구간 포함)
0-1 9 * * 1-5 cd /Users/violet/jongga_trading && /usr/bin/flock -n /tmp/jongga-live-sell.lock /usr/bin/timeout 50s ./.venv/bin/python -m app live-sell --config configs/live.example.json >> logs/live-sell.log 2>&1

# BUY: 16:00~16:10 매분 (신호 지연 대비)
0-10 16 * * 1-5 cd /Users/violet/jongga_trading && /usr/bin/flock -n /tmp/jongga-live-buy.lock /usr/bin/timeout 50s ./.venv/bin/python -m app live-buy --config configs/live.example.json >> logs/live-buy.log 2>&1
```

## 5) 배포 후 확인
- [ ] `crontab -l`로 스케줄 반영 확인
- [ ] 락 파일 생성/해제 정상 동작 확인
- [ ] `logs/live-buy.log`, `logs/live-sell.log` 기록 확인
- [ ] `data/state/order_audit_log.jsonl`에 주문 이벤트 누적 확인
- [ ] `data/state/live_state.json` 상태 업데이트 확인

## 6) 장애 대응 체크
- [ ] 연속 실패 감지 기준 정의 (예: 3회 연속 실패)
- [ ] 실패 시 알림 채널 연결 (Slack/문자/메일)
- [ ] 즉시 중지 절차 문서화
  - [ ] `crontab -e`로 관련 라인 주석
  - [ ] 실행 중 프로세스 종료 (`pkill -f "python -m app live-"`)
- [ ] 복구 후 재개 체크리스트 준비 (상태파일/잔고/미체결 확인 후 재개)

## 7) 운영 권장사항
- [ ] 로그 로테이션 설정 (`logrotate`)으로 로그 파일 비대화 방지
- [ ] 주 1회 상태/감사 로그 백업
- [ ] 설정 변경 시 드라이런 1일 후 실거래 반영
- [ ] 매 영업일 장 시작 전 API 인증 상태와 계좌 권한 확인

