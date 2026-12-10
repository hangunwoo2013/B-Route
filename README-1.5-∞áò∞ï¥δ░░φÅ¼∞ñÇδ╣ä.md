# B-ROUTE 1.5 — Production Foundation

이 버전은 화면 목업이나 MVP가 아니라 **실제 배포 전 비공개 베타를 준비하기 위한 서비스 기반 버전**입니다. 다만 모든 운영 인프라 자격 증명과 전국 교통 데이터가 연결된 최종 베타 릴리스는 아닙니다.

## 1. 1.5에서 구현한 기반

- SQLite 로컬 개발 + PostgreSQL 운영 데이터베이스 지원
- 운영 환경에서 PostgreSQL이 없으면 로그인·공유·문의·GTFS 데이터 변경·클라우드 저장을 실패 처리
- Google 로그인 후 사용자 계정 레코드 생성/갱신
- 계정별 `.broute` 클라우드 파일 관리 API
- Tencent COS 서버 측 파일 업로드·다운로드 링크·삭제 구조
- 계정별 기본 클라우드 용량 1,000MB 및 단일 파일 5MB 제한
- 사용자 피드백 서버 접수와 본인 접수 내역 확인
- 총괄자 전용 피드백 처리 및 답변
- 일반 운영 설정 변경 및 변경 사유 감사 로그
- 설정 변경 이전 값으로 복구하는 기능
- 총괄자 관리판에 비공개 베타 준비 체크 표시
- EdgeOne 함수 요청 본문 한도를 고려한 GTFS 업로드 5MB 안전 제한

## 2. 아직 베타 시작 전 필요한 작업

- 실제 관리형 PostgreSQL 인스턴스 생성 및 `DATABASE_URL` 연결
- Tencent COS 버킷 생성, 최소 권한 자격 증명 발급 및 서버 Secret 설정
- Google OAuth Client ID 및 총괄자 Google 계정 설정
- TAGO/Kakao 등 실제 교통 API 키 연결 및 응답 검증
- 지역별 GTFS/철도 시간표 수집, 형식 변환, 데이터 갱신 및 검증
- 대용량 GTFS를 COS에 직접 업로드하고 서버 작업으로 가져오는 파이프라인
- 실제 운영 환경에서 보안, 권한, 용량 초과, 장애 복구, 모바일 브라우저 검증
- 지인 비공개 베타 수락 테스트 통과 후 `BETA_RELEASE_APPROVED=true` 적용

현재 구성만으로 전국 경로 검색이 완성됐다고 볼 수 없습니다. GTFS가 등록되어도 해당 데이터셋의 지역·운행일·교통수단 범위 안에서만 경로 계산이 가능합니다.

## 3. 로컬 개발 실행

Python 3.10을 권장합니다. EdgeOne Python Cloud Functions 문서도 Python 3.10 런타임을 안내합니다.

```bash
cd cloud-functions
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate
pip install -r requirements.txt
```

로컬 개발은 `.env.example`을 복사해 `.env`로 만들고 다음처럼 설정할 수 있습니다.

```env
APP_ENV=development
DATA_DIR=./local-data
DATABASE_URL=
APP_ORIGIN=http://127.0.0.1:8000
```

로컬 개발을 할 때는 `.env`에 반드시 `APP_ENV=development`를 설정합니다. 기본값은 `production`이며, 운영 환경 변수 설정을 빠뜨렸을 때 임시 SQLite나 가상 시연 기능이 잘못 활성화되지 않도록 fail-closed로 동작합니다. 개발 모드에서만 SQLite를 사용합니다. FastAPI 실행은 프로젝트 구조에 따라 `uvicorn api.index:app` 방식으로 구성하거나 EdgeOne CLI 개발 서버를 이용하세요.

## 4. 운영 환경 필수 서버 Secret

EdgeOne Cloud Functions → API 함수 → Environment Variables / Secrets에서 등록합니다. 실제 값은 이 문서나 브라우저 코드에 넣지 마세요.

```env
APP_ENV=production
APP_ORIGIN=https://실제-B-ROUTE-도메인
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DB?sslmode=require
GOOGLE_CLIENT_ID=발급한-Web-Client-ID
GOOGLE_ADMIN_EMAIL=총괄자-Google-이메일
SESSION_SECRET=32자-이상의-무작위-비밀값
DATA_GO_KR_SERVICE_KEY=공공데이터포털-서비스키
KAKAO_REST_API_KEY=선택-카카오-REST-키
COS_SECRET_ID=COS-SecretId
COS_SECRET_KEY=COS-SecretKey
COS_BUCKET=버킷명-앱ID
COS_REGION=ap-지역코드
BETA_RELEASE_APPROVED=false
```

- `DATABASE_URL`은 PostgreSQL 연결 문자열입니다. `postgres://`와 `postgresql://` 형식만 지원합니다.
- COS 자격 증명은 서버에서만 사용합니다. 프런트엔드에 전달하지 않습니다.
- COS 자격 증명은 버킷의 지정 prefix 내 `GetObject`, `PutObject`, `DeleteObject` 등 꼭 필요한 권한만 부여하세요.
- Google OAuth의 승인된 JavaScript origin에 실제 도메인을 등록해야 합니다.
- `BETA_RELEASE_APPROVED`는 필수 점검을 통과하기 전까지 `false`로 둡니다.

## 5. 데이터베이스 및 파일 저장 동작

앱 시작 시 필요한 테이블을 자동 생성/마이그레이션합니다.

- `users`: Google 사용자 식별자와 마지막 로그인
- `cloud_files`: 계정별 파일 메타데이터와 COS object key
- `feedback`: 사용자 문의, 상태, 총괄자 답변
- `admin_audit_logs`: 설정 및 문의 처리 변경 이력
- `app_settings`: 비밀값이 아닌 운영 설정
- `data_releases`: 향후 교통 데이터 릴리스 메타데이터
- GTFS 관련 테이블: 노선·정류장·운행·시간표

클라우드 파일 원문은 COS에 저장하고 DB에는 소유자, 파일명, 크기, object key 등 메타데이터만 저장합니다. 서버는 계정 소유권을 확인한 후에만 다운로드 링크를 발급합니다. 현재 클라우드 파일 버튼은 사용자가 직접 올리는 수동 보관이며, 파일별 자동/수동/미동기화 선택, 충돌 해결, 버전 이력, 클라우드 공유 링크는 다음 단계에서 완성해야 합니다.

기기 내부 저장은 IndexedDB를 사용합니다. 기존 1.4 localStorage 경로는 첫 실행 때 병합 이전합니다. 브라우저 사이트 데이터 삭제, 프로필 삭제, 기기 변경 등으로 사라질 수 있으므로 무기한 보존을 보장하지 않습니다. `navigator.storage.persist()`는 브라우저가 허용할 때만 저장소 퇴출 가능성을 줄여 줍니다. 정기적인 `.broute`/JSON 백업은 계속 필요합니다.

## 6. 현재 업로드 한도

EdgeOne Cloud Functions 문서에는 요청/응답 본문 6MB 제한이 안내되어 있습니다. 따라서 이번 버전의 일반 `.broute` 업로드와 GTFS 업로드 안전 한도는 5MB입니다. 대용량 전국 GTFS ZIP을 일반 함수 POST로 보내지 마세요. 다음 단계에서 COS 직접 업로드 + 검증된 배치 import 작업을 구현해야 합니다.

## 7. 테스트 및 베타 시작 조건

관리판 `/admin.html`에서 다음 항목을 확인하세요.

- Google 로그인
- 영구 PostgreSQL
- Tencent COS
- GTFS 데이터셋 등록
- 베타 승인 게이트

위 표시가 모두 준비됨이어도 각 지역의 실제 경로가 정확하다는 의미는 아닙니다. 특히 COS 상태는 현재 환경변수 존재 여부를 확인하는 것으로 실제 버킷 쓰기/읽기 권한 시험을 대신하지 않습니다. 별도 검증 항목에서 지역·시간표·막차·휴일·환승·실시간 정보 범위를 확인한 뒤 비공개 베타를 시작해야 합니다.

## 8. EdgeOne 참고 제한

현재 EdgeOne Cloud Functions 문서는 Python 3.10 런타임, 요청/응답 본문 최대 6MB, 무료/기본 계획의 기본 함수 실행시간 30초 등을 안내하며, 장기 보관 파일은 Tencent Cloud COS를 권장합니다. 계획과 설정에 따라 제한이 달라질 수 있으므로 배포 시 콘솔 값을 확인하세요.

- https://pages.edgeone.ai/document/cloud-functions
- https://edgeone.ai/document/205713904659333120
- https://cloud.tencent.com/document/product/436/12269
- https://developers.google.com/identity/gsi/web/guides/verify-google-id-token
