from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from threading import Lock
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import json

from .profiles import window_for

SEOUL = {"latitude": 37.5665, "longitude": 126.9780, "timezone": "Asia/Seoul"}
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_TTL = timedelta(minutes=15)
GRID_STEP = 0.05  # 약 5km. 같은 격자의 장소는 예보 한 번을 공유한다.
_cache_lock = Lock()
_weather_cache = {}  # (격자 위도, 격자 경도) → (받은 시각, 16일치 원본 예보)
_inflight: dict = {}  # 격자별 동시 요청 방지용 잠금

SAMPLE_WEATHER = {
    "city": "서울",
    "temperature": 18,
    "condition": "구름 조금",
    "humidity": 42,
    "wind_speed": 2.1,
    "cloud_cover": 25,
    "rain_probability": 10,
    "sunset": "19:42",
    "source": "sample",
    "observed_at": None,
    "is_stale": False,
}

WEATHER_LABELS = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림",
    45: "안개", 48: "짙은 안개", 51: "약한 이슬비", 53: "이슬비",
    55: "강한 이슬비", 56: "어는 이슬비", 57: "강한 어는 이슬비",
    61: "약한 비", 63: "비", 65: "강한 비", 66: "어는 비", 67: "강한 어는 비",
    71: "약한 눈", 73: "눈", 75: "강한 눈", 77: "싸락눈",
    80: "약한 소나기", 81: "소나기", 82: "강한 소나기",
    85: "약한 눈 소나기", 86: "강한 눈 소나기",
    95: "뇌우", 96: "우박 동반 뇌우", 99: "강한 우박 동반 뇌우",
}


def _bucket(value: float) -> float:
    return round(round(value / GRID_STEP) * GRID_STEP, 2)


# 시간별 날씨 코드(WMO)를 현상별로 묶는다. 평가 시간대 중 해당 현상이 차지하는 비율을 계산하는 데 쓴다.
FOG_CODES = {45, 48}
RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82}
SNOW_CODES = {71, 73, 75, 77, 85, 86}
STORM_CODES = {95, 96, 99}


def _weather_window(theme: str, sunset: str | None = None, sunrise: str | None = None) -> tuple[int, int, str]:
    if theme == "sunset" and sunset:
        sunset_hour = int(sunset[:2])
        start, end = max(0, sunset_hour - 2), min(23, sunset_hour + 1)
        return start, end, f"노을 시간대 {start:02d}:00–{end:02d}:00"
    profile_window = window_for(theme, sunrise)  # 안개·별·비·눈 등 선호 날씨 프로필
    if profile_window:
        return profile_window
    if theme in {"night", "car_camping"}:
        return 18, 23, "저녁 시간대 18:00–23:00"
    if theme == "drive":
        return 9, 18, "드라이브 시간대 09:00–18:00"
    return 10, 18, "야외 활동 시간대 10:00–18:00"


def _fetch_raw(latitude, longitude) -> dict:
    """격자 한 곳의 16일치 시간별 예보 원본. 날짜·테마와 무관해서 모든 프로필이 나눠 쓴다."""
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "timezone": SEOUL["timezone"],
        "hourly": (
            "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,precipitation_probability,cloud_cover,"
            "visibility,dew_point_2m,precipitation,snowfall"
        ),
        "daily": "sunset,sunrise",
        "forecast_days": 16,
        "wind_speed_unit": "ms",
    }
    request = Request(
        f"{WEATHER_URL}?{urlencode(params)}",
        headers={"User-Agent": "WeatherSpot/0.1 (local non-commercial development)"},
    )
    with urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def _raw_forecast(latitude, longitude) -> dict:
    """원본 예보를 격자 단위로 15분 캐시한다. 캐시가 비었을 때 같은 격자를 동시에 요청해도 한 번만 받는다."""
    key = (latitude, longitude)
    with _cache_lock:
        cached = _weather_cache.get(key)
        if cached and datetime.now(timezone.utc) - cached[0] < CACHE_TTL:
            return cached[1]
        gate = _inflight.setdefault(key, Lock())
    with gate:  # 같은 격자를 가져오는 중이면 기다렸다가 그 결과를 쓴다
        with _cache_lock:
            cached = _weather_cache.get(key)
            if cached and datetime.now(timezone.utc) - cached[0] < CACHE_TTL:
                return cached[1]
        payload = _fetch_raw(latitude, longitude)  # 네트워크 호출은 전역 락 밖에서
        with _cache_lock:
            _weather_cache[key] = (datetime.now(timezone.utc), payload)
        return payload


def _stale_raw(latitude, longitude) -> dict | None:
    with _cache_lock:
        cached = _weather_cache.get((latitude, longitude))
    return cached[1] if cached else None


def _fetch_weather(latitude, longitude, city, target_date: str, theme: str, window=None):
    return extract_weather(_raw_forecast(latitude, longitude), city, target_date, theme, window)


def extract_weather(payload: dict, city, target_date: str, theme: str, window=None) -> dict:
    """원본 예보에서 날짜·테마 시간대만 잘라 값을 계산한다(네트워크 없음). window=(시작, 끝, 이름)이면 그 시간대를 쓴다."""
    daily = payload.get("daily", {})
    daily_times = daily.get("time", [])
    sunsets = daily.get("sunset", [])
    sunset = sunrise = None
    if target_date in daily_times:
        day_index = daily_times.index(target_date)
        sunset_value = sunsets[day_index]
        sunset = sunset_value[-5:] if sunset_value else None
        sunrise_value = (daily.get("sunrise") or [None] * len(daily_times))[day_index]
        sunrise = sunrise_value[-5:] if sunrise_value else None
    start_hour, end_hour, window_label = window or _weather_window(theme, sunset, sunrise)

    hourly = payload["hourly"]
    indices = [
        i for i, stamp in enumerate(hourly["time"])
        if stamp.startswith(target_date) and start_hour <= int(stamp[11:13]) <= end_hour
    ]
    if not indices:
        indices = [i for i, stamp in enumerate(hourly["time"]) if stamp.startswith(target_date)]
    if not indices:
        raise ValueError("No forecast for the selected date")

    def values(key):
        return [hourly[key][i] for i in indices if hourly.get(key) and hourly[key][i] is not None]

    temperatures = values("temperature_2m")
    humidity_values = values("relative_humidity_2m")
    wind_values = values("wind_speed_10m")
    rain_values = values("precipitation_probability")
    clouds = values("cloud_cover")
    codes = values("weather_code")
    representative_code = Counter(codes).most_common(1)[0][0] if codes else None

    def share(group):  # 평가 시간대 중 해당 현상이 있는 시간의 비율(0~1)
        return round(sum(1 for code in codes if code in group) / len(codes), 2) if codes else None

    visibility = values("visibility")
    spreads = []
    for i in indices:
        temp = hourly["temperature_2m"][i] if hourly.get("temperature_2m") else None
        dew = hourly["dew_point_2m"][i] if hourly.get("dew_point_2m") else None
        if temp is not None and dew is not None:
            spreads.append(temp - dew)
    precipitation = values("precipitation")
    snowfall = values("snowfall")
    return {
        "city": city,
        "temperature": round(sum(temperatures) / len(temperatures)) if temperatures else None,
        "condition": WEATHER_LABELS.get(representative_code, "날씨 정보") if representative_code is not None else "날씨 정보",
        "weather_code": representative_code,
        "humidity": round(sum(humidity_values) / len(humidity_values)) if humidity_values else 0,
        "wind_speed": round(max(wind_values), 1) if wind_values else 0.0,
        "cloud_cover": round(sum(clouds) / len(clouds)) if clouds else None,
        "rain_probability": max(rain_values) if rain_values else None,
        "sunset": sunset,
        "sunrise": sunrise,
        # 선호 날씨 프로필용 항목(없으면 None). 시간대 안에서 가장 불리한 값/합계를 쓴다.
        "visibility_km": round(min(visibility) / 1000, 1) if visibility else None,
        "dew_spread": round(min(spreads), 1) if spreads else None,
        "precip_mm": round(sum(precipitation), 1) if precipitation else None,
        "snowfall_cm": round(sum(snowfall), 1) if snowfall else None,
        "fog_ratio": share(FOG_CODES),
        "rain_ratio": share(RAIN_CODES),
        "snow_ratio": share(SNOW_CODES),
        "storm_ratio": share(STORM_CODES),
        "forecast_date": target_date,
        "forecast_window": window_label,
        "window_hours": [start_hour, end_hour],  # 평가 시간대(시 단위, 끝 시각 포함)
        "source": "open-meteo",
        "observed_at": hourly["time"][indices[0]],
        "is_stale": False,
    }


def get_weather(latitude=SEOUL["latitude"], longitude=SEOUL["longitude"], city="서울", visit_date=None, theme="all", window=None):
    target_date = visit_date or datetime.now(ZoneInfo(SEOUL["timezone"])).date().isoformat()
    lat_b, lon_b = _bucket(latitude), _bucket(longitude)
    extra = {"window": window} if window else {}  # 가짜 fetch(테스트)와 호환되도록 필요할 때만 넘긴다
    try:
        weather = _fetch_weather(lat_b, lon_b, city, target_date, theme, **extra)
    except FETCH_ERRORS:
        stale = _stale_raw(lat_b, lon_b)
        if stale is not None:  # 새 예보를 못 받으면 오래된 원본으로 계산하고 표시한다
            try:
                return {**extract_weather(stale, city, target_date, theme, window), "is_stale": True}
            except FETCH_ERRORS:
                pass
        start, end, label = window or _weather_window(theme)
        return {
            **SAMPLE_WEATHER,
            "city": city,
            "forecast_date": target_date,
            "forecast_window": f"{label} (예보 연결 전 샘플값)",
        }
    return {**weather, "city": city}


def fetch_weather_strict(latitude, longitude, city, visit_date, theme="sunset"):
    """백그라운드 수집용: 실패하면 예외를 그대로 올린다(샘플값으로 대체하지 않음). 성공하면 캐시도 갱신."""
    lat_b, lon_b = _bucket(latitude), _bucket(longitude)
    return {**_fetch_weather(lat_b, lon_b, city, visit_date, theme), "city": city}


FETCH_ERRORS = (TimeoutError, URLError, OSError, KeyError, TypeError, ValueError)


def grid_key(latitude: float, longitude: float) -> tuple[float, float]:
    return _bucket(latitude), _bucket(longitude)


def get_weather_for_places(places, origin, visit_date, theme, window=None):
    """장소별 날씨. 같은 격자는 한 번만 호출하고, 좌표가 없으면 출발지 날씨를 쓴다.
    반환: {place.id: weather}"""
    buckets: dict[tuple[float, float], list] = {}
    result = {}
    origin_weather = None
    for place in places:
        if place.latitude is None or place.longitude is None:
            if origin_weather is None:  # 좌표 없는 장소가 있을 때만 출발지 예보를 가져온다
                origin_weather = get_weather(origin["latitude"], origin["longitude"], origin.get("label", "서울"), visit_date, theme, window)
            result[place.id] = origin_weather
        else:
            buckets.setdefault((_bucket(place.latitude), _bucket(place.longitude)), []).append(place)

    def fetch(item):
        (lat, lon), group = item
        return group, get_weather(lat, lon, group[0].area, visit_date, theme, window)

    if buckets:
        with ThreadPoolExecutor(max_workers=6) as pool:
            for group, weather in pool.map(fetch, buckets.items()):
                for place in group:
                    result[place.id] = {**weather, "city": place.area}
    return result
