# WeatherSpot — 날씨로 고르는 서울 근교 장소 추천

> IBM x RedHat AX Academy 최종 프로젝트 (1인 개발)
> 배포: **https://weatherspot-2612.duckdns.org** (AWS EC2 무료 플랜, 평가 기간 동안 운영)

"오늘 노을이 예쁠까?", "안개 낀 고요한 풍경이 보고 싶어", "별이 잘 보이는 밤은 언제지?"처럼 **날씨가 좋은 이유와 함께** 갈 만한 곳을 골라 줍니다.
점수는 확률(%)이 아니라 **등급(매우 좋음 / 좋음 / 보통 / 나쁨 / 판단 불가) + 한 줄 근거**로 보여 주고, 확인하지 못한 장소 정보(주차·화장실·차박·시야)는 "미확인"으로 표시합니다.

## 주요 기능
| 기능 | 설명 |
| --- | --- |
| 노을 추천 | 일몰 시각 기준 구름·강수·시야 등으로 점수화, 백그라운드 수집기가 하루 3번(08:00, 14:00, 일몰 2시간 전) 예보 스냅샷 저장 |
| 선호 날씨 프로필 9종 | 안개, 맑은 하늘, 비 오는 날, 눈 오는 날, 달 구경, 별 보기, 일출, 구름 구경, 포근한 산책 |
| 자유 문장 채팅 | "혼자서 안개 자욱한 경치를 느끼고 싶어, 차로 1시간"처럼 말하면 날짜·출발지·이동시간까지 이해하고 TOP 3를 추천. 결과가 나쁘면 이유를 데이터로 설명하고 더 좋은 날을 제안 |
| AI 문장 해석 | 규칙으로 못 알아듣는 기분·긴 문장은 AI가 "원하는 날씨 성질" JSON으로만 바꾸고, 점수는 항상 코드가 계산. "이렇게 이해했어요" 칩에서 조건을 빼고 다시 찾기 |
| 피드백 수집 | 로그인한 사용자가 다녀온 뒤 "좋았어요/보통/별로"를 남기면 예측 등급과 비교(적중률은 관리자 화면) |
| 운영 현황 | 관리자(`ADMIN_EMAILS`)만: 수집 성공률, AI 호출·토큰, 피드백 적중률 |
| 기타 | 장소별 즐겨찾기, 지도(OpenStreetMap), 장소 사진(저작자 표기), PWA(홈 화면 추가) |

## 설계 원칙
1. **점수·등급은 규칙(코드)이 계산합니다.** AI는 문장을 고정된 JSON(원하는 날씨 성질·가중치·시간대)으로 바꾸는 보조 역할만 하고, 목록 밖의 값은 모두 버립니다.
2. **날씨 성질 사전(`backend/app/knowledge/weather_glossary.json`)** 하나를 점수 규칙, AI 프롬프트, 화면 칩이 함께 씁니다. 각 성질에 "정의 / 경험칙" 근거를 표시했고, 기준값은 검증 전 경험칙입니다.
3. **확인되지 않은 속성은 점수에 넣지 않습니다.** 장소 속성은 직접 확인한 값(`verified=Y`)만 사용합니다.
4. **무료 한도를 지킵니다.** AI 호출은 하루 상한(`WATSONX_DAILY_LIMIT`)과 6시간 캐시, 제공자별 기록(`ai_calls`)으로 보호하고, 키가 없거나 한도를 넘으면 로컬 규칙·RAG로 대체합니다.

## 기술 스택
- **프런트엔드:** React 19, Vite, TanStack Query, axios, react-leaflet, PWA(service worker)
- **백엔드:** FastAPI, Pydantic, SQLAlchemy 2, Alembic, JWT(Argon2 해시)
- **데이터:** PostgreSQL 17, Chroma(방문 안내 RAG), Open-Meteo 예보 API, OpenStreetMap
- **AI(선택):** IBM watsonx.ai(기본) 또는 Google Gemini — `.env`의 `NL_PROVIDER`로 전환
- **운영:** Docker Compose, Nginx, Let's Encrypt(HTTPS 자동 갱신), GitHub Actions CI, AWS EC2

## 폴더 구조
```
backend/app/        API·점수 엔진(profiles.py, scoring.py)·채팅(routes_chat.py, nl_query.py, nl_ai.py)·수집기(collector.py)
backend/app/knowledge/   날씨 성질 사전, 방문 안내 문서
backend/data/       장소 데이터(sunset_candidates.csv, seoul_places.json)
backend/tests/      pytest 168개
backend/alembic/    DB 마이그레이션
frontend/src/       화면(App.jsx, ChatPanel.jsx)
deploy/             운영 서버 가이드(DEPLOY.md), 인증서·백업 스크립트, nginx 설정
.github/workflows/  CI (백엔드 SQLite·PostgreSQL 테스트, 프런트 lint·빌드, 운영 이미지 빌드)
```

## 로컬에서 실행 (Docker Compose)
1. `.env.example`을 `.env`로 복사하고 `JWT_SECRET`을 32자 이상 무작위 값으로 바꿉니다. AI(watsonx)는 켜지 않으면 비활성입니다.
2. 프로젝트 루트에서 `docker compose up -d --build`
3. `http://localhost:5173` (API 문서는 `http://localhost:8000/docs`)

포트는 `127.0.0.1`에만 열립니다. DB 마이그레이션과 장소 가져오기는 백엔드 시작 때 자동으로 실행됩니다.

### 개발 모드
1. `docker compose up -d db`
2. `backend`에서 가상환경을 켜고 `alembic upgrade head` 후 `python -m uvicorn app.main:app --reload`
3. `frontend`에서 `npm run dev`

### 테스트
```
cd backend && python -m pytest -q          # 168개 (SQLite). CI는 PostgreSQL에서도 실행
cd frontend && npm run lint && npm run build
```

## 자유 문장 해석(AI) 설정
- 기본은 watsonx입니다. `.env`에 `WATSONX_ENABLED=true`와 키·프로젝트 정보를 넣으면 켜집니다(예시는 `.env.example`). IBM 무료(Lite) 한도 안에서만 쓰고, 키는 `.env`에만 둡니다.
- `NL_PROVIDER=gemini`로 바꾸고 `GEMINI_API_KEY`, `GEMINI_MODEL`을 넣으면 Gemini를 씁니다.
- `NL_AUTO_FALLBACK=true`는 한도 초과·실패 때 다른 제공자로 자동 전환합니다. **사용자 문장이 외부(Google)로 전송되므로 기본은 꺼짐**입니다.
- 규칙으로 알아듣는 문장(노을, 안개, 별 등)은 AI를 부르지 않습니다.

## 운영 배포 (AWS)
- `compose.prod.yaml`: 밖으로는 Nginx(80/443)만 열리고 DB·백엔드는 내부 네트워크에서만 접근합니다. 운영에서는 `/docs`가 꺼집니다.
- `deploy/init-letsencrypt.sh`: 첫 HTTPS 인증서 발급(`STAGING=1`로 연습 가능), 이후 certbot이 자동 갱신
- `deploy/backup-db.sh`: PostgreSQL 백업(최근 14개 유지), 서버 crontab에 매일 실행
- 순서별 안내는 **[deploy/DEPLOY.md](deploy/DEPLOY.md)**. 이 프로젝트는 AWS 무료 플랜(시드니 리전) + DuckDNS 도메인으로 배포했고, 평가가 끝나면 서버와 탄력적 IP를 삭제합니다.

## 데이터와 출처
- 날씨: [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, 15분 캐시, 같은 격자(약 5km)는 한 번만 요청)
- 장소 좌표: OpenStreetMap (ODbL). 노을 후보 30곳(`sunset_candidates.csv`, 좌표 없는 1곳은 건너뜀)과 서울 도심 공원 14곳(`seoul_places.json`)
- 사진: Wikimedia Commons(한국관광공사 공공누리 제1유형 포함) 26장을 원본 주소로 불러오며, 촬영자·라이선스·링크를 화면에 표시합니다. 사진이 없는 장소는 일러스트로 대체합니다.
- 자세한 출처와 라이선스는 **[NOTICE.md](NOTICE.md)**, 코드 라이선스는 MIT(`LICENSE`)입니다.

## API 요약
- `GET /api/health`, `GET /api/ready`
- `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- `GET /api/places`, `GET /api/places/{id}`, `GET /api/recommendations`, `GET /api/profiles`
- `POST /api/chat` — 문장 한 줄로 추천(이해한 내용·근거·제안 포함)
- 로그인 필요: 즐겨찾기(`/api/me/favorites`), 피드백, 관리자 통계(`/api/admin/stats`)

## 알려진 한계
- 프로필 기준값(허용 폭·가중치)은 검증되지 않은 경험칙입니다. 피드백이 쌓이면 보정할 계획입니다.
- 안개 등은 2일 이상 먼 예보에서 정확도가 낮습니다. 달 밝기는 근사 계산(월출·월몰 미반영)입니다.
- 장소별 날씨 차이는 약 5km 격자 단위입니다. 빛공해·조용함 같은 장소 속성은 출처 확인 전까지 점수에 넣지 않습니다.
- 이동시간은 자동차 기준 추정값(직선거리 기반)입니다. 비밀번호 찾기와 이메일 인증은 없습니다.
- 서버는 한국이 아닌 시드니 리전(무료 플랜 제약)에 있어 응답이 조금 느릴 수 있습니다.
