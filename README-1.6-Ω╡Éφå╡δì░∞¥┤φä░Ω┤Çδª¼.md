# B-ROUTE 1.6 사용 및 개발 안내

## 이 버전의 위치
1.6은 1.5 Production Foundation에 **교통 데이터 출처 관리·GTFS 사전검증·릴리스 버전 복구**를 더한 개발 버전입니다. EdgeOne 배포 테스트를 하지 않은 로컬 개발 패키지입니다.

## 총괄자 관리판에서 데이터 등록하기
1. 관리형 PostgreSQL, Google 로그인 및 총괄자 계정 설정이 실제 운영 환경에 먼저 연결되어 있어야 합니다.
2. 총괄자 계정으로 `/admin.html`에 로그인합니다.
3. `교통 데이터 출처 및 GTFS 관리`에서 출처 이름, 제공기관, 데이터 종류, 교통수단, 지역, 원본 URL, 라이선스/이용 조건, 갱신 주기를 등록합니다.
4. GTFS 정적 시간표 자료를 가져올 때는 `GTFS 정적 시간표` 유형의 활성 출처를 선택합니다.
5. 5MB 이하 GTFS ZIP을 선택한 다음 `파일 사전검증`을 실행합니다.
6. 검증이 통과하고 `직접 가져오기 가능`으로 표시된 파일만 `검증된 파일 가져오기` 버튼이 활성화됩니다.
7. 원본 버전과 적용 기준일을 입력해 가져옵니다.
8. 가져오기 이력 및 데이터 릴리스에서 체크섬/행 수/활성 버전을 확인합니다.
9. 문제가 있으면 이전 릴리스에서 `이 버전으로 복구`를 실행합니다. 기존 feed 데이터는 삭제하지 않고 활성 버전 포인터만 변경합니다.

## 사전검증이 확인하는 것
- `agency.txt`, `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt` 및 `calendar.txt` 또는 `calendar_dates.txt`
- 각 파일의 기본 필수 열과 데이터 행
- 정류장 위도/경도 값과 범위
- stop_id, route_id, trip_id의 중복
- trips → routes, stop_times → trips/stops 참조 연결
- GTFS 시간 문자열과 stop_sequence의 기본 구조
- ZIP 파일 경로 안전성, 중복 파일, 암호화 및 비정상 압축률
- SHA-256, 원본 크기, 압축 해제 크기, 주요 테이블 행 수, route_type 목록

사전검증은 데이터의 구조를 검사합니다. 제공기관이 실제로 이 시간표를 운영하는지, 해당 지역의 노선이 빠짐없이 있는지, 시간대별 환승이 가능한지까지 보증하지 않습니다.

## 직접 가져오기 제한
- ZIP 파일 자체 5MB 이하
- 전체 압축 해제 용량 30MB 이하
- `stop_times.txt` 200,000행 이하
- 그 이상은 검증 보고서를 남기되 `requires_staging`으로 표시하고 직접 import를 막습니다.

EdgeOne Cloud Functions는 현재 안내 기준 요청/응답 본문에 6MB 제한이 있고 기본 실행시간 30초로 안내되어 있어, 대용량 GTFS를 일반 함수 요청 본문으로 올리는 방식은 피해야 합니다. 다음 개발 단계에서 COS 직접 업로드와 배치 import를 연결합니다. [EdgeOne Cloud Functions 공식 문서](https://pages.edgeone.ai/document/cloud-functions)

## 현재 미지원 또는 제한
- `frequencies.txt`: 현재 배차간격 기반 운행 엔진 미지원. 직접 활성화 차단
- GTFS Flex 파일: 직접 활성화 차단
- `transfers.txt` / `pathways.txt`: 경고만 제공, 환승 규칙과 역 내부 통로 미반영
- Asia/Seoul 이외 시간대: 별도 검증 필요 경고
- TAGO 실시간 도착정보·GTFS-Realtime·철도 별도 시간표 자동 수집은 아직 이 importer에 포함되지 않음
- source URL은 원본 출처 메타데이터로 기록하며 자동 다운로드를 수행하지 않음

GTFS 형식은 공식 [GTFS Schedule Reference](https://gtfs.org/documentation/schedule/reference/)에 따라 필수 파일과 조건부 날짜 파일을 검사합니다. 공식 규격과 공급기관의 별도 배포 약관/라이선스를 모두 확인해야 합니다.

## 다음 작업
1. COS staging upload 및 청크 단위 배치 import
2. 실제 GTFS/철도 시간표 원본 adapter와 공급처별 변환
3. 자동 업데이트 감지와 데이터 버전 배포/롤백
4. GTFS-Realtime 및 TAGO 도착정보를 정적 시간표와 분리해 통합
5. 지역별 실제 경로 품질 테스트

## 현재 운영 주의
`BETA_RELEASE_APPROVED=false`를 유지합니다. 실제 Postgres/COS/Google 인증/API 및 지역별 데이터 검증이 끝나기 전에는 서비스 링크를 지인에게 배포하지 마세요.
