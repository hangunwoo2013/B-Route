# B-ROUTE 1.91 — 공공 교통 API 설정 및 점검 가이드

> 이 문서는 실제 API 키를 발급·승인한 뒤 총괄자가 서버 Secret에 연결하는 절차입니다. API 키를 채팅, 프런트엔드 JavaScript, HTML, Git 저장소에 넣지 마세요.

## 1. 먼저 공공데이터포털에서 각 API를 별도로 활용신청

하나의 공공데이터포털 계정에서 발급받은 서비스키를 서버 Secret 하나로 사용할 수 있지만, **아래 각 API 상품은 각각 활용신청과 서비스 권한 승인이 필요합니다.** 키가 존재한다고 모든 상품 권한이 자동으로 열리는 것은 아닙니다.

| API 상품 | 상품 ID | B-ROUTE에서 쓰는 목적 | 공식 페이지 |
|---|---:|---|---|
| 국토교통부_버스노선 | 15142030 | 시도별 운행 노선 목록 | https://www.data.go.kr/data/15142030/openapi.do |
| 국토교통부_버스노선별 경유정류장 | 15142031 | 특정 노선의 정류장 순서 | https://www.data.go.kr/data/15142031/openapi.do |
| 국토교통부_(TAGO)_버스정류소정보 | 15098534 | 도시코드, 주변 정류소, 정류소 경유노선 | https://www.data.go.kr/data/15098534/openapi.do |
| 국토교통부_(TAGO)_버스도착정보 | 15098530 | 정류소별 실시간 도착예정정보 | https://www.data.go.kr/data/15098530/openapi.do |
| 국토교통부_(TAGO)_열차정보 | 15098552 | 철도 도시코드, 역 목록, 출발·도착 시간표 | https://www.data.go.kr/data/15098552/openapi.do |

각 페이지에서 로그인 후 **활용신청**을 완료하고, 상태가 승인/사용 가능인지 확인하세요. 신청 사유에는 전국 대중교통 경로 탐색 및 시간표 정보 서비스 구축 목적을 구체적으로 작성하세요. 기관 정책상 승인이 필요한 경우 승인 전에는 해당 작업이 실패할 수 있습니다.

## 2. 서버 Secret 등록

공공데이터포털에서 확인한 **일반 인증키(Decoding)**를 사용하도록 구성했습니다. `httpx`가 쿼리 파라미터를 URL 인코딩하므로, 이미 인코딩된 키를 다시 넣어 이중 인코딩하지 않도록 하세요.

EdgeOne의 서버 측 Cloud Functions 환경변수/Secrets에 다음 값을 등록합니다.

```env
DATA_GO_KR_SERVICE_KEY=여기에_디코딩_인증키
DATA_GO_REQUEST_TIMEOUT_SECONDS=15
PROVIDER_RATE_LIMIT_PER_MINUTE=60
```

- `DATA_GO_KR_SERVICE_KEY`는 서버 전용입니다.
- `index.html`, `admin.html`, `config.js`, `manifest.json` 또는 브라우저 localStorage에 넣지 않습니다.
- 이미 운영에 사용한 키를 교체할 때는 서버 Secret을 갱신하고 재시작/재배포가 필요할 수 있습니다.
- 실제 키는 이 문서나 테스트 파일에 기록하지 않습니다.

## 3. B-ROUTE가 호출하는 공식 요청 규격

모든 요청은 서버에서 `https://apis.data.go.kr/1613000/{서비스}/{오퍼레이션}` 형태로 생성합니다. GET 파라미터에 `serviceKey`는 서버에서만 추가합니다.

### 버스 노선 목록 — 상품 15142030

- 서비스/작업: `BusRoute/getBusRoute`
- 필수: `pageNo`, `numOfRows`, `opr_ymd`(YYYYMMDD), `ctpv_cd`, `dataType=JSON`
- 선택: `rte_id`

### 버스 노선별 경유정류장 — 상품 15142031

- 서비스/작업: `BusRoutespecificStopInformation/getBusRoutespecificStopInformation`
- 필수: `pageNo`, `numOfRows`, `opr_ymd`, `ctpv_cd`, `sgg_cd`, `dataType=JSON`
- 선택: `rte_id` (B-ROUTE의 노선 상세 조회에서는 특정 노선 ID를 전달)

### TAGO 정류소정보 — 상품 15098534

- 서비스/작업: `BusSttnInfoInqireService`
- 도시코드: `getCtyCodeList` (`_type=json`; 페이징 파라미터 미전송)
- 좌표 주변 정류소: `getCrdntPrxmtSttnList` (`gpsLati`, `gpsLong`, `_type=json`)
- 정류소 경유노선: `getSttnThrghRouteList` (`cityCode`, **`nodeid` 소문자**, `_type=json`)
- 공식 명세의 좌표 기반 검색 반경은 500m입니다. B-ROUTE는 이 결과를 받은 뒤 100~500m 범위에서 추가 필터링합니다. API에 `radius` 파라미터를 보내지 않습니다.

### TAGO 실시간 버스 도착 — 상품 15098530

- 서비스/작업: `ArvlInfoInqireService/getSttnAcctoArvlPrearngeInfoList`
- 필수: `cityCode`, `nodeId` (이 API는 `nodeId` 대소문자 표기를 사용)
- 응답의 `arrtime`은 초 단위 도착예정시간, `arrprevstationcnt`는 남은 정류장 수입니다.

### TAGO 철도 — 상품 15098552

- 서비스: `TrainInfo`
- 도시코드: `GetCtyCodeList` (대소문자 정확히 일치, 페이징 파라미터 미전송)
- 시도별 역 목록: `GetCtyAcctoTrainSttnList` (`cityCode` 필수)
- 출발·도착 열차 시간표: `GetStrtpntAlocFndTrainInfo` (`depPlaceId`, `arrPlaceId` 필수, `depPlandTime` YYYYMMDD, `trainGradeCode` 선택)
- 오퍼레이션 경로의 대소문자를 바꾸지 않습니다.

## 4. 총괄자 관리판에서 각 작업을 따로 검사

1. 총괄자 Google 계정으로 로그인합니다.
2. `총괄자 관리판` → `실제 교통 API 연결 검사`로 이동합니다.
3. 버스 도시코드 버튼으로 TAGO 제공 지역 목록을 확인합니다. 버스 노선목록은 시도코드와 운행일을 입력하고 검사합니다.
4. 노선별 경유정류장은 시도코드·시군구코드·운행일·노선ID를 입력합니다.
5. TAGO 정류소별 경유노선 및 실시간 도착은 도시코드와 정류소 ID를 입력합니다.
6. 철도역 목록은 도시코드를 입력합니다.
7. 열차 시간표는 출발역 ID·도착역 ID·출발일을 입력합니다. 열차 종류 코드는 선택사항입니다.
8. 모든 작업을 따로 실행해 각 서비스가 승인되었고 실제 응답 구조가 표준화되는지 확인합니다.

`HTTP 요청 정상`은 그 작업의 응답을 받았다는 뜻입니다. 결과가 0건이면 입력값, 해당 지역 데이터 제공 범위, 운행일, API 승인 상태를 다시 확인하세요. 결과 건수만으로 전국 데이터 완전성이나 경로 엔진 반영을 보증하지 않습니다.

## 5. 자주 나오는 오류

| 코드/HTTP | 의미 및 조치 |
|---|---|
| `03` / NODATA | 요청은 정상이나 조회 결과 없음. 장애로 처리하지 말고 지역·날짜·ID 확인 |
| `12` | API 작업/경로가 없거나 잘못됨. 서비스명과 오퍼레이션 대소문자 확인 |
| `20` | 해당 상품의 활용신청/권한 승인 확인 |
| `22` | 일일 호출량 초과. 포털 할당량 확인 및 캐시 적용 |
| `23` | 초당 호출량 초과. 요청 속도와 동시성 낮추기 |
| `29` | 호출 서버 IP 차단 가능성. 서버 IP 및 포털 문의 확인 |
| `30` | 등록되지 않은 인증키 또는 해당 서비스 활용신청 확인 |
| `31` | 인증키 이용기간 만료 확인 |
| HTTP 429 | 공급원 호출 제한. 잠시 후 재시도 |
| HTTP 502/504 | 공급원 오류·잘못된 응답·시간초과. 상태와 재시도 정책 확인 |

## 6. API 연결 성공 이후에도 필요한 일

- 모든 지역·노선의 `pageNo/numOfRows` 전체 페이지를 수집해야 합니다.
- API 응답은 즉시 전국 GTFS 정적 그래프가 되지 않습니다. 노선·정류장·운행일·시간표를 공통 데이터로 변환하고 버전 관리해야 합니다.
- TAGO 버스 도착정보는 실시간 보조정보이지 장기간 저장할 정적 시간표가 아닙니다.
- TAGO 출발·도착 열차 조회는 단일 OD 열차편 목록이지 다중 철도 환승 그래프 자체가 아닙니다.
- 여러 API의 ID가 서로 다를 수 있으므로 B-ROUTE 표준 ID 매핑과 실제 데이터 검증이 필요합니다.
- API 할당량은 서비스별로 다릅니다. 서버 내 요청 제한 외에 배포 Gateway/WAF에서도 전체 호출량 제한을 설정하세요.

## 7. 보안

API 키, Google OAuth Client Secret, 세션 키, COS 비밀키를 저장소에 커밋하지 않습니다. 테스트는 합성 응답만 사용하며, 실제 자격증명은 EdgeOne 서버 Secrets에 직접 등록합니다.
