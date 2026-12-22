"""watsonx 보호: 꺼져 있으면 호출 안 함, 캐시 재사용, 하루 상한 후 로컬 전환."""
import pytest

from app import ai_guard
from app.database import Base, SessionLocal, engine
from app.models import AiCall
from app.settings import settings

PLACE = {"id": "beach", "name": "해변", "kind": "해변", "area": "인천"}
WEATHER = {"rain_probability": 10, "wind_speed": 2.0, "cloud_cover": 60, "temperature": 5, "forecast_date": "2026-12-22"}


@pytest.fixture()
def calls(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    seen = []

    def fake_guide(place, weather, theme, visit_date, drive, allow_llm=True):
        seen.append(allow_llm)
        if allow_llm:
            return {"guide": "AI 안내", "source": "watsonx-rag", "citations": ["c1"], "tokens": 321}
        return {"guide": "로컬 안내", "source": "local-rag", "citations": ["c1"]}
    monkeypatch.setattr(ai_guard.rag, "create_visit_guide", fake_guide)
    return seen


def configure(monkeypatch, enabled=True, limit=2):
    for key, value in {"watsonx_enabled": enabled, "watsonx_api_key": "k", "watsonx_project_id": "p",
                       "watsonx_url": "https://example.com", "watsonx_model_id": "m", "watsonx_daily_limit": limit}.items():
        monkeypatch.setattr(settings, key, value)


def statuses():
    with SessionLocal() as s:
        return [row.status for row in s.query(AiCall).order_by(AiCall.id)]


def test_disabled_never_calls_llm(calls, monkeypatch):
    configure(monkeypatch, enabled=False)
    assert ai_guard.guarded_visit_guide(PLACE, WEATHER, "sunset", "2026-12-22")["source"] == "local-rag"
    assert calls == [False] and statuses() == []


def test_cache_hit_reuses_guide(calls, monkeypatch):
    configure(monkeypatch)
    first = ai_guard.guarded_visit_guide(PLACE, WEATHER, "sunset", "2026-12-22")
    second = ai_guard.guarded_visit_guide(PLACE, {**WEATHER, "rain_probability": 15}, "sunset", "2026-12-22")  # 같은 구간
    assert first["source"] == second["source"] == "watsonx-rag" and second["guide"] == "AI 안내"
    assert calls == [True] and statuses() == ["success", "cache_hit"]
    with SessionLocal() as s:
        assert s.query(AiCall).first().tokens == 321


def test_daily_limit_falls_back_to_local(calls, monkeypatch):
    configure(monkeypatch, limit=2)
    results = [ai_guard.guarded_visit_guide({**PLACE, "id": f"p{i}"}, WEATHER, "sunset", "2026-12-22")["source"]
               for i in range(3)]
    assert results == ["watsonx-rag", "watsonx-rag", "local-rag"]
    assert statuses() == ["success", "success", "limited"]


def test_llm_failure_is_counted_and_not_cached(calls, monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(ai_guard.rag, "create_visit_guide",
                        lambda *a, allow_llm=True: {"guide": "로컬", "source": "local-rag", "citations": []})
    ai_guard.guarded_visit_guide(PLACE, WEATHER, "sunset", "2026-12-22")
    ai_guard.guarded_visit_guide(PLACE, WEATHER, "sunset", "2026-12-22")
    assert statuses() == ["error", "error"]
