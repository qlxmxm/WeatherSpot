"""선호 날씨 프로필 엔진: 달 밝기, 시간대, 점수·등급 규칙, 새 날씨 항목 파싱."""
import json
from datetime import date

from app import weather as weather_mod
from app.profiles import PROFILES, catalog, moon_illumination, score_profile, window_for

DAY = date(2026, 12, 22)


def test_moon_illumination_matches_calendar():
    assert moon_illumination(date(2026, 12, 10)) < 0.05  # 신월 직후
    assert moon_illumination(date(2026, 12, 24)) > 0.95  # 보름
    assert 0.4 < moon_illumination(date(2026, 12, 31)) < 0.6  # 하현


def test_windows():
    assert window_for("fog") == (4, 9, "안개가 잘 끼는 새벽~아침 04:00–09:00")
    assert window_for("stargazing")[2] == "별 관측 시간대 20:00–23:00"  # 기존 라벨 유지
    assert window_for("sunrise", "07:43")[:2] == (6, 8)
    assert window_for("sunrise", "05:10")[:2] == (4, 6)  # 일출 시각을 따라 움직인다
    assert window_for("sunset") is None and window_for("walk") is None


def test_catalog_lists_sunset_and_profiles():
    keys = [item["key"] for item in catalog()]
    assert keys[0] == "sunset" and set(keys[1:]) == set(PROFILES) and len(keys) == 10


def clear_night(**over):
    return {"cloud_cover": 5, "rain_probability": 0, "humidity": 45, "wind_speed": 1.5, "visibility_km": 24, **over}


def test_stargazing_depends_on_clouds_and_moon():
    best = score_profile("stargazing", clear_night(), date(2026, 12, 10))
    assert best.grade == "매우 좋음" and best.points >= 90
    assert "구름" in best.reasons[0] or "달" in best.reasons[0]
    # 구름이 많으면 핵심 조건 미달로 '나쁨' 상한
    cloudy = score_profile("stargazing", clear_night(cloud_cover=80, humidity=85), date(2026, 12, 10))
    assert cloudy.grade == "나쁨" and cloudy.points <= 34
    assert any("구름" in text for text in cloudy.against)
    # 달이 밝으면 날씨가 완벽해도 최고 등급은 못 받는다
    full_moon = score_profile("stargazing", clear_night(), date(2026, 12, 24))
    assert full_moon.grade == "보통" and full_moon.points <= 54
    assert any("달이" in text for text in full_moon.reasons)


def test_core_condition_caps_grade():
    dry = {"rain_ratio": 0, "precip_mm": 0, "storm_ratio": 0, "wind_speed": 2, "temperature": 15}
    r = score_profile("rain", dry, DAY)  # 비가 없으면 다른 항목이 좋아도 '비 오는 날'은 나쁨
    assert r.grade == "나쁨" and r.points <= 34
    wet = {"rain_ratio": 0.8, "precip_mm": 4.5, "storm_ratio": 0, "wind_speed": 3, "temperature": 14}
    assert score_profile("rain", wet, DAY).grade == "매우 좋음"
    storm = score_profile("rain", {**wet, "storm_ratio": 0.5}, DAY)
    assert storm.points < score_profile("rain", wet, DAY).points  # 뇌우는 감점


def test_fog_uses_visibility_and_dew_point():
    foggy = {"fog_ratio": 0.6, "visibility_km": 0.8, "dew_spread": 0.9, "humidity": 97, "wind_speed": 1.2, "rain_probability": 10}
    clear = {"fog_ratio": 0, "visibility_km": 20, "dew_spread": 8, "humidity": 55, "wind_speed": 4, "rain_probability": 0}
    assert score_profile("fog", foggy, DAY).grade == "매우 좋음"
    assert score_profile("fog", clear, DAY).grade == "나쁨"


def test_reasons_follow_the_grade_direction():
    good = score_profile("clear_sky", {"cloud_cover": 5, "rain_probability": 0, "visibility_km": 25, "humidity": 40, "wind_speed": 2}, DAY)
    assert good.points >= 75 and "탁 트였" in good.reasons[0]
    bad = score_profile("clear_sky", {"cloud_cover": 95, "rain_probability": 70, "visibility_km": 4, "humidity": 90, "wind_speed": 8}, DAY)
    assert bad.points < 35 and "구름이 많" in bad.reasons[0]


def test_missing_core_data_is_not_graded():
    r = score_profile("snow", {"temperature": 8, "wind_speed": 2}, DAY)  # 눈 예보·적설 자료 없음
    assert r.grade == "판단 불가" and r.points == 0 and "자료가 없어" in r.notes[-1]
    partial = score_profile("clear_sky", {"cloud_cover": 10, "rain_probability": 0, "visibility_km": 20, "humidity": 40}, DAY)
    assert partial.grade != "판단 불가" and any("자료가 없어" in note for note in partial.notes)  # 바람만 없음


def test_sample_weather_is_flagged():
    r = score_profile("mild_walk", {"temperature": 18, "rain_probability": 10, "wind_speed": 2, "humidity": 42, "source": "sample"}, DAY)
    assert any("샘플" in note for note in r.notes)


def test_every_profile_scores_and_has_reasons():
    full = {"cloud_cover": 40, "rain_probability": 20, "humidity": 70, "wind_speed": 3, "temperature": 12, "visibility_km": 10,
            "dew_spread": 3, "precip_mm": 1, "snowfall_cm": 0, "fog_ratio": 0, "rain_ratio": 0.2, "snow_ratio": 0, "storm_ratio": 0}
    for key in PROFILES:
        r = score_profile(key, full, DAY)
        assert 0 <= r.points <= 100 and r.grade and r.reasons, key


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def forecast_payload(day: str):
    hours = range(24)
    return {
        "hourly": {
            "time": [f"{day}T{h:02d}:00" for h in hours],
            "temperature_2m": [5.0] * 24,
            "relative_humidity_2m": [90] * 24,
            "weather_code": [45 if 4 <= h <= 9 else 1 for h in hours],
            "wind_speed_10m": [1.0] * 24,
            "precipitation_probability": [0] * 24,
            "cloud_cover": [20] * 24,
            "visibility": [800 if 5 <= h <= 8 else 20000 for h in hours],
            "dew_point_2m": [4.0 if 5 <= h <= 8 else -5.0 for h in hours],
            "precipitation": [0.5 if 12 <= h <= 13 else 0.0 for h in hours],
            "snowfall": [0.3 if 6 <= h <= 7 else 0.0 for h in hours],
        },
        "daily": {"time": [day], "sunset": [f"{day}T17:17"], "sunrise": [f"{day}T07:43"]},
    }


def test_weather_parser_extracts_profile_fields(monkeypatch):
    day = "2026-12-22"
    weather_mod._weather_cache.clear()
    monkeypatch.setattr(weather_mod, "urlopen", lambda *a, **k: FakeResponse(forecast_payload(day)))
    fog = weather_mod._fetch_weather(37.5, 127.0, "서울", day, "fog")  # 04~09시
    assert fog["forecast_window"].endswith("04:00–09:00")
    assert fog["visibility_km"] == 0.8  # 시간대 안의 최솟값
    assert fog["dew_spread"] == 1.0  # 기온 5 - 이슬점 4
    assert fog["fog_ratio"] == 1.0 and fog["rain_ratio"] == 0.0
    assert fog["snowfall_cm"] == 0.6  # 06·07시 합계
    assert fog["sunrise"] == "07:43" and fog["sunset"] == "17:17"
    rain = weather_mod._fetch_weather(37.5, 127.0, "서울", day, "rain")  # 10~20시
    assert rain["precip_mm"] == 1.0 and rain["fog_ratio"] == 0.0
    sunrise = weather_mod._fetch_weather(37.5, 127.0, "서울", day, "sunrise")
    assert sunrise["forecast_window"] == "일출 전후 06:00–08:00"


def test_moonlight_wants_a_bright_moon_and_clear_sky():
    clear = {"cloud_cover": 5, "rain_probability": 0, "visibility_km": 25, "wind_speed": 2}
    assert score_profile("moonlight", clear, date(2026, 12, 24)).grade == "매우 좋음"  # 보름
    new_moon = score_profile("moonlight", clear, date(2026, 12, 10))
    assert new_moon.grade == "나쁨" and any("달이" in text for text in new_moon.against)
    assert score_profile("moonlight", {**clear, "cloud_cover": 90}, date(2026, 12, 24)).grade == "나쁨"


def test_fog_needs_real_low_visibility():
    base = {"fog_ratio": 0, "dew_spread": 1.3, "humidity": 90, "wind_speed": 1, "rain_probability": 0}
    assert score_profile("fog", {**base, "visibility_km": 0.7}, DAY).grade in {"좋음", "매우 좋음"}
    thin = score_profile("fog", {**base, "visibility_km": 2.0}, DAY)  # 옅은 박무: 안개 코드도 없다
    assert thin.points <= 54
    assert score_profile("fog", {**base, "visibility_km": 15}, DAY).grade == "나쁨"


def counting_urlopen(day, calls):
    def fake(*args, **kwargs):
        calls.append(1)
        return FakeResponse(forecast_payload(day))
    return fake


def test_one_raw_forecast_serves_every_theme_and_date(monkeypatch):
    day = "2026-12-22"
    calls = []
    weather_mod._weather_cache.clear()
    monkeypatch.setattr(weather_mod, "urlopen", counting_urlopen(day, calls))
    for theme in ("fog", "stargazing", "rain", "snow", "sunrise", "clear_sky", "sunset"):
        weather_mod.get_weather(37.5, 127.0, "서울", day, theme)
    assert len(calls) == 1  # 테마가 달라도 같은 격자 예보는 한 번만 받는다
    weather_mod.get_weather(37.51, 127.01, "서울", day, "fog")  # 같은 5km 격자
    assert len(calls) == 1
    weather_mod.get_weather(38.5, 127.0, "춘천", day, "fog")  # 다른 격자
    assert len(calls) == 2


def test_concurrent_requests_for_one_grid_fetch_once(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import time
    day = "2026-12-22"
    calls = []

    def slow(*args, **kwargs):
        calls.append(1)
        time.sleep(0.2)
        return FakeResponse(forecast_payload(day))
    weather_mod._weather_cache.clear()
    monkeypatch.setattr(weather_mod, "urlopen", slow)
    themes = ["fog", "stargazing", "rain", "snow", "sunrise", "clear_sky", "cloudscape", "mild_walk"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda t: weather_mod.get_weather(37.5, 127.0, "서울", day, t), themes))
    assert len(calls) == 1 and all(r["source"] == "open-meteo" for r in results)


def test_stale_raw_forecast_is_used_and_marked_when_refresh_fails(monkeypatch):
    from datetime import datetime, timedelta, timezone
    day = "2026-12-22"
    weather_mod._weather_cache.clear()
    monkeypatch.setattr(weather_mod, "urlopen", counting_urlopen(day, []))
    weather_mod.get_weather(37.5, 127.0, "서울", day, "fog")
    key = next(iter(weather_mod._weather_cache))
    fetched_at, payload = weather_mod._weather_cache[key]
    weather_mod._weather_cache[key] = (fetched_at - timedelta(hours=1), payload)  # 캐시 만료

    def down(*args, **kwargs):
        raise TimeoutError("offline")
    monkeypatch.setattr(weather_mod, "urlopen", down)
    stale = weather_mod.get_weather(37.5, 127.0, "서울", day, "stargazing")  # 다른 테마도 오래된 원본에서 계산
    assert stale["is_stale"] is True and stale["source"] == "open-meteo" and stale["forecast_window"].endswith("20:00–23:00")
    weather_mod._weather_cache.clear()
    assert weather_mod.get_weather(37.5, 127.0, "서울", day, "fog")["source"] == "sample"  # 원본도 없으면 샘플
