import logging
import math
from collections import OrderedDict
from datetime import date, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Annotated
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .auth import get_current_user
from .database import SessionLocal, get_db
from .models import Favorite, Place, User
from .schemas import (
    HealthResponse,
    FavoriteStateResponse,
    LocationResponse,
    PlaceDetailResponse,
    PlaceResponse,
    RecommendationFilters,
    RecommendationsResponse,
)
from .routes_auth import router as auth_router
from .routes_feedback import router as feedback_router
from .routes_admin import router as admin_router
from .routes_chat import router as chat_router
from .ai_guard import guarded_visit_guide
from .collector import collector
from .predictions import is_fresh, latest_snapshot_weather
from .profiles import PROFILES, catalog as profile_catalog, profile_window, resolve_profile, score_criteria
from .settings import settings
from .spotscore import sunset_assessment
from .weather import get_weather, get_weather_for_places

ORIGINS = {
    "city-hall": {"label": "시청", "latitude": 37.5665, "longitude": 126.9780},
    "hongdae": {"label": "홍대입구", "latitude": 37.5572, "longitude": 126.9254},
    "gangnam": {"label": "강남역", "latitude": 37.4979, "longitude": 127.0276},
    "jamsil": {"label": "잠실역", "latitude": 37.5133, "longitude": 127.1001},
}

logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")

app = FastAPI(
    title="Weather Spot API",
    version="0.4.0",
    docs_url="/docs" if settings.enable_docs else None,
    redoc_url="/redoc" if settings.enable_docs else None,
    openapi_url="/openapi.json" if settings.enable_docs else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(feedback_router)
app.include_router(admin_router)
app.include_router(chat_router)

SAMPLE_PLACES = [
    {"id": "seoul-forest", "name": "서울숲", "area": "성수동", "kind": "공원", "distance_km": 3.8, "tags": ["산책", "피크닉", "사진"], "themes": ["walk", "photo"], "description": "초록이 짙어진 산책길과 잔잔한 호숫가를 함께 만나요.", "emoji": "🌿", "color": "sage"},
    {"id": "eungbong", "name": "응봉산 팔각정", "area": "성동구", "kind": "전망대", "distance_km": 5.2, "tags": ["노을", "야경", "전망"], "themes": ["sunset", "night", "photo"], "description": "시야가 맑은 오늘, 한강 위로 번지는 저녁빛을 담기 좋아요.", "emoji": "🌇", "color": "peach"},
    {"id": "seoul-ro", "name": "서울로 7017", "area": "중구", "kind": "산책로", "distance_km": 4.1, "tags": ["산책", "도시 풍경", "야경"], "themes": ["walk", "night", "photo"], "description": "바람이 약해 가볍게 걷기 좋고, 해가 진 뒤 도심 불빛도 멋져요.", "emoji": "🌃", "color": "blue"},
    {"id": "namsan", "name": "남산 둘레길", "area": "용산구", "kind": "숲길", "distance_km": 6.6, "tags": ["숲길", "산책", "전망"], "themes": ["walk", "photo"], "description": "비 예보가 낮아 초록 숲길을 여유롭게 걷기 좋은 날이에요.", "emoji": "🌲", "color": "sage"},
    {"id": "banpo", "name": "반포한강공원", "area": "서초구", "kind": "한강공원", "distance_km": 8.7, "tags": ["노을", "피크닉", "야경"], "themes": ["sunset", "night", "walk"], "description": "해 질 무렵 강바람을 맞으며 산책하거나 피크닉하기 좋아요.", "emoji": "🌉", "color": "peach"},
    {"id": "seokchon", "name": "석촌호수", "area": "송파구", "kind": "호수공원", "distance_km": 10.4, "tags": ["산책", "사진", "호수"], "themes": ["walk", "photo"], "description": "구름이 적당해 호수에 비치는 도심 풍경을 담기 좋습니다.", "emoji": "🦢", "color": "blue"},
]
THEMES = {
    "all": "전체 추천", "walk": "산책", "photo": "사진", "sunset": "노을",
    "night": "야경", "picnic": "피크닉", "stargazing": "별멍", "drive": "드라이브",
    "car_camping": "차박",
    # 선호 날씨 프로필(profiles.py). 장소 속성이 아니라 예보 적합도로 고른다.
    "fog": "안개", "clear_sky": "맑은 하늘", "rain": "비 오는 날", "snow": "눈 오는 날",
    "sunrise": "일출", "moonlight": "달 구경", "custom": "내 취향 조건", "cloudscape": "구름 구경", "mild_walk": "포근한 산책",
}
THEME_PLACE_IDS = {
    "picnic": {"seoul-forest", "banpo", "seokchon", "yeouido-hanggang", "olympic-park", "haneul-park", "bukseoul-dreamforest", "childrens-grand-park"},
    "stargazing": {"eungbong", "naksan-park", "haneul-park", "namsan", "banpo"},
}
PLACE_COLUMNS = (
    "id", "name", "area", "kind", "distance_km", "tags", "themes",
    "description", "emoji", "color", "latitude", "longitude", "osm_id", "source",
    "west_openness", "parking", "toilet", "car_camping", "verified", "verified_at",
)
# 추천 대상: 좌표가 확인된 장소(OSM 지오코딩 또는 노을 후보 CSV). 없으면 샘플 전체.
RANKABLE_SOURCES = {"openstreetmap", "curated"}
TILE_CACHE_TTL_SECONDS = 7 * 24 * 60 * 60
TILE_CACHE_MAX_ENTRIES = 1024
tile_cache: OrderedDict[tuple[int, int, int], tuple[float, bytes]] = OrderedDict()
tile_cache_lock = Lock()


@app.on_event("startup")
def initialize_database():
    with SessionLocal() as session:
        if session.scalar(select(Place.id).limit(1)) is None:
            session.add_all(Place(**place) for place in SAMPLE_PLACES)
            session.commit()


@app.on_event("startup")
def start_collector():
    if settings.collector_enabled:
        collector.start()


@app.on_event("shutdown")
def stop_collector():
    collector.stop()


@app.get("/api/health", response_model=HealthResponse)
def health_check():
    return {"status": "ok", "service": "weather-spot-api"}


@app.get("/api/ready", response_model=HealthResponse, responses={503: {"description": "DB 연결 실패"}})
def readiness_check():
    """운영 헬스체크: DB 까지 연결되는지 확인한다. (/api/health 는 프로세스 생존만 확인)"""
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logging.getLogger("weatherspot.health").warning("readiness check failed: %s", type(error).__name__)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database unavailable") from error
    return {"status": "ok", "service": "weather-spot-api"}


@app.get("/api/map-tiles/{zoom}/{x}/{y}.png", responses={200: {"content": {"image/png": {}}}})
def openstreetmap_tile(zoom: int, x: int, y: int, request: Request):
    if zoom < 0 or zoom > 19:
        raise HTTPException(status_code=404, detail="Map tile not found.")
    tile_count = 1 << zoom
    if x < 0 or y < 0 or x >= tile_count or y >= tile_count:
        raise HTTPException(status_code=404, detail="Map tile not found.")

    key = (zoom, x, y)
    now = monotonic()
    with tile_cache_lock:
        cached = tile_cache.get(key)
        if cached and now - cached[0] < TILE_CACHE_TTL_SECONDS:
            tile_cache.move_to_end(key)
            return Response(cached[1], media_type="image/png", headers={"Cache-Control": "public, max-age=604800"})
        if cached:
            tile_cache.pop(key, None)

    referer = request.headers.get("referer", "http://localhost:5173/")
    tile_request = UrlRequest(
        f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png",
        headers={
            "User-Agent": "WeatherSpot/0.1 local non-commercial map proxy",
            "Referer": referer,
            "Accept": "image/png",
        },
    )
    try:
        with urlopen(tile_request, timeout=12) as tile_response:
            image_bytes = tile_response.read()
    except (HTTPError, URLError, TimeoutError) as error:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Map tiles are temporarily unavailable.") from error

    with tile_cache_lock:
        tile_cache[key] = (monotonic(), image_bytes)
        tile_cache.move_to_end(key)
        while len(tile_cache) > TILE_CACHE_MAX_ENTRIES:
            tile_cache.popitem(last=False)
    return Response(image_bytes, media_type="image/png", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/api/places", response_model=list[PlaceResponse])
def list_places():
    with SessionLocal() as session:
        places = session.scalars(select(Place).order_by(Place.name)).all()
        return [{column: getattr(place, column) for column in PLACE_COLUMNS} for place in places]


@app.get("/api/me/favorites", response_model=list[PlaceResponse])
def list_favorites(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    statement = (
        select(Place)
        .join(Favorite, Favorite.place_id == Place.id)
        .where(Favorite.user_id == user.id)
        .order_by(Favorite.created_at.desc())
    )
    places = session.scalars(statement).all()
    return [{column: getattr(place, column) for column in PLACE_COLUMNS} for place in places]


@app.put("/api/me/favorites/{place_id}", response_model=FavoriteStateResponse)
def save_favorite(
    place_id: str,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    if session.get(Place, place_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="장소를 찾을 수 없습니다.")
    favorite = session.get(Favorite, (user.id, place_id))
    if favorite is None:
        session.add(Favorite(user_id=user.id, place_id=place_id))
        session.commit()
    return {"saved": True}


@app.delete("/api/me/favorites/{place_id}", response_model=FavoriteStateResponse)
def remove_favorite(
    place_id: str,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    favorite = session.get(Favorite, (user.id, place_id))
    if favorite is not None:
        session.delete(favorite)
        session.commit()
    return {"saved": False}


@app.get("/api/profiles")
def list_profiles():
    """선택 가능한 선호 날씨 프로필(노을 포함)과 평가 시간대."""
    return profile_catalog()


@app.get("/api/locations", response_model=list[LocationResponse])
def list_locations():
    return [{"id": key, **origin} for key, origin in ORIGINS.items()]


@app.get("/api/places/{place_id}", response_model=PlaceDetailResponse)
def place_detail(
    place_id: str,
    visit_date: date | None = Query(default=None),
    theme: str = Query(default="all"),
    location: str = Query(default="city-hall"),
    travel_time_minutes: int = Query(default=60, ge=15, le=300),
    spec: str | None = Query(default=None, max_length=200),
):
    visit_date = visit_date or date.today()
    _validate_visit_date(visit_date)
    if theme not in THEMES:
        raise HTTPException(status_code=422, detail="지원하지 않는 테마입니다.")
    if location not in ORIGINS:
        raise HTTPException(status_code=422, detail="지원하지 않는 출발 지역입니다.")
    profile = resolve_theme_profile(theme, spec)
    window = custom_window(theme, profile)
    with SessionLocal() as session:
        place = session.get(Place, place_id)
        if place is None:
            raise HTTPException(status_code=404, detail="장소를 찾을 수 없습니다.")
        place_info = {column: getattr(place, column) for column in PLACE_COLUMNS}

    place_info["distance_km"] = distance_km(ORIGINS[location], place)
    weather = (get_weather(place.latitude, place.longitude, place.area, visit_date.isoformat(), theme, window) if place.latitude is not None
               else get_weather(visit_date=visit_date.isoformat(), theme=theme, window=window))
    if theme == "sunset":
        best_time = f"노을 시간대 {weather['sunset'] or '일몰 전후'}"
    elif profile is not None:
        best_time = f"{weather.get('forecast_window') or '선택한 날짜'} 예보 기준"
    elif theme in {"night", "car_camping"}:
        best_time = "저녁 시간대 (선택한 날짜 예보 기준)"
    else:
        best_time = "선택한 날짜의 낮 시간대 예보 기준"

    estimated_drive_minutes = estimate_drive_minutes(place_info["distance_km"])
    guide_theme = f"custom:{spec}" if theme == "custom" else theme  # 조건이 다르면 안내문 캐시도 달라야 한다
    guide_result = guarded_visit_guide(place_info, weather, guide_theme, visit_date.isoformat(), estimated_drive_minutes)

    rain_probability = weather["rain_probability"]
    if rain_probability is None:
        weather_tip = "강수 확률 정보를 가져오지 못했어요. 출발 전 예보를 확인해 주세요."
    elif rain_probability <= 20:
        weather_tip = "강수 예보가 낮아 야외 활동하기 좋아요."
    else:
        weather_tip = "비 예보가 있어 우산과 실내 대안을 챙겨주세요."
    return {
        **place_info,
        "best_time": best_time,
        "weather_tip": f"{visit_date.isoformat()} 예보: {weather_tip} 바람 {weather['wind_speed']}m/s, 강수확률 {weather['rain_probability']}%.",
        "checklist": visit_checklist(place_info),
        "guide": guide_result["guide"],
        "guide_source": guide_result["source"],
        "guide_citations": guide_result["citations"],
        "visit_date": visit_date.isoformat(),
        "selected_theme": theme,
        "estimated_drive_minutes": estimated_drive_minutes,
    }


def visit_checklist(place_info: dict) -> list[str]:
    items = ["운영·통행 안내 확인", "날씨에 맞는 옷과 물"]
    labels = {"parking": "주차", "toilet": "화장실"}
    for key, label in labels.items():
        value = place_info.get(key, "미확인")
        items.append(f"{label} {value}" if value != "미확인" else f"{label} 여부 사전 확인 (미확인)")
    return items


def distance_km(origin, place):
    if place.latitude is None or place.longitude is None:
        return place.distance_km
    earth_radius = 6371
    origin_lat = math.radians(origin["latitude"])
    place_lat = math.radians(place.latitude)
    delta_lat = math.radians(place.latitude - origin["latitude"])
    delta_lon = math.radians(place.longitude - origin["longitude"])
    value = math.sin(delta_lat / 2) ** 2 + math.cos(origin_lat) * math.cos(place_lat) * math.sin(delta_lon / 2) ** 2
    return round(earth_radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value)), 1)


def _validate_visit_date(visit_date: date):
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    if visit_date < today:
        raise HTTPException(status_code=422, detail="방문 날짜는 오늘 이후로 선택해 주세요.")
    if visit_date > today + timedelta(days=15):
        raise HTTPException(status_code=422, detail="날짜별 예보는 최대 16일까지만 조회할 수 있어요.")


def resolve_theme_profile(theme: str, spec: str | None):
    """프리셋 프로필이거나(theme=custom 이면 spec 으로 복원한) 임시 프로필. 프로필이 아닌 테마는 None."""
    try:
        return resolve_profile(theme, spec)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"날씨 조건 형식이 올바르지 않아요: {exc}")


def custom_window(theme: str, profile):
    return profile_window(profile) if theme == "custom" and profile is not None else None


def assessment_fields(assessment: dict) -> dict:
    """노을 평가(골든아워 시각 포함)와 선호 날씨 프로필 평가(등급 + 유의사항)를 응답 필드로 바꾼다."""
    if "golden_start" in assessment:
        return {
            "grade": assessment["grade"],
            "golden_start": assessment["golden_start"],
            "sunset_time": assessment["sunset_time"],
            "afterglow_end": assessment["afterglow_end"],
            "tips": assessment["tips"],
        }
    return {"grade": assessment["grade"], "tips": assessment["notes"], "cautions": assessment.get("against", [])}


def estimate_drive_minutes(distance: float) -> int:
    # Approximation from straight-line distance; no routing provider is configured.
    return max(5, round(distance * 1.8 / 30 * 60))


def theme_matches(place: Place, theme: str) -> bool:
    if theme == "all" or theme in place.themes:
        return True
    if theme in THEME_PLACE_IDS:
        return place.id in THEME_PLACE_IDS[theme]
    if theme == "drive" or theme == "custom" or theme in PROFILES:
        return place.latitude is not None and place.longitude is not None
    # Do not label a park as an overnight campsite without verified camping data.
    return False


@app.get("/api/recommendations", response_model=RecommendationsResponse)
def recommendations(filters: Annotated[RecommendationFilters, Query()]):
    selected_theme = filters.theme
    location = filters.location
    radius_km = filters.radius_km
    visit_date = filters.visit_date
    travel_time_minutes = filters.travel_time_minutes
    _validate_visit_date(visit_date)
    origin = ORIGINS[location]
    profile = resolve_theme_profile(selected_theme, filters.spec)
    window = custom_window(selected_theme, profile)
    weather = get_weather(origin["latitude"], origin["longitude"], f"서울 · {origin['label']}", visit_date.isoformat(), selected_theme, window)

    with SessionLocal() as session:
        places = session.scalars(select(Place)).all()
        snapshots = latest_snapshot_weather(session, [p.id for p in places], visit_date) if selected_theme == "sunset" else {}
    located = [place for place in places if place.source in RANKABLE_SOURCES and place.latitude is not None]
    if located:
        places = located

    matching = [
        place for place in places
        if theme_matches(place, selected_theme)
        and distance_km(origin, place) <= radius_km
        and estimate_drive_minutes(distance_km(origin, place)) <= travel_time_minutes
    ]

    # 노을: 백그라운드 수집 스냅샷이 2시간 이내면 그대로 쓰고, 나머지만 실시간 조회.
    # 실시간 조회가 실패(샘플값)하면 오래된 스냅샷이라도 쓴다(is_stale=True).
    fresh = {pid: w for pid, (at, w) in snapshots.items() if is_fresh(at)}
    need_live = [place for place in matching if place.id not in fresh]
    place_weather = get_weather_for_places(need_live, {**origin, "label": f"서울 · {origin['label']}"}, visit_date.isoformat(), selected_theme, window)
    for place in need_live:
        if place_weather.get(place.id, {}).get("source") == "sample" and place.id in snapshots:
            place_weather[place.id] = {**snapshots[place.id][1], "is_stale": True}
    place_weather.update(fresh)

    def suitability(place):
        w = place_weather.get(place.id, weather)
        place_distance = distance_km(origin, place)
        drive_minutes = estimate_drive_minutes(place_distance)
        move_reason = f"예상 차 이동 {drive_minutes}분 · 직선거리 {place_distance}km"
        if selected_theme == "sunset":
            assessment = sunset_assessment(place, w, visit_date)
            if assessment is not None:
                return assessment["points"], [*assessment["reasons"], move_reason], place_distance, drive_minutes, assessment
        if profile is not None:
            result = score_criteria(profile, w, visit_date)
            return result.points, [*result.reasons, move_reason], place_distance, drive_minutes, {"grade": result.grade, "notes": result.notes, "against": result.against}
        score = 50
        reasons = []
        rain_probability = w["rain_probability"]
        if rain_probability is None:
            reasons.append("강수 확률 자료 없음")
        elif rain_probability <= 20:
            score += 14
            reasons.append(f"강수 확률 낮음 ({rain_probability}%)")
        else:
            score -= 18
            reasons.append(f"비 가능성 주의 ({rain_probability}%)")

        if w["wind_speed"] < 3:
            score += 8
            reasons.append(f"바람 약함 ({w['wind_speed']}m/s)")
        elif w["wind_speed"] >= 7:
            score -= 12
            reasons.append(f"강한 바람 주의 ({w['wind_speed']}m/s)")
        else:
            score += 2
            reasons.append(f"바람 보통 ({w['wind_speed']}m/s)")

        temperature = w.get("temperature")
        if temperature is None:
            reasons.append("기온 적합도 자료 없음")
        elif temperature < 5 or temperature >= 32:
            score -= 10
            reasons.append(f"기온 주의 ({temperature}°C)")
        elif 10 <= temperature <= 25:
            score += 5
            reasons.append(f"야외 활동에 무난한 기온 ({temperature}°C)")
        elif temperature > 25:
            score -= 4
            reasons.append(f"더위 유의 ({temperature}°C)")

        cloud_cover = w.get("cloud_cover")
        if selected_theme in {"stargazing", "sunset", "photo"} and cloud_cover is not None:
            if cloud_cover <= 25:
                score += 14
                reasons.append(f"구름량 낮음 ({cloud_cover}%)")
            elif cloud_cover >= 75:
                score -= 12
                reasons.append(f"구름량 높음 ({cloud_cover}%)")
            else:
                reasons.append(f"구름량 {cloud_cover}%")

        score += 18
        reasons.append("장소 특성과 테마 일치")
        score += max(0, min(10, round((travel_time_minutes - drive_minutes) / max(travel_time_minutes, 1) * 10)))
        reasons.append(move_reason)
        return max(0, min(score, 100)), reasons, place_distance, drive_minutes, None

    scored = {place.id: suitability(place) for place in matching}
    ranked = sorted(matching, key=lambda place: (scored[place.id][0], -scored[place.id][3]), reverse=True)[:3]
    serialized = []
    for place in ranked:
        score, reasons, place_distance, drive_minutes, assessment = scored[place.id]
        serialized.append({
            **{column: getattr(place, column) for column in PLACE_COLUMNS},
            "distance_km": place_distance,
            "estimated_drive_minutes": drive_minutes,
            "score": score,
            "score_reasons": reasons,
            **(assessment_fields(assessment) if assessment else {}),
        })

    if selected_theme == "car_camping" and not serialized:
        summary = "현재 등록된 서울 장소 데이터에는 차박 허용이 확인된 캠핑장이 없습니다. 확인되지 않은 장소를 차박지로 추천하지 않았어요."
    elif profile is not None:
        label = profile.label if selected_theme == "custom" else THEMES[selected_theme]
        if not serialized or serialized[0]["grade"] in {"나쁨", "판단 불가"}:
            summary = f"{visit_date.isoformat()} 예보는 '{label}' 조건과 거리가 멀어요. 다른 날짜를 골라 보세요."
        else:
            summary = f"{visit_date.isoformat()} 예보가 '{label}' 조건에 얼마나 맞는지로 골랐어요. 장소별 전망·시야 같은 정보는 확인된 값이 없어 날씨 조건만 반영했어요."
    elif weather["rain_probability"] is not None and weather["rain_probability"] <= 20 and weather["wind_speed"] < 5:
        summary = f"{visit_date.isoformat()} {THEMES[selected_theme]} 시간대 예보를 반영했어요. 비와 바람이 비교적 약해 야외 활동에 유리합니다."
    else:
        summary = f"{visit_date.isoformat()} 예보와 예상 이동시간을 함께 반영해 {THEMES[selected_theme]} 장소를 골랐어요."

    return {
        "weather": weather,
        "theme": selected_theme,
        "theme_label": THEMES[selected_theme],
        "location": location,
        "location_label": origin["label"],
        "radius_km": radius_km,
        "visit_date": visit_date.isoformat(),
        "travel_time_minutes": travel_time_minutes,
        "summary": summary,
        "recommendations": serialized,
    }
