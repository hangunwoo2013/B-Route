# B-ROUTE — GitHub Pages + Render API + Neon PostgreSQL 배포 안내

이 구성은 기존 GitHub Pages 주소를 유지합니다.

- 화면: `https://hangunwoo2013.github.io/B-Route/`
- API: Render의 별도 FastAPI 서비스
- 영구 관계형 데이터: Neon PostgreSQL
- 교통 API 키: Render 서버 환경변수에만 저장

> **중요:** 이번 구성은 비공개 베타/소규모 테스트용 무료 조합입니다. 무제한 무료·24시간 무중단·전국 GTFS 대용량 운영을 보장하지 않습니다.

## 1. 이 패치가 바꾸는 항목

- GitHub Pages 프로젝트 주소(`/B-Route/`)에 맞게 manifest, 서비스 워커, 관리자 화면 링크를 상대경로로 변경
- 네이버·Microsoft 로그인 시작 요청을 정적 사이트의 `/api`가 아니라 설정된 외부 API 주소로 전송
- 서비스 워커 캐시 경로를 프로젝트 하위 경로 기준으로 변경하고 캐시 버전을 올림
- Render Blueprint(`render.yaml`) 추가: 기존 Dockerfile로 FastAPI를 Singapore Free Web Service에 배포
- Neon PostgreSQL을 `DATABASE_URL`로 연결하도록 구성
- GitHub Pages 배포 경로와 Render 설정을 검사하는 회귀 시나리오 추가

`cloud-functions/api/index.py`, `server.py`, `Dockerfile`은 기존에 이미 Render용으로 실행할 수 있게 구성되어 있어 이번 패치에서 불필요하게 다시 작성하지 않습니다.

## 2. 먼저 Neon 데이터베이스 만들기

1. `https://neon.com/`에서 계정을 만들고 새 프로젝트를 생성합니다.
2. 프로젝트 지역은 Render와 가까운 **AWS Asia Pacific (Singapore)** 를 고릅니다.
3. 데이터베이스 연결 화면에서 **Pooled connection**을 선택합니다. 주소에 `-pooler`가 포함된 PostgreSQL 연결 문자열을 사용합니다.
4. 이 연결 문자열을 복사해 둡니다. 비밀번호가 포함된 비밀값이므로 채팅·GitHub 코드·스크린샷에 공개하지 않습니다.

이 프로젝트는 PostgreSQL을 `DATABASE_URL`로 읽습니다. Render 무료 인스턴스의 로컬 파일시스템은 영구 저장소가 아니므로 SQLite를 실제 운영 데이터베이스로 사용하면 안 됩니다.

## 3. GitHub에 패치 적용 및 배포

1. GitHub Desktop에서 `hangunwoo2013/B-Route` 저장소를 로컬로 엽니다.
2. 이 패키지의 `apply_broute_github_pages_fix.py`를 저장소 최상위 폴더로 복사합니다. `index.html`과 `broute-config.js`가 보이는 위치여야 합니다.
3. 저장소 최상위 폴더에서 실행합니다.

   ```bash
   python apply_broute_github_pages_fix.py
   ```

4. 스크립트가 원본 문구가 정확히 1개씩 존재하는지 검사한 뒤 파일을 수정하고 `render.yaml`, 배포 안내서, 회귀검사를 추가합니다. 원본이 예상과 다르면 일부만 고치지 않고 중단합니다.
5. GitHub Desktop에서 변경 파일을 확인하고 커밋한 뒤 `main` 브랜치로 Push합니다.
6. GitHub Pages가 새 파일을 배포할 때까지 기다립니다. Pages 화면 주소는 그대로 유지됩니다.

## 4. Render에 API 서버 만들기

1. `https://render.com/`에 로그인합니다.
2. Dashboard에서 **New → Blueprint**를 선택합니다.
3. GitHub 계정을 연결하고 `hangunwoo2013/B-Route` 저장소의 `main` 브랜치를 선택합니다.
4. Render가 저장소 최상위 `render.yaml`을 읽어 `broute-api` 서비스를 만듭니다.
5. Blueprint가 요청하는 값에 다음을 입력합니다.
   - `DATABASE_URL`: 앞 단계에서 복사한 Neon의 Pooled connection 문자열
   - `DATA_GO_KR_SERVICE_KEY`: 공공데이터포털의 승인된 일반 인증키(Decoding)
6. `SESSION_SECRET`은 Blueprint가 자동 생성합니다. 따로 입력하거나 GitHub에 올리지 않습니다.
7. 서비스 생성 후 첫 빌드가 끝날 때까지 확인합니다.

Render의 서비스 주소는 실제 Dashboard에서 복사합니다. 서비스 이름이 중복되면 URL에 자동으로 접미사가 붙을 수 있으므로 `broute-api.onrender.com`이라고 미리 가정하지 않습니다.

## 5. API가 실제로 살아 있는지 확인

브라우저에서 다음 주소를 엽니다. `<실제-Render-주소>` 부분은 Dashboard에서 복사한 주소로 바꿉니다.

```text
https://<실제-Render-주소>.onrender.com/api/health
```

정상 연결의 핵심 확인 사항:

- JSON 응답에 `"ok": true`
- `readiness.checks.durable_database`가 `true`
- 응답에 500 오류가 없고 Render Dashboard의 Deploy 상태가 Live

`durable_database`가 false라면 Render의 `DATABASE_URL` 값이 비었거나 올바른 Neon 연결 문자열이 아닌 것입니다. `DATA_GO_KR_SERVICE_KEY`를 넣었다고 전국 시간표 데이터가 자동 생성되는 것은 아닙니다. 관리판에서 API별 probe 및 GTFS 등록을 별도로 진행해야 합니다.

## 6. GitHub Pages가 API를 가리키게 연결

Render 서비스가 Live가 되면 GitHub Desktop에서 `broute-config.js`를 열어 아래처럼 수정합니다.

```js
window.BROUTE_CONFIG = Object.freeze({
  apiBaseUrl: "https://<실제-Render-주소>.onrender.com"
});
```

- 주소 끝에 `/api`를 붙이지 않습니다. 앱이 자동으로 `/api`를 추가합니다.
- 마지막 `/`도 붙이지 않습니다.
- `DATA_GO_KR_SERVICE_KEY`, Google/Naver/Microsoft Secret 등 서버 비밀값을 이 파일에 절대 넣지 않습니다.

수정 후 `main`에 다시 commit/push합니다. Pages 배포가 완료되면 `https://hangunwoo2013.github.io/B-Route/`에서 API 요청이 새 서버로 연결됩니다.

## 7. 브라우저 인증 설정

Render와 GitHub Pages는 서로 다른 사이트입니다. Blueprint는 CORS Origin을 GitHub Pages 주소로 제한하고 세션 쿠키를 `SameSite=None; Secure`로 설정합니다. 그러나 이것만으로 브라우저의 제3자 쿠키 차단을 무력화하지는 못합니다. Chrome/Samsung Internet의 쿠키 정책이나 이용자 설정에 따라 로그인 후 세션이 유지되지 않을 수 있습니다.

로그인 제공자를 쓰기 전에 실제 Render 주소가 나온 다음 각각 등록합니다.

### Google

- OAuth 웹 클라이언트의 승인된 JavaScript 원본: `https://hangunwoo2013.github.io`
- Render 환경변수: `GOOGLE_CLIENT_ID`
- 총괄자 권한을 쓸 경우 실제 Google 로그인 계정에 맞춰 `GOOGLE_ADMIN_EMAIL` 또는 안정적인 `GOOGLE_ADMIN_SUB`를 설정합니다.

### Naver

- Callback URL: `https://<실제-Render-주소>.onrender.com/api/auth/naver/callback`
- Render 환경변수: `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`, `NAVER_REDIRECT_URI`

### Microsoft

- Web Redirect URI: `https://<실제-Render-주소>.onrender.com/api/auth/microsoft/callback`
- Render 환경변수: `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `MICROSOFT_REDIRECT_URI`, 필요하면 `MICROSOFT_TENANT`

OAuth 제공자 콘솔에 등록한 Callback URL과 Render의 환경변수 값은 글자 하나까지 일치해야 합니다. 환경변수를 바꾸면 Render에서 재배포/재시작합니다.

## 8. 아직 별도로 연결해야 하는 기능

- `KAKAO_REST_API_KEY`: 선택적 장소 검색 보조 키
- `COS_SECRET_ID`, `COS_SECRET_KEY`, `COS_BUCKET`, `COS_REGION`: 클라우드 파일과 대용량 GTFS 임시 업로드용 Tencent COS. 이 값이 없으면 해당 기능은 미설정 상태입니다.
- `RESEND_API_KEY`, `INVITE_FROM_EMAIL`, `RESEND_WEBHOOK_SECRET`: 프로젝트 초대 메일. 발신 도메인을 Resend에서 인증한 후에만 설정합니다.
- GTFS worker: Render Free에는 상시 Background Worker가 없으므로 현재 Blueprint에 추가하지 않았습니다. 전국 데이터 대량 수집/가져오기는 별도 실행 환경이 필요합니다.

## 9. 무료 플랜 제한 및 비용 주의

- Render Free Web Service는 15분 동안 요청이 없으면 잠들고, 다음 호출 때 다시 시작하는 데 약 1분이 걸릴 수 있습니다. 로컬 파일은 재시작·수면·재배포 후 사라집니다.
- Render Free는 워크스페이스당 월 750시간 제한이 있고, 대역폭 등 포함량을 넘기면 추가 비용이 발생할 수 있습니다. 결제수단이나 유료 업그레이드를 설정하지 말고 사용량을 확인합니다.
- Neon Free는 프로젝트마다 월 100 CU-hours, 1GB 저장 공간, 월 5GB 공용 네트워크 전송량을 제공합니다. 5분 동안 유휴 상태이면 DB compute가 0으로 내려가며, 월간 사용량 초과 시 다음 사용량 초기화 전까지 DB가 정지될 수 있습니다.
- Neon 1GB는 전국 GTFS 전체 데이터를 장기 보관하기에 넉넉한 용량이 아닙니다. 초기 연결·소규모 베타에 사용하고, 전국 데이터셋을 넣기 전에 실제 용량을 측정해야 합니다.
- 이 조합은 무료 한도 안에서 소규모 베타를 시험하는 구성이지, 영구적으로 0원·무중단을 보장하는 상용 운영 구조가 아닙니다.

## 10. 최종 점검 목록

- [ ] Neon pooled `DATABASE_URL` 등록
- [ ] Render API 서비스 상태 Live
- [ ] `/api/health`의 `ok=true`, `durable_database=true` 확인
- [ ] Render API Origin을 `broute-config.js`에 등록하고 Pages 재배포 확인
- [ ] 장소 검색 및 `/api/health`가 404가 아닌지 확인
- [ ] 로그인/로그아웃/새로고침 뒤 로그인 유지 테스트 (쿠키 차단 여부 확인)
- [ ] Google/Naver/Microsoft Callback URL 일치 확인
- [ ] 관리자 관리판의 API probe 개별 검사
- [ ] COS/Resend/GTFS Worker 미설정 기능은 테스터에게 활성화됐다고 안내하지 않기
