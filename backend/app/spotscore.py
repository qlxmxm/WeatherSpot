"""WeatherSpot 날씨 dict → 노을 등급 어댑터.

Open-Meteo 는 구름량(%)을 주고 기상청식 SKY 코드는 주지 않으므로 기상청 구간으로 환산한다.
(맑음 0~5할, 구름많음 6~8할, 흐림 9~10할) 날씨 소스가 바뀌어도 이 파일만 고치면 된다.
"""
from datetime import date

from .clothing import clothing_tips
from .scoring import WeatherInput, sunset_score
from .sun import evening_sun_times

RAIN_CODES = set(range(51, 68)) | set(range(80, 83)) | set(range(95, 100))
SNOW_CODES = set(range(71, 78)) | {85, 86}


def cloud_to_sky(cloud_cover: float | None) -> int | None:
    if cloud_cover is None:
        return None
    if cloud_cover <= 55:
        return 1
    if cloud_cover <= 85:
        return 3
    return 4


def code_to_pty(code: int | None) -> int:
    if code in RAIN_CODES:
        return 1
    if code in SNOW_CODES:
        return 3
    return 0


def to_weather_input(weather: dict, west_openness: int = 0) -> WeatherInput:
    return WeatherInput(
        sky=cloud_to_sky(weather.get("cloud_cover")),
        pty=code_to_pty(weather.get("weather_code")),
        pop=weather.get("rain_probability"),
        reh=weather.get("humidity") or None,
        west_openness=west_openness or 0,
    )


def sunset_assessment(place, weather: dict, visit_date: date) -> dict | None:
    """노을 등급과 시각. 좌표가 없으면 None."""
    if place.latitude is None or place.longitude is None:
        return None
    result = sunset_score(to_weather_input(weather, getattr(place, "west_openness", 0)))
    times = evening_sun_times(visit_date, place.latitude, place.longitude)
    return {
        "points": result.points,
        "grade": result.grade,
        "reasons": result.reasons,
        "golden_start": times["golden_start"].strftime("%H:%M") if times else None,
        "sunset_time": times["sunset"].strftime("%H:%M") if times else None,
        "afterglow_end": times["afterglow_end"].strftime("%H:%M") if times else None,
        "tips": clothing_tips(weather.get("temperature"), weather.get("wind_speed"), weather.get("humidity")),
    }
