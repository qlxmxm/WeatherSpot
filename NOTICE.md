# 출처와 라이선스 (Third-party notices)

이 저장소의 코드·문서 라이선스는 `LICENSE` 파일을 따릅니다(없으면 별도 허락 없이 재사용할 수 없습니다). 아래 외부 데이터·자료는 각자의 조건을 따릅니다.

| 자료 | 용도 | 조건 / 표기 |
| --- | --- | --- |
| [Open-Meteo](https://open-meteo.com/) 예보 API | 날씨 예보 | CC BY 4.0 표기("Weather data by Open-Meteo", 화면 하단). 무료 API는 비상업 용도 |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | 장소 좌표·OSM ID(`backend/data/*.csv`), 지도 타일 | ODbL — "© OpenStreetMap contributors" 표기(지도·화면 하단). 타일은 [OSM 타일 정책](https://operations.osmfoundation.org/policies/tiles/), 좌표 가져오기는 [Nominatim 정책](https://operations.osmfoundation.org/policies/nominatim/)을 따름 |
| [Wikimedia Commons](https://commons.wikimedia.org/) 사진 26장 | 장소 카드·상세 사진 | 저장하지 않고 원본 주소로 불러옴. 파일명·촬영자·라이선스·링크를 사진마다 화면에 표시(`frontend/src/App.jsx`의 `commonsPhoto`). 라이선스: CC BY / CC BY-SA 2.0·3.0·4.0, CC0, 퍼블릭 도메인, 공공누리 제1유형(한국관광공사). 2026-12-22에 Commons 메타데이터와 대조 확인 |
| 장소 설명·방문 안내(`visit_guides.json`)·날씨 성질 사전(`weather_glossary.json`) | 추천 근거·안내문 | 이 프로젝트가 직접 작성. 임계값은 검증 전 경험칙이며 `basis` 필드에 정의/경험칙을 구분해 둠 |
| 장소 속성(주차·화장실·차박·서쪽 시야 등) | 상세 정보 | 직접 확인한 값만 표시. 확인 전은 '미확인'(CSV `verified` 열) |
| 오픈소스 라이브러리 | 앱 구동 | FastAPI, SQLAlchemy, React, Vite, Leaflet, LangChain 등 각 라이선스(대부분 MIT/BSD/Apache-2.0). 의존성 목록은 `backend/requirements*.txt`, `frontend/package.json` |

외부 AI 서비스(IBM watsonx.ai, 선택 시 Google Gemini)는 기본 꺼짐이며, 켜면 질문 문장과 장소·날씨 요약이 해당 서비스로 전송됩니다. API 키는 `.env`에만 두며 저장소에 올리지 않습니다.
