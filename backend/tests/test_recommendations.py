"""장소별 날씨가 실제로 순위/등급에 반영되는지 확인한다 (네트워크 없이)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import weather as weather_mod
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Place

CALLS = []


def fake_fetch(lat, lon, city, target_date, theme):
    CALLS.append((lat, lon))
    # 동쪽(경도 큰) 장소는 구름 적당, 서쪽 장소는 흐리고 비
    good = lon >= 127.0
    return {
        "city": city, "temperature": 12, "condition": "구름 조금",
        "weather_code": 2 if good else 63, "humidity": 50, "wind_speed": 2.0,
        "cloud_cover": 70 if good else 100, "rain_probability": 10 if good else 80,
        "sunset": "17:20", "forecast_date": target_date, "forecast_window": "w",
        "source": "open-meteo", "observed_at": None, "is_stale": False,
    }


def place(pid, name, lat, lon):
    return Place(id=pid, name=name, area="서울", kind="공원", distance_km=1.0, tags=[], themes=["sunset"],
                 description="d", emoji="x", color="sage", latitude=lat, longitude=lon, source="openstreetmap")


@pytest.fixture()
def client(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        s.add_all([
            place("east-a", "동쪽A", 37.55, 127.10),
            place("east-b", "동쪽B", 37.56, 127.11),  # east-a 와 같은 격자 → 호출 공유
            place("west", "서쪽", 37.55, 126.70),
        ])
        s.commit()
    weather_mod._weather_cache.clear()
    CALLS.clear()
    monkeypatch.setattr(weather_mod, "_fetch_weather", fake_fetch)
    with TestClient(app) as c:
        yield c


def tomorrow():
    return (datetime.now(ZoneInfo("Asia/Seoul")).date() + timedelta(days=1)).isoformat()


def test_sunset_ranking_uses_each_places_weather(client):
    r = client.get("/api/recommendations", params={
        "theme": "sunset", "location": "city-hall", "radius_km": 40, "visit_date": tomorrow(), "travel_time_minutes": 180})
    assert r.status_code == 200, r.text
    recs = r.json()["recommendations"]
    assert [p["id"] for p in recs][-1] == "west"  # 비 오는 서쪽 장소가 꼴찌
    top, last = recs[0], recs[-1]
    assert top["grade"] in ("매우 좋음", "좋음") and last["grade"] == "나쁨"
    assert top["score"] > last["score"]
    assert top["sunset_time"] and top["golden_start"] and top["tips"]


def test_same_grid_shares_one_forecast_call(client):
    client.get("/api/recommendations", params={
        "theme": "sunset", "location": "city-hall", "radius_km": 40, "visit_date": tomorrow(), "travel_time_minutes": 180})
    east = {c for c in CALLS if c[1] >= 127.05}
    assert len(east) == 1  # 동쪽 두 장소 = 격자 1개


def test_non_sunset_theme_still_works_without_grade(client):
    r = client.get("/api/recommendations", params={
        "theme": "walk", "location": "city-hall", "radius_km": 40, "visit_date": tomorrow(), "travel_time_minutes": 180})
    assert r.status_code == 200
    for p in r.json()["recommendations"]:
        assert p["grade"] is None
