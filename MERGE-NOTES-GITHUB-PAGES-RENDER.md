# B-ROUTE 2.0.0-beta.2 — GitHub Pages + Render API 통합본 안내

이 폴더는 사용자가 제공한 `B-ROUTE-GitHub-2.0.0-Beta.2-Map-API-Fix.zip` 전체 파일을 기준으로, `B-ROUTE-GitHubPages-API-Fix.zip`의 GitHub Pages 하위 경로 및 별도 API 연결 변경을 적용한 통합본입니다.

## 중요한 점
- 이 ZIP은 패치 스크립트만 담은 소형 도구가 아니라, 기존 베타 2의 앱 화면, 관리자 페이지, FastAPI 백엔드, Dockerfile, 워크플로, 데이터 처리 코드, 테스트 및 문서를 보존한 전체 프로젝트입니다.
- 앱 버전은 `2.0.0-beta.2`로 유지했습니다. 서비스 워커 캐시 이름만 `broute-shell-2-0-beta-2-pages-render-fix-1`로 변경했습니다.
- GitHub Pages 주소를 유지하도록 manifest, service worker, 관리자 페이지 및 외부 API 로그인 시작 경로를 프로젝트 사이트 경로에 맞게 수정했습니다.
- Render용 `render.yaml`, 배포 안내서, 배포 경로 회귀 시나리오를 추가했습니다.
- 비밀 API 키, 데이터베이스 접속 문자열, OAuth client secret은 포함하지 않았습니다. Render 대시보드의 환경변수로 별도 등록해야 합니다.

## 검증
- 패치 스크립트를 제공된 베타 2 소스에 적용하는 시험을 완료했습니다.
- `python scripts/run_regression.py` 실행 결과: 12개 회귀 시나리오 PASS, B-ROUTE 2.0.0-beta.2 LOCAL CI ALL CHECKS PASSED.
- 이 검증은 로컬 코드 테스트입니다. 실제 Render 배포, Neon 연결, 공공 API 응답, OAuth 로그인, 브라우저의 제3자 쿠키 정책까지 실서비스로 검증한 것은 아닙니다.

## 기존 GitHub 저장소에 반영하는 방법
1. 기존 GitHub Desktop 저장소의 로컬 폴더를 백업하거나 새 브랜치를 만듭니다.
2. 이 ZIP의 최상위 폴더 안에 있는 파일/폴더를 기존 저장소 최상위 폴더에 복사해 같은 파일은 교체합니다.
3. 기존 저장소의 `.git` 폴더는 삭제하거나 교체하지 않습니다.
4. GitHub Desktop에서 변경 파일 목록과 삭제 파일이 없는지 확인합니다.
5. `python scripts/run_regression.py`를 다시 실행하고 통과할 때만 커밋합니다.
6. Render·Neon은 `DEPLOY-GITHUB-PAGES-RENDER-NEON.md`를 따라 별도로 설정합니다.

## 아직 별도 설정이 필요한 기능
- Neon `DATABASE_URL`, Render `SESSION_SECRET`, `DATA_GO_KR_SERVICE_KEY` 등 서버 환경변수
- 실제 Render URL을 `broute-config.js`에 등록
- Google/Naver/Microsoft OAuth 설정과 callback URL 등록
- COS 파일 저장소, Resend 이메일 발송, GTFS 백그라운드 가져오기 작업은 해당 서비스의 자격 증명 및 실행 환경이 준비되기 전까지 활성화된 것으로 간주하면 안 됩니다.
