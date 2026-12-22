"""백그라운드 수집: 회차 계산, 중복 방지, 재시도, 스냅샷 활용."""
from datetime import date, datetime, timedelta
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from app import collector, weather as weather_mod
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import CollectionRun, ForecastSnapshot
from app.predictions import KST, kst_today
from helpers import fake_weather, make_place

NO_SLEEP = lambda seconds: None  # noqa: E731


@pytest.fixture()
def db(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        s.add_all([make_place("west-a", 37.45, 126.37), make_place("west-b", 37.451, 126.371),
                   make_place("east", 37.55, 127.10)])
        s.commit()
    weather_mod._weather_cache.clear()
    monkeypatch.setattr(weather_mod, "_fetch_weather", fake_weather)


def test_slot_times_and_due_slots():
    times = collector.slot_times(date(2026, 12, 21))
    assert times["morning"].hour == 8 and times["afternoon"].hour == 14
    # 서울 동지 일몰 약 17:17 → 2시간 전 약 15:17
    assert times["pre_sunset"].hour == 15 and 5 <= times["pre_sunset"].minute <= 30
    at = lambda h, m: datetime(2026, 12, 21, h, m, tzinfo=KST)  # noqa: E731
    assert collector.due_slots(at(7, 59)) == []
    assert collector.due_slots(at(9, 0)) == ["morning"]
    assert collector.due_slots(at(15, 30)) == ["afternoon", "pre_sunset"]
    assert collector.due_slots(at(23, 0)) == []


def test_run_saves_snapshots_and_shares_grid(db, monkeypatch):
    calls = []
    real = weather_mod._fetch_weather

    def counting(*args):
        calls.append(args[:2])
        return real(*args)
    monkeypatch.setattr(weather_mod, "_fetch_weather", counting)
    run = collector.run_collection("morning", sleep=NO_SLEEP)
    assert run.status == "success" and run.places_total == 6 and run.places_ok == 6
    assert len(calls) == 4  # 격자 2개 × (오늘, 내일)
    with SessionLocal() as s:
        assert s.query(ForecastSnapshot).count() == 6


def test_same_slot_runs_only_once(db):
    assert collector.run_collection("morning", sleep=NO_SLEEP) is not None
    assert collector.run_collection("morning", sleep=NO_SLEEP) is None
    with SessionLocal() as s:
        assert s.query(CollectionRun).count() == 1


def test_retry_then_partial(db, monkeypatch):
    sleeps = []

    def flaky(lat, lon, city, target, theme):
        if lon > 127:  # 동쪽 격자는 항상 실패
            raise URLError("down")
        return fake_weather(lat, lon, city, target, theme)
    monkeypatch.setattr(weather_mod, "_fetch_weather", flaky)
    run = collector.run_collection("afternoon", sleep=sleeps.append)
    assert run.status == "partial" and run.places_ok == 4
    assert sleeps == [30, 120, 30, 120]  # 실패 격자 × 2일, 각각 2번 재시도
    assert "URLError" in run.error


def test_recommendations_use_fresh_snapshot_without_live_call(db, monkeypatch):
    collector.run_collection("morning", sleep=NO_SLEEP)
    weather_mod._weather_cache.clear()

    def must_not_fetch(*args):
        raise AssertionError("live fetch for a place with a fresh snapshot")
    monkeypatch.setattr(weather_mod, "_fetch_weather", must_not_fetch)
    monkeypatch.setattr("app.main.get_weather", lambda *a, **k: fake_weather(0, 0, "서울", kst_today().isoformat(), "sunset"))
    with TestClient(app) as c:
        r = c.get("/api/recommendations", params={"theme": "sunset", "radius_km": 100, "travel_time_minutes": 300,
                                                  "visit_date": kst_today().isoformat()})
    assert r.status_code == 200, r.text
    assert {p["id"] for p in r.json()["recommendations"]} == {"west-a", "west-b", "east"}


def test_stale_snapshot_used_when_live_fails(db, monkeypatch):
    collector.run_collection("morning", sleep=NO_SLEEP)
    with SessionLocal() as s:  # 스냅샷을 오래된 것으로 만든다
        for snap in s.query(ForecastSnapshot).all():
            snap.collected_at = snap.collected_at - timedelta(hours=5)
            snap.weather = {**snap.weather, "cloud_cover": 70, "rain_probability": 0}
        s.commit()
    weather_mod._weather_cache.clear()

    def down(*args):
        raise URLError("down")
    monkeypatch.setattr(weather_mod, "_fetch_weather", down)
    with TestClient(app) as c:
        recs = c.get("/api/recommendations", params={"theme": "sunset", "radius_km": 100, "travel_time_minutes": 300,
                                                     "visit_date": kst_today().isoformat()}).json()["recommendations"]
    assert recs and all(p["grade"] in ("매우 좋음", "좋음") for p in recs)
