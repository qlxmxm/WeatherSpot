# WeatherSpot 인수인계 (2026-12-22 밤 기준)

## 프로젝트
- 학원(IBM x RedHat AX Academy) 최종 프로젝트, 혼자 진행. 목표: 배포·운영 경험(React + FastAPI + AWS), 수익화는 보류(유료 플랜 쓰지 않음).
- 주제: **골든아워 & 뷰포인트 파인더** — 수도권 노을 명소를 공개 예보로 평가해 TOP 3 추천. MVP는 노을 테마만.
- 위치: `D:\WeatherSpot` (backend: FastAPI, frontend: React+Vite, compose.yaml: PostgreSQL + backend + frontend, Alembic, LangChain+Chroma RAG, watsonx.ai 무료 한도 안에서 사용 중).
- 날씨: Open-Meteo(무료, 비상업용만 허용). 상업화 시 기상청 API 등으로 교체해야 하므로 날씨 소스는 교체 가능하게 유지(`spotscore.py`만 바꾸면 됨).
- 작업 방식: 화면 제어 없이 셸·API·docker·테스트로 진행. AWS는 유료라 맨 마지막(9단계).

## 합의한 원칙
- 점수는 확률(%)이 아니라 **등급 + 한 줄 근거**.
- 장소 속성(시야, 주차, 화장실, 차박)은 **직접 확인한 값만**. 미확인은 "미확인". 블로그/SNS 복사 금지.
- 피드백은 **1탭(별로/보통/좋았음) + 그날의 예측 등급**, **로그인 사용자만**.
- 백그라운드 수집은 **오전 08:00, 오후 14:00, 일몰 2시간 전** 하루 3회.
- 노을 점수: 구름이 적당히 있을 때 가점, 비/흐림/습도/초미세먼지 감점. 검증 전 경험칙이므로 피드백으로 보정.
- 사용자 선호: 변경 파일은 경로와 함께 알림(원본은 `work\backup-*`에 백업). GitHub는 요청 없이 PR 머지하지 말 것. API 키/`.env`는 읽거나 출력하지 말 것.

## 완료 단계
### 1단계 (2026-12-20)
- 장소별 예보(5km 격자, 15분 캐시), 일몰·골든아워 계산, 노을 등급, 복장 팁, 프론트 등급 배지. 백업: `work\backup-step1`.

### 2~7단계 (2026-12-21) — 백업: `work\backup-step2-7`
- **2단계 장소 데이터**: Alembic `0002`로 `places`에 `west_openness, parking, toilet, car_camping, verified, verified_at, source_note` 추가. 후보 30곳 `backend/data/sunset_candidates.csv`(전부 미확인, 좌표는 OSM 지오코딩 29곳). `app/place_import.py`가 컨테이너 시작 때 CSV를 upsert. **verified=Y가 아닌 행은 속성을 강제로 미확인/0으로 저장.** 좌표 채우기: `scripts/geocode_candidates.py`.
- **3단계 피드백**: `POST /api/feedback`, `GET /api/me/feedback`(`app/routes_feedback.py`). 오늘~3일 전까지만, 미래 불가. 같은 사용자·장소·날짜는 1행(다시 누르면 평가만 수정, 예측은 처음 값 고정). 예측은 그날 `pre_sunset` 스냅샷 → 최근 스냅샷 → 실시간 계산(오늘만) 순.
- **4단계 백그라운드 수집**: `app/collector.py`. 앱 시작 시 스레드가 1분마다 회차 확인(회차 시각부터 3시간 안이면 실행). `collection_runs`의 (날짜, 회차) 유니크로 중복 방지, 실패 격자는 30초·2분 뒤 재시도, 결과 success/partial/failed. 노을 장소의 오늘·내일 예측을 `forecast_snapshots`에 저장. 추천 API는 2시간 이내 스냅샷을 우선 쓰고, 실시간 조회 실패 시 오래된 스냅샷으로 대체. 수동 실행: `docker compose exec backend python -m app.collector`.
- **5단계 watsonx 보호**: `app/ai_guard.py`. 장소·날짜·테마·날씨 구간 기준 6시간 캐시(`ai_guides`), 하루 상한 `WATSONX_DAILY_LIMIT`(기본 10, 초과 시 로컬 RAG), 호출 기록 `ai_calls`(성공/실패/상한/캐시, 지연, 토큰). 실측: 가이드 1회 약 750토큰, 약 4초.
- **6단계 관리자 통계**: `GET /api/admin/stats?days=14`, `POST /api/admin/collect`(`app/routes_admin.py`). `ADMIN_EMAILS`에 든 사용자만(그 외 403). 수집 성공률, 피드백 적중률(매우 좋음·좋음→좋았음, 보통→보통, 나쁨→별로), 등급별 표, watsonx 사용량, 장소 확인 현황. `/api/auth/me`에 `is_admin` 추가.
- **7단계 화면**: 기본 테마 노을, 반경 60km·이동 3시간(최대 100km·5시간). 카드에 등급·한 줄 근거·골든아워/일몰/여운 끝, 서쪽 시야·주차·화장실·차박(미확인 표시), 오늘 날짜면 1탭 피드백. 관리자는 상단 "운영 현황" 패널. PWA(manifest, 서비스 워커는 화면만 캐시하고 `/api`는 항상 네트워크, 아이콘). 다른 테마 점수의 `%` 표기는 `점`으로 바꿈.
- 테스트 42개 통과(`cd backend; ..\.venv\Scripts\python.exe -m pytest -q`). PostgreSQL에서 마이그레이션 0002~0004 성공, 수집 70/70 성공, 피드백·관리자 API·watsonx 캐시 실제 확인.

### 8단계 배포 준비 (2026-12-21 오후) — 백업: `work\backup-step8`
- **개발용 compose**: 포트를 `127.0.0.1`로만 연다(DB 5432, API 8000, 화면 5173). 화면만 밖(LAN/Tailscale)에 열려면 `.env`에 `WEB_BIND=0.0.0.0`. 로그는 10MB×3개로 순환.
- **백엔드 운영 설정**: `LOG_LEVEL`, `ENABLE_DOCS`(운영 false → /docs 404), `CORS_ORIGINS`, `GET /api/ready`(DB까지 확인, 실패 시 503). uvicorn 워커 1개, Nginx 뒤 프록시 헤더(`FORWARDED_ALLOW_IPS`).
- **운영용 `compose.prod.yaml`**: 밖으로는 Nginx 80/443만. 서비스 db/backend/web/certbot. 비밀값은 서버 `.env`(예시 `.env.prod.example`), `POSTGRES_PASSWORD`·`DOMAIN` 없으면 실행 거부.
- **Nginx HTTPS `deploy/nginx/default.conf.template`**: 80→443 리다이렉트, Let's Encrypt 웹루트, HSTS·nosniff·DENY 헤더, gzip, 요청 제한(로그인 분당 10회, API 초당 10회), 정적 파일 캐시.
- **스크립트**: `deploy/init-letsencrypt.sh`(첫 인증서, `--self-signed`/`STAGING=1`), `deploy/backup-db.sh`(pg_dump, 14개 유지, 복원법 주석). `.gitattributes`로 `.sh`는 LF 고정.
- **CI 초안 `work/ci.yml`**: 백엔드 테스트(SQLite+PostgreSQL), 마이그레이션·임포트, 프론트 lint·빌드, 운영 이미지 빌드. `.github/workflows/ci.yml`로 직접 복사해야 함. `backend/requirements-dev.txt` 추가.
- **배포 가이드 `deploy/DEPLOY.md`**: Budgets → EC2 준비(스왑, 보안 그룹 22/80/443) → .env → 인증서 → 확인 → 백업 cron → 업데이트 배포.
- **검증**: 이 PC에서 운영 구성을 별도 프로젝트(`wsprod`)로 띄워 확인 후 삭제 — 모두 healthy, 301 리다이렉트, 보안 헤더, /api/ready 200, 백엔드 /docs 404, DB·API 포트 비공개, 로그인 7번째부터 429, 백업·복원 성공. 테스트 45개 통과.

### 선호 날씨 프로필 + 자연어 채팅 (2026-12-22) — 백업: `work\backup-profiles`(weather.py, main.py, schemas.py, App.jsx, README, HANDOFF. `rag.py`·`ai_guard.py`·`SunsetParts.jsx`·`api.js`는 백업 없이 소규모 추가만 함)
- **방향**: 사람마다 좋아하는 날씨가 달라서 테마별 전용 규칙 대신 "선호 날씨 프로필"(조건 묶음)을 공통 엔진이 예보와 비교한다. 노을은 기존 전용 규칙(`scoring.py`·`spotscore.py`) 그대로.
- **`backend/app/profiles.py`** (신규): 프리셋 8종 — 안개·맑은 하늘·비 오는 날·눈 오는 날·별 보기·일출·구름 구경·포근한 산책. 조건마다 이상 구간+허용 폭+가중치, 점수=가중 평균. 핵심 조건이 전부 안 맞으면 `나쁨`(34점)으로 제한(비가 없는데 "비 오는 날"이 보통으로 나오던 문제), 달이 밝으면 별 보기 최고 등급 제한(54점), 핵심 자료가 가중치 60% 미만이면 `판단 불가`. 달 밝기는 날짜로 계산(근사, 월출·월몰 미반영). 근거 문장은 등급 방향과 맞게 정렬.
- **날씨 수집 확장(`weather.py`)**: 가시거리·이슬점 차·강수량·적설·일출 + 평가 시간대 안의 안개/비/눈/뇌우 비율. 프로필별 시간대(안개 04~09, 별 20~23, 일출 전후 등).
- **`GET /api/profiles`**, 추천 API가 새 테마(`fog`, `clear_sky`, `rain`, `snow`, `sunrise`, `cloudscape`, `mild_walk`, `stargazing`) 지원. 응답에 `cautions`(불리한 근거) 추가. 장소 후보는 좌표가 확인된 전체(별 보기는 기존 후보 5곳 유지) — **장소 속성(빛공해·시야 등)은 확인된 값이 없어 점수에 안 넣고 안내문으로만 알림**.
- **`backend/app/nl_query.py`** (신규, 규칙 기반·무료): 문장에서 테마·날짜(오늘/내일/모레/요일/주말/M월 D일/N일 뒤)·출발지(시청·홍대·강남·잠실)·이동시간(1시간 반, 30분, 한 시간…, 근처/멀리) 추출. 부정문("안개 없는")·여러 조건·대중교통 요청은 안내 문구로 처리. 말하지 않은 값은 "기본값"으로 표시.
- **`POST /api/chat`** (`routes_chat.py`): 이해한 내용 → 추천 3곳(좋은 곳만) → 안 좋으면 "아쉽지만 오늘 밤은 별을 보기 힘들 것 같아요" + 데이터 근거 + 더 좋은 날(7일 내)·대신 볼 테마 제안 칩. 규칙으로 테마를 못 찾을 때만 watsonx로 분류(`ai_guard.guarded_theme_parse`: 하루 한도·기록 공유, 허용 키 밖 답은 버림). 못 알아들으면 예시와 함께 되묻기.
- **상세 AI 가이드 보정(`rag.py`)**: 새 테마에서 노을 팁이 섞이고 AI가 수치 없이 "희미한 안개"라고 짐작하던 문제 → 테마별 문서 분류, 프롬프트에 가시거리·습도·달 밝기 등 수치 제공, 수치 근거 없는 현상 언급 금지.
- **프론트**: 오른쪽 아래 💬 채팅(`ChatPanel.jsx/.css`) — "이렇게 이해했어요" 칩 → 답 → 추천 카드(누르면 채팅 조건으로 화면을 맞추고 기존 상세 열림) → 제안 칩. 테마 버튼 7개 추가, 노을 외 테마에서 노을 시각 안 보이게 가드.
- **검증**: 테스트 116개 통과(신규 71: 프로필·해석기·채팅·날씨 파싱, 규칙을 일부러 망가뜨려 테스트가 잡는지 확인). 실제 Open-Meteo·watsonx·브라우저로 확인(안개 3곳, 별 "아쉽지만" 설명, 카드→상세 가이드). 첫 질문은 테마별 예보를 새로 받아 5~9초(같은 테마 15분 내 재질문은 즉시).

### 예보 공유 구조 + 시간대 처리 (2026-12-22 저녁) — 백업: `work\backup-profiles\*.before-*.py`
- **예보 한 번만(`weather.py`)**: Open-Meteo 원본(16일 시간별)을 **격자(약 5km) 단위로 15분 캐시**하고, 날짜·테마 시간대는 `extract_weather()`(네트워크 없는 순수 함수)가 원본에서 잘라 계산. 같은 격자를 여러 스레드가 동시에 요청해도 격자별 잠금으로 1번만 받음. 새로 받기 실패하면 오래된 원본으로 계산해 `is_stale` 표시, 원본도 없으면 샘플. `_fetch_weather`·`_weather_cache`·`get_weather` 이름은 유지(테스트가 사용).
- **효과**: 첫 질문 5.9초, 이후 다른 테마 질문은 0.0초(이전엔 테마마다 5~9초).
- **지난 시간대는 내일로(`routes_chat.roll_past_window`)**: 오늘이고 평가 시간대(안개 04~09, 맑은 하늘 10~16 등)가 이미 끝났으면 내일 예보로 검색. 날짜 칩에 "시간대가 지나 내일로", 안내 문구 추가. 칩으로 고른 날짜는 그대로 존중. 응답 `weather.window_hours` 추가.
- **시간대 표시**: 채팅 근거 위에 "04:00–09:00 예보 기준", 안개 근거는 "가시거리가 가장 짧을 때 …"(시간대 안 최솟값임을 명시). 근거 제목은 최상위 등급에 맞게(좋음→"이런 점이 좋아요", 보통→"이렇게 판단했어요", 나쁨→"왜 그런가요?"). 달 구경(`moonlight`) 프로필 추가, 안개는 가시거리 1km 미만만 만점(2km는 '보통'까지).
- **사진**: 26곳 반영(사용자가 12곳 추가, 라이선스·촬영자 커먼즈 기록과 대조 검증, `jebudo` 키 오타·배곧 촬영자 표기 수정). **사진 없는 장소 17곳**은 일러스트 대체(갯골, 구봉도, 노을공원, 대명항, 동막, 마시안, 민머루, 선녀바위, 씨사이드파크, 아라마루, 양화, 월미, 전곡항, 정서진, 탄도항, 하나개, 행주산성). 사용자가 사진 작업은 중단하기로 함.
- **테스트 127개 통과**(채팅 테스트는 시각을 아침 7시로 고정해 시계 의존 제거).

### 날씨 성질 사전 + AI 자유 문장 해석 (2026-12-22 밤) — 백업: `work\backup-profiles\*.before-glossary.py`, `*.before-custom.py`, `*.before-nlai.*`
- `backend/app/knowledge/weather_glossary.json`: 시간대 6개 · 성질 23개(label/ask/aliases/opposite/basis/기본 기준값/자연 시간대) · 프리셋 9개. `profiles.py`가 읽어 프리셋을 만들며, 옛 손코딩 프리셋과 54,000회 무작위 비교로 점수가 같음을 확인.
- 임시 조합: `profiles.py`의 `CustomSpec`/`sanitize_spec`/`decode_spec`/`build_custom_profile`. 서버에 저장하지 않고 `theme=custom` + `spec`(`성질:가중치,…|피할 것,…|시간대`)으로 매번 복원. 목록 밖 값은 거부(API 422). 가중치 0.5~3, 최대 6개, 반대 조건 충돌은 센 쪽만, 가중치 2 이상은 핵심(전혀 안 맞으면 '나쁨' 상한).
- AI: `backend/app/nl_ai.py`. 규칙으로 테마를 못 찾은 문장만 호출 → 고정 JSON(`wants/avoids/time`) → 허용 목록으로 걸러 `CustomSpec`. 점수는 코드가 계산. 같은 문장 6시간 메모리 캐시, `ai_calls`에 제공자별 기록(`provider` 열, 마이그레이션 `20261222_0005`), 하루 한도는 제공자별(`WATSONX_DAILY_LIMIT`, `GEMINI_DAILY_LIMIT`).
- 제공자 전환(.env, 키는 사용자가 직접): `NL_PROVIDER=watsonx|gemini`(기본 watsonx), `GEMINI_API_KEY`, `GEMINI_MODEL`, `NL_AUTO_FALLBACK=true`(기본 꺼짐 — 켜면 사용자 문장이 Google로 나감).
- 채팅 화면: AI 해석은 '이렇게 이해했어요' 칩(성질·가중치·시간대)으로 표시, 칩의 ×로 조건을 빼고 다시 찾기(`overrides.spec`, AI 재호출 없음). 메인 화면에도 '내 취향 조건' 버튼이 선택 상태로 표시.
- 실제 watsonx 확인: 「답답한 마음을 날려버릴 시원하고 탁 트인 날」→ `clear_sky:2,clear_view:2` (1.8초). 「오늘 점심 뭐 먹지」→ 해석 없음 → 되묻기. 하루 한도(10회) 때문에 30문장 평가는 아직 못 함.
- 테스트 166개 통과, 프론트 빌드 통과(lint는 기존 경고 2개).

### GitHub + AWS 배포 완료 (2026-12-22 밤)
- **GitHub**: https://github.com/qlxmxm/WeatherSpot (공개, MIT). 공개 전 점검: 키·`.env` 없음(기록 포함), 사진 26장 Commons 메타데이터 대조, `NOTICE.md`(출처·라이선스), 커밋 작성자는 noreply 주소로 재작성(강제 푸시 1회). CI(`.github/workflows/ci.yml`) 전부 통과(PostgreSQL 외래 키 순서 테스트 오류 수정).
- **AWS**: 무료 플랜 + **시드니(`ap-southeast-2`)** — 무료 플랜은 서울 등 다른 리전을 쓰려면 유료 업그레이드가 필요해서 시드니로 결정. 계정은 AWS Builder ID(구글 로그인), MFA 등록. 무료 플랜은 크레딧 $100·**2027-06-22까지**(남은 크레딧은 콘솔 '청구'에서 확인). 이 계정 유형에는 Budgets가 없음(무료 플랜은 크레딧 초과 청구가 없는 구조).
- **서버**: EC2 `t3.small`, Ubuntu 24.04, 25GiB, 스왑 2GB, 탄력적 IP `13.55.61.194`, 보안 그룹 22(내 IP만)·80·443, 키 `C:\Users\User\.ssh\weatherspot-key.pem`(저장소에 넣지 말 것), 서버 접속: `ssh -i $HOME\.ssh\weatherspot-key.pem ubuntu@weatherspot-2612.duckdns.org`.
- **도메인**: DuckDNS `weatherspot-2612.duckdns.org`(탄력적 IP를 가리킴). DuckDNS token은 비밀.
- **HTTPS**: Let's Encrypt 실제 인증서 발급·자동 갱신 확인. 이 과정에서 `deploy/init-letsencrypt.sh`의 certbot entrypoint 버그(발급 단계가 무한 대기)를 고쳤다.
- **서버 상태**: `~/WeatherSpot`(git clone), `.env`는 서버에서 만들었고(DB 비번·JWT는 서버에서 무작위 생성, 화면에 출력 안 함) `ADMIN_EMAILS`·`LETSENCRYPT_EMAIL`은 사용자 이메일. AI(watsonx)는 꺼짐. 서울 공원 14곳은 `backend/data/seoul_places.json`에서 백엔드 시작 때 없는 것만 추가(원래 개발 DB에서 한 번 복사했었음. 개발 DB와 서버 DB는 `places` 열 순서가 달라 복사할 땐 열 이름을 명시해야 함).
- **자동 백업**: 서버 crontab `30 4 * * *`(서버 시간 UTC = KST 13:30), `backups/`에 14개 유지. 서버가 사라지면 백업도 사라지므로 평가 끝나기 전에 내 PC로 복사.
- **업데이트 방법**: 로컬에서 커밋·푸시 → 서버에서 `cd ~/WeatherSpot && git pull && docker compose -f compose.prod.yaml up -d --build`.
- **평가 후 정리**(요금·보안): EC2 인스턴스 종료 + 탄력적 IP 해제 + DuckDNS 도메인 삭제/변경 + 키 페어·보안 그룹 삭제(`deploy/DEPLOY.md` 7번).
- 직접 확인 필요: 사이트 가입 후 운영 현황 화면, 휴대폰 홈 화면 추가(PWA).

## 사용자가 할 일
- `.env`에 `ADMIN_EMAILS=본인 이메일` 추가 후 `docker compose up -d` (필요하면 `WATSONX_DAILY_LIMIT` 조정). 예시는 `.env.example`.
- `http://localhost:5173`에서 화면 확인(노을 카드, 피드백 버튼, 운영 현황, 홈 화면 추가).
- 후보지 현장/지도 확인 → CSV에 `verified=Y`, `verified_at`, 값 입력 → 컨테이너 재시작하면 반영. `jangwhari`(장화리)는 좌표를 직접 넣어야 함.

## 알려진 한계 (다음에 풀 것)
- 프로필 점수 값(허용 폭·가중치)은 검증 안 된 경험칙. 별·안개 등은 피드백 수집 대상이 아직 노을뿐이라 보정 근거가 없음. 빛공해·안개 명소 같은 장소 속성은 출처 확인 전까지 미반영.
- AI가 '시원하고 탁 트인'을 맑은 하늘·시야로만 옮기는 등 해석이 거칠 수 있음(기온 쪽 성질은 선선함/추움/따뜻함뿐). 칩으로 사용자가 고치는 구조로 보완.
- 달 밝기는 근사(월출·월몰 시각 없음). 장소별 안개 차이는 약 5km 격자 단위.
- 점수 규칙이 굵어서(구름 56~85%가 모두 같은 구간) 같은 날 대부분 장소가 같은 점수. 서쪽 시야(`west_openness`) 값이 들어가야 차이가 남. 동점은 가까운 순. 규칙 세분화는 피드백이 쌓인 뒤 근거를 보고 결정.
- 초미세먼지(pm25) 입력이 아직 없음(Open-Meteo Air Quality API 연결 후보).
- watsonx 실제 남은 무료 한도는 IBM 콘솔에서만 확인 가능(서버는 자기 호출만 셈).
- 시간 계산은 서버 기준 KST. 여러 워커로 늘려도 수집은 DB 유니크로 1번만 실행되지만, 수집 스레드는 워커마다 뜸.
- 서버는 시드니 리전이라 한국에서 응답이 조금 느림(무료 플랜 제약).

## 다음 작업 (계획)
- **구조 개선은 ②③ 완료**(성질 사전, AI 해석+칩). 남은 것: ④ 한국어 예시 30문장 실제 watsonx 측정(하루 한도 10회라 사용자 승인 후 한도 조정/나눠서), 임베딩(한도가 병목일 때), 원거리 날짜 안개 '가능성' 문구.
- 수집기도 새 프로필용 원본 예보를 미리 받아 두게 할지는 미정(지금 수집기는 노을 스냅샷 전용).
- 9단계 AWS 배포 완료(위 섹션). 남은 것: 직접 확인(가입·PWA), watsonx 서버 연결(키는 사용자가 서버 `.env`에), 한국어 30문장 평가, 점수 기준 보정.
- 운영 확장: 웹 푸시, 피드백 기반 점수 보정.

## 환경 메모
- Docker Desktop 디스크 이미지 `D:\DockerData\DockerDesktopWSL`. 내장 터미널에서 `cd D:\WeatherSpot; docker compose up -d --build`.
- 테스트는 루트 `.venv`(pytest·httpx 설치됨) 사용. `backend\.venv`는 의존성이 없음.
- 확인용 `work\rec.json` 삭제함.
