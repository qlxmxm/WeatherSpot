"""사용자 문장에서 만든 임시 조건 조합: 검증·충돌 정리·시간대·점수·API 연결."""
import math
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import weather as weather_mod
from app.database import Base, SessionLocal, engine
from app.main import app
from app.predictions import kst_today
from app.profiles import (
    CUSTOM, GLOSSARY, PROFILES, QUALITIES, CustomSpec, build_custom_profile, decode_spec, sanitize_spec, score_criteria,
)
from helpers import fake_weather, make_place

FULL_MOON, NEW_MOON = date(2026, 12, 24), date(2026, 12, 10)


def test_glossary_is_consistent():
    for qid, q in QUALITIES.items():
        if q.opposite:
            assert QUALITIES[q.opposite].opposite == qid, qid  # 반대 관계는 서로 맞물린다
        assert q.label and q.ask and q.basis and q.aliases, qid
    for key, preset in GLOSSARY["presets"].items():
        for entry in preset["criteria"]:
            assert entry["quality"] in QUALITIES, (key, entry)
    assert set(PROFILES) == set(GLOSSARY["presets"])


def test_spec_roundtrip_and_defaults():
    spec = decode_spec("bright_moon:3,clear_sky:2|rain|night")
    assert spec == CustomSpec((("bright_moon", 3.0), ("clear_sky", 2.0)), ("rain",), "night")
    assert spec.encode() == "bright_moon:3,clear_sky:2|rain|night"
    assert decode_spec(spec.encode()) == spec
    assert decode_spec("fog").wants == (("fog", 1.0),)  # 가중치를 생략하면 기본값
    assert decode_spec("|rain").avoids == ("rain",)  # 피할 것만 있어도 된다
    assert decode_spec(" fog:1 ,, |").wants == (("fog", 1.0),)  # 불필요한 쉼표·공백은 무시


@pytest.mark.parametrize("bad", [
    "", "|", "nonsense", "fog:abc", "fog|nonsense", "fog||midnight", "a|b|c|d", "<script>|", "fog:nan:1",
])
def test_decode_rejects_anything_outside_the_glossary(bad):
    with pytest.raises(ValueError):
        decode_spec(bad)


def test_weights_are_clamped_and_non_finite_is_defaulted():
    spec, _ = sanitize_spec([("clear_sky", 99), ("fog", 0.01), ("no_rain", math.inf), ("calm_wind", "x")])
    weights = dict(spec.wants)
    assert weights["clear_sky"] == CUSTOM["weight_max"] and weights["fog"] == CUSTOM["weight_min"]
    assert weights["no_rain"] == CUSTOM["default_weight"] and weights["calm_wind"] == CUSTOM["default_weight"]


def test_opposites_conflict_keeps_the_heavier_one_with_a_note():
    spec, notes = sanitize_spec([("clear_sky", 3), ("overcast", 1)])
    assert dict(spec.wants) == {"clear_sky": 3.0} and any("함께 원할 수 없어" in n for n in notes)


def test_avoid_rules():
    spec, notes = sanitize_spec([("clear_sky", 2)], ["rain", "snow", "clear_sky", "nonsense"])
    assert spec.avoids == ("rain",)  # snow 는 반대 성질이 없어 지원하지 않는다
    text = " ".join(notes)
    assert "눈 오는 날" in text and "피하는 조건은 아직 지원하지 않아" in text
    assert "원하면서 피할 수는 없어" in text and "알 수 없는 피할 조건" in text
    # '비 걱정 없음'을 원하면서 '비'를 피하면 같은 조건이라 한 번만 쓴다
    spec, _ = sanitize_spec([("no_rain", 1)], ["rain"])
    assert spec.avoids == () and len(build_custom_profile(spec).profile.criteria) == 1


def test_at_most_six_conditions_heaviest_wants_first():
    wants = [(q, w) for q, w in zip(["clear_sky", "no_rain", "calm_wind", "dry_air", "mild_temp", "clear_view", "fog", "snow"], [1, 3, 2, 1, 1, 1, 0.5, 2.5])]
    spec, notes = sanitize_spec(wants)
    assert len(spec.wants) == CUSTOM["max_qualities"] and "no_rain" in dict(spec.wants) and "snow" in dict(spec.wants)
    assert "fog" not in dict(spec.wants) and any("최대" in n for n in notes)


def test_unknown_values_are_dropped_in_lenient_mode():
    spec, notes = sanitize_spec([("clear_sky", 1), ("hack'; drop table", 3)], time="midnight")
    assert spec.wants == (("clear_sky", 1.0),) and spec.time is None and len(notes) == 2


def test_build_uses_opposites_cores_and_windows():
    built = build_custom_profile(decode_spec("bright_moon:3,no_rain:1|windy|"))
    profile = built.profile
    by_metric = {c.metric: c for c in profile.criteria}
    assert by_metric["moon_illumination"].core is True and by_metric["rain_probability"].core is False  # 가중치 2 이상만 핵심
    assert by_metric["wind_speed"].hi is not None and by_metric["wind_speed"].weight == CUSTOM["avoid_weight"]  # 센 바람 피하기 = 잔잔한 바람 원하기
    assert profile.window == (20, 23) and profile.window_name == "달·별 관측 시간대"  # 첫 성질의 자연 시간대
    assert [i["avoid"] for i in built.items] == [False, False, True] and "근사" in " ".join(profile.notes)
    assert build_custom_profile(decode_spec("clear_sky:2||night")).profile.window == (20, 23)  # 말한 시간대가 우선
    assert build_custom_profile(decode_spec("clear_sky:1")).profile.window == (10, 18)  # 기본 시간대
    assert build_custom_profile(decode_spec("|windy")).profile.label == "센 바람 피하기"


def clear_night(**over):
    return {"cloud_cover": 5, "rain_probability": 0, "visibility_km": 25, "wind_speed": 2, "humidity": 50, **over}


def test_scores_follow_the_requested_conditions():
    profile = build_custom_profile(decode_spec("bright_moon:3,clear_sky:2|rain")).profile
    assert score_criteria(profile, clear_night(), FULL_MOON).grade == "매우 좋음"
    new_moon = score_criteria(profile, clear_night(), NEW_MOON)
    assert new_moon.grade == "나쁨" and any("달이" in text for text in new_moon.against)  # 핵심 조건 불일치
    cloudy = score_criteria(profile, clear_night(cloud_cover=95), FULL_MOON)
    assert cloudy.grade == "나쁨"
    casual = build_custom_profile(decode_spec("bright_moon:1,clear_sky:1")).profile  # 가볍게(가중치 1) 원한 조건은 제한하지 않는다
    assert score_criteria(casual, clear_night(), NEW_MOON).grade != "나쁨"
    rainy = score_criteria(profile, clear_night(rain_probability=90), FULL_MOON)
    assert rainy.points < score_criteria(profile, clear_night(), FULL_MOON).points  # 비를 피하고 싶다 → 감점
    assert score_criteria(profile, {"source": "x"}, FULL_MOON).grade == "판단 불가"  # 자료가 없으면 점수를 내지 않는다


def test_extract_weather_uses_a_given_window():
    from test_profiles import forecast_payload
    payload = forecast_payload("2026-12-22")
    custom = weather_mod.extract_weather(payload, "서울", "2026-12-22", "custom", (5, 8, "내 조건 05:00–08:00"))
    assert custom["forecast_window"] == "내 조건 05:00–08:00" and custom["window_hours"] == [5, 8] and custom["visibility_km"] == 0.8
    assert weather_mod.extract_weather(payload, "서울", "2026-12-22", "custom")["forecast_window"].startswith("야외 활동")


# ── API ──────────────────────────────────────────────────────────────────────
TODAY = kst_today()


@pytest.fixture()
def db(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        session.add_all([make_place(f"spot-{n}", 37.45 + n * 0.1, 126.37) for n in range(4)])
        session.commit()
    weather_mod._weather_cache.clear()
    seen = []

    def fetch(lat, lon, city, target_date, theme, window=None):
        seen.append((theme, window))
        data = fake_weather(lat, lon, city, target_date, theme, cloud=5, rain=0)
        data.update(humidity=40, visibility_km=20.0, forecast_window=(window[2] if window else "w"))
        return data
    monkeypatch.setattr(weather_mod, "_fetch_weather", fetch)
    return seen


PARAMS = {"theme": "custom", "visit_date": TODAY.isoformat(), "radius_km": 100, "travel_time_minutes": 300}


def test_recommendations_with_a_custom_spec(db):
    with TestClient(app) as client:
        r = client.get("/api/recommendations", params={**PARAMS, "spec": "clear_sky:3,no_rain:1|windy|dawn"})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["theme"] == "custom" and data["recommendations"] and data["recommendations"][0]["grade"] == "매우 좋음"
        assert "새벽 시간대" in data["weather"]["forecast_window"]  # 말한 시간대로 예보를 잘랐다
        assert all(theme == "custom" and window[:2] == (4, 7) for theme, window in db)
        assert client.get("/api/recommendations", params=PARAMS).status_code == 422  # spec 이 없다
        for bad in ("nonsense", "fog:abc", "x" * 201):
            assert client.get("/api/recommendations", params={**PARAMS, "spec": bad}).status_code == 422, bad


def test_place_detail_with_a_custom_spec(db):
    with TestClient(app) as client:
        r = client.get("/api/places/spot-1", params={"theme": "custom", "spec": "bright_moon:3,clear_sky:2|rain|night",
                                                     "visit_date": TODAY.isoformat(), "travel_time_minutes": 240})
        assert r.status_code == 200, r.text
        assert r.json()["selected_theme"] == "custom" and "밤 시간대" in r.json()["best_time"]
        assert client.get("/api/places/spot-1", params={"theme": "custom", "spec": "zzz", "visit_date": TODAY.isoformat()}).status_code == 422
        assert client.get("/api/places/spot-1", params={"theme": "custom", "visit_date": TODAY.isoformat()}).status_code == 422
