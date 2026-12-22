"""1탭 피드백: 로그인 필수, 그날 예측 등급 함께 저장, 중복 대신 수정."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import weather as weather_mod
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Feedback, ForecastSnapshot
from app.predictions import kst_today
from helpers import fake_weather, make_place, register


@pytest.fixture()
def client(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        s.add(make_place("beach"))
        s.commit()
    weather_mod._weather_cache.clear()
    monkeypatch.setattr(weather_mod, "_fetch_weather", fake_weather)
    with TestClient(app) as c:
        yield c


def body(rating="good", days_ago=0, place="beach"):
    return {"place_id": place, "visit_date": (kst_today() - timedelta(days=days_ago)).isoformat(), "rating": rating}


def test_login_required(client):
    assert client.post("/api/feedback", json=body()).status_code == 401


def test_saves_live_prediction_and_updates_instead_of_duplicating(client):
    headers = register(client)
    first = client.post("/api/feedback", json=body("good"), headers=headers)
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["prediction_source"] == "live" and data["predicted_grade"] in ("매우 좋음", "좋음")
    again = client.post("/api/feedback", json=body("bad"), headers=headers)
    assert again.json()["rating"] == "bad"
    assert again.json()["predicted_grade"] == data["predicted_grade"]  # 예측은 고정
    with SessionLocal() as s:
        assert s.query(Feedback).count() == 1
    mine = client.get("/api/me/feedback", headers=headers).json()
    assert len(mine) == 1 and mine[0]["rating"] == "bad"


def test_prefers_pre_sunset_snapshot(client):
    today = kst_today()
    with SessionLocal() as s:
        now = datetime.now(timezone.utc)
        s.add_all([
            ForecastSnapshot(place_id="beach", target_date=today, slot="pre_sunset", grade="보통", points=40,
                             reasons=[], weather={}, collected_at=now - timedelta(hours=3)),
            ForecastSnapshot(place_id="beach", target_date=today, slot="manual-1", grade="나쁨", points=10,
                             reasons=[], weather={}, collected_at=now),
        ])
        s.commit()
    data = client.post("/api/feedback", json=body("ok"), headers=register(client)).json()
    assert data["prediction_source"] == "snapshot" and data["predicted_grade"] == "보통"


def test_past_without_snapshot_has_no_prediction(client):
    data = client.post("/api/feedback", json=body("ok", days_ago=2), headers=register(client)).json()
    assert data["prediction_source"] == "none" and data["predicted_grade"] is None


@pytest.mark.parametrize("payload,code", [
    (lambda: body(days_ago=-1), 422),   # 미래
    (lambda: body(days_ago=4), 422),    # 너무 오래 전
    (lambda: body(place="nope"), 404),
    (lambda: {**body(), "rating": "great"}, 422),
])
def test_validation(client, payload, code):
    assert client.post("/api/feedback", json=payload(), headers=register(client)).status_code == code
