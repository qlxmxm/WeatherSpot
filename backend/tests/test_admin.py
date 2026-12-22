"""관리자 통계: 권한, 적중률·수집 성공률 계산."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import weather as weather_mod
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import CollectionRun, Feedback, User
from app.predictions import kst_today
from helpers import fake_weather, make_place, register

ADMIN = "admin@weatherspot-tests.com"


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


def test_requires_admin(client):
    assert client.get("/api/admin/stats").status_code == 401
    assert client.get("/api/admin/stats", headers=register(client)).status_code == 403
    me = client.get("/api/auth/me", headers=register(client, ADMIN)).json()
    assert me["is_admin"] is True


def test_hit_rate_and_collection_rate(client):
    headers = register(client, ADMIN)
    today = kst_today()
    with SessionLocal() as s:
        user_id = s.query(User).filter_by(email=ADMIN).one().id
        cases = [("매우 좋음", "good"), ("좋음", "bad"), ("보통", "ok"), ("나쁨", "bad"), (None, "good")]
        s.add_all([make_place(f"p{i}") for i in range(len(cases))])
        s.flush()  # PostgreSQL 은 외래 키를 강제하므로 장소를 먼저 저장한다(SQLite 는 순서와 무관하게 통과)
        for i, (grade, rating) in enumerate(cases):
            s.add(Feedback(user_id=user_id, place_id=f"p{i}", visit_date=today, rating=rating,
                           predicted_grade=grade, prediction_source="snapshot" if grade else "none"))
        s.add_all([
            CollectionRun(run_date=today, slot="morning", status="success", places_total=10, places_ok=10),
            CollectionRun(run_date=today - timedelta(days=1), slot="morning", status="partial", places_total=10, places_ok=5),
        ])
        s.commit()
    stats = client.get("/api/admin/stats", headers=headers).json()
    assert stats["feedback"]["total"] == 5 and stats["feedback"]["with_prediction"] == 4
    assert stats["feedback"]["hit_rate"] == 75.0
    assert stats["feedback"]["by_grade"]["좋음"]["hit_rate"] == 0.0
    assert stats["collection"]["success_rate"] == 75.0
    assert stats["collection"]["by_status"] == {"success": 1, "partial": 1}
    assert stats["places"]["curated"] == 6 and stats["places"]["verified"] == 0
    assert stats["ai"]["configured"] is False


def test_manual_collect_runs_in_background(client):
    r = client.post("/api/admin/collect", headers=register(client, ADMIN))
    assert r.status_code == 202
    with SessionLocal() as s:
        run = s.query(CollectionRun).one()
        assert run.slot.startswith("manual-") and run.status == "success"
