"""자연어 채팅 API: 이해 확인, 추천 3곳, 아쉬운 날 설명, 제안 칩, 상세 연결."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import weather as weather_mod
from app.database import Base, SessionLocal, engine
from app.main import app
from app.predictions import kst_today
from helpers import fake_weather, make_place

TODAY = kst_today()
FAR = "차로 4시간"  # 테스트 장소(인천)는 시청에서 차로 약 3시간 거리


def forecast(cloud=5, rain=0, **extra):
    def make(lat, lon, city, target_date, theme, window=None):
        data = fake_weather(lat, lon, city, target_date, theme, cloud=cloud, rain=rain)
        if window:
            data.update(forecast_window=window[2], window_hours=[window[0], window[1]])
        data.update(humidity=40, visibility_km=20.0, dew_spread=6.0, precip_mm=0.0, snowfall_cm=0.0,
                    fog_ratio=0.0, rain_ratio=0.0, snow_ratio=0.0, storm_ratio=0.0, sunrise="07:43", **extra)
        return data
    return make


@pytest.fixture()
def db(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        session.add_all([make_place(f"spot-{n}", 37.45 + n * 0.1, 126.37) for n in range(4)])
        session.commit()
    weather_mod._weather_cache.clear()
    monkeypatch.setattr(weather_mod, "_fetch_weather", forecast())
    monkeypatch.setattr("app.routes_chat.kst_now", at(7))  # 시계에 의존하지 않도록 아침 7시로 고정


def ask(message, **overrides):
    with TestClient(app) as client:
        body = {"message": message, **({"overrides": overrides} if overrides else {})}
        return client.post("/api/chat", json=body)


def test_good_day_returns_top_three_with_understanding(db):
    r = ask(f"맑은 하늘 보고 싶어, {FAR}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["verdict"] == "ok" and len(data["recommendations"]) == 3
    assert all(spot["grade"] in {"좋음", "매우 좋음"} for spot in data["recommendations"])
    items = {item["field"]: item for item in data["understood"]}
    assert items["theme"]["label"] == "맑은 하늘" and not items["travel"]["assumed"]
    assert items["date"]["assumed"] and items["location"]["assumed"]  # 말하지 않은 건 기본값으로 표시
    assert data["context"]["theme"] == "clear_sky" and data["context"]["travel_time_minutes"] == 240
    assert data["explanation"] and "맑은 하늘" in data["message"]


def test_results_open_the_same_detail_as_recommendations(db):
    spot = ask(f"맑은 하늘 보고 싶어, {FAR}").json()["recommendations"][0]
    with TestClient(app) as client:
        r = client.get(f"/api/places/{spot['id']}", params={
            "theme": "clear_sky", "visit_date": TODAY.isoformat(), "location": "city-hall", "travel_time_minutes": 240})
    assert r.status_code == 200 and r.json()["selected_theme"] == "clear_sky"
    assert "예보 기준" in r.json()["best_time"]


def test_poor_day_explains_with_data_and_offers_a_better_day(db, monkeypatch):
    clear, cloudy = forecast(cloud=5), forecast(cloud=92, rain=10)
    monkeypatch.setattr(weather_mod, "_fetch_weather",
                        lambda lat, lon, city, day, theme: cloudy(lat, lon, city, day, theme) if day == TODAY.isoformat() else clear(lat, lon, city, day, theme))
    data = ask(f"맑은 하늘 보고 싶어, {FAR}").json()
    assert data["verdict"] == "poor" and data["recommendations"] == []
    assert data["message"].startswith("아쉽지만") and "하늘이 맑지 않을 것 같아요" in data["message"]
    assert any("구름량 92%" in line for line in data["explanation"])  # 데이터 근거
    chip = next(item for item in data["suggestions"] if "다시 찾기" in item["label"])
    assert chip["overrides"]["visit_date"] == (TODAY + timedelta(days=1)).isoformat()
    assert any("내일" in line and "예상이에요" in line for line in data["explanation"])
    # 칩을 누르면(overrides 전송) 그날로 다시 추천한다
    again = ask(chip["message"], **chip["overrides"]).json()
    assert again["verdict"] == "ok" and again["context"]["visit_date"] == chip["overrides"]["visit_date"]
    assert not {item["field"]: item for item in again["understood"]}["date"]["assumed"]


def test_poor_day_without_any_good_day_says_so(db, monkeypatch):
    monkeypatch.setattr(weather_mod, "_fetch_weather", forecast(cloud=95))
    data = ask(f"맑은 하늘 보고 싶어, {FAR}").json()
    assert data["verdict"] == "poor"
    assert any("일주일 안에는" in line for line in data["explanation"])
    assert not any("다시 찾기" in item["label"] for item in data["suggestions"])


def test_no_candidates_within_travel_time_suggests_widening(db):
    data = ask("맑은 하늘 보고 싶어, 차로 15분").json()
    assert data["verdict"] == "poor" and "후보 장소가 없어요" in data["message"]
    assert any("넓혀" in item["label"] for item in data["suggestions"])


def test_unclear_question_asks_again_with_examples(db):
    data = ask("오늘 분위기 좋은 곳").json()
    assert data["verdict"] == "unclear" and data["recommendations"] == []
    assert len(data["suggestions"]) >= 5 and all(item["overrides"] is None for item in data["suggestions"])
    assert {item["field"] for item in data["understood"]} == {"date", "location", "travel"}  # 테마만 못 알아들음


def fake_interpretation(text):
    from app.nl_ai import Interpretation
    from app.profiles import decode_spec
    return Interpretation(decode_spec(text), ("테스트 안내",), "watsonx")


def test_ai_is_only_a_fallback_and_builds_a_custom_profile(db, monkeypatch):
    calls = []

    def fake_ai(message):
        calls.append(message)
        return fake_interpretation("clear_sky:2,calm_wind:1|rain|night")
    monkeypatch.setattr("app.routes_chat.interpret", fake_ai)
    data = ask(f"기분 가는 대로 하늘 구경, {FAR}").json()  # 규칙으로는 테마를 못 찾는 문장
    assert calls and data["context"]["theme"] == "custom" and data["context"]["spec"] == "clear_sky:2,calm_wind:1|rain|night"
    items = {item["field"]: item for item in data["understood"] if item["field"] != "quality"}
    assert items["theme"]["hint"] == "AI가 해석했어요" and "맑은 하늘" in items["theme"]["label"]
    assert items["window"]["hint"] == "20:00–23:00"
    qualities = [item for item in data["understood"] if item["field"] == "quality"]
    assert [q["label"] for q in qualities] == ["맑은 하늘", "잔잔한 바람", "피함: 비 오는 날"]
    assert qualities[0]["spec_without"] == "calm_wind:1|rain|night" and qualities[2]["spec_without"] == "clear_sky:2,calm_wind:1||night"
    assert any("AI가 문장을" in note for note in data["notes"]) and "테스트 안내" in data["notes"]
    calls.clear()
    ask(f"맑은 하늘 보고 싶어, {FAR}")  # 규칙으로 찾으면 AI 를 부르지 않는다
    assert calls == []


def test_removing_the_last_quality_is_not_offered_and_ai_failure_asks_again(db, monkeypatch):
    monkeypatch.setattr("app.routes_chat.interpret", lambda m: fake_interpretation("fog:2||"))
    data = ask(f"뭔가 몽환적인 날, {FAR}").json()
    assert [q["spec_without"] for q in data["understood"] if q["field"] == "quality"] == [""]
    monkeypatch.setattr("app.routes_chat.interpret", lambda m: None)
    assert ask(f"뭔가 몽환적인 날, {FAR}").json()["verdict"] == "unclear"


def test_chip_override_with_a_spec_skips_the_ai_and_validates(db, monkeypatch):
    monkeypatch.setattr("app.routes_chat.interpret", lambda m: pytest.fail("AI must not be called"))
    data = ask("몽환적인 날", spec="calm_wind:1|rain|night").json()
    assert data["context"]["theme"] == "custom" and data["context"]["spec"] == "calm_wind:1|rain|night"
    assert ask("몽환적인 날", spec="nonsense").status_code == 422
    first = ask("몽환적인 날", spec="clear_sky:3||", visit_date=TODAY.isoformat(), travel_time_minutes=300).json()
    assert first["verdict"] == "ok" and first["weather"]["forecast_window"] == "야외 활동 시간대 10:00–18:00"  # 샘플이 아니라 조건의 시간대로 잘랐다
    assert first["weather"]["source"] != "sample"
    for suggestion in first["suggestions"]:  # 날짜 칩은 조건 조합을 그대로 들고 간다
        if suggestion["overrides"]["spec"]:
            assert suggestion["overrides"]["spec"] == "clear_sky:3||" and suggestion["overrides"]["theme"] is None


def test_notes_do_not_hide_unverified_conditions(db):
    data = ask(f"혼자 조용히 맑은 하늘 보고 싶어, {FAR}").json()
    assert any("혼자" in note for note in data["notes"])


def test_input_validation(db):
    assert ask("").status_code == 422
    assert ask("가" * 201).status_code == 422
    assert ask("맑은 하늘", theme="nonsense").status_code == 422
    assert ask("맑은 하늘", travel_time_minutes=5).status_code == 422


def test_profile_themes_work_in_the_recommendations_api(db):
    with TestClient(app) as client:
        r = client.get("/api/recommendations", params={"theme": "fog", "visit_date": TODAY.isoformat(), "radius_km": 100, "travel_time_minutes": 300})
        assert r.status_code == 200
        spot = r.json()["recommendations"][0]
        assert spot["grade"] and spot["score_reasons"] and spot["golden_start"] is None
        assert client.get("/api/profiles").json()[0]["key"] == "sunset"


def at(hour):
    from datetime import datetime
    from app.predictions import KST
    return lambda: datetime(TODAY.year, TODAY.month, TODAY.day, hour, 30, tzinfo=KST)


def test_finished_window_rolls_to_tomorrow_with_a_note(db, monkeypatch):
    monkeypatch.setattr("app.routes_chat.kst_now", at(21))  # 안개 시간대(04~09시)는 이미 지났다
    data = ask(f"안개 낀 풍경 보고 싶어, {FAR}").json()
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    assert data["context"]["visit_date"] == tomorrow
    date_item = {item["field"]: item for item in data["understood"]}["date"]
    assert date_item["hint"] == "시간대가 지나 내일로" and date_item["label"].startswith("내일")
    assert "이미 지나서 내일 예보" in data["notes"][0] and "04:00–09:00" in data["notes"][0]


def test_window_not_finished_stays_today(db, monkeypatch):
    for hour in (1, 6, 9):  # 시작 전·진행 중·마지막 시간(09시대)
        monkeypatch.setattr("app.routes_chat.kst_now", at(hour))
        data = ask(f"안개 낀 풍경 보고 싶어, {FAR}").json()
        assert data["context"]["visit_date"] == TODAY.isoformat(), hour
        assert not any("이미 지나서" in note for note in data["notes"])
    monkeypatch.setattr("app.routes_chat.kst_now", at(10))  # 10시대부터는 지난 시간
    assert ask(f"안개 낀 풍경 보고 싶어, {FAR}").json()["context"]["visit_date"] == (TODAY + timedelta(days=1)).isoformat()


def test_chip_date_and_other_days_are_not_rolled(db, monkeypatch):
    monkeypatch.setattr("app.routes_chat.kst_now", at(21))
    day = (TODAY + timedelta(days=2)).isoformat()
    assert ask("안개 낀 풍경", visit_date=day, travel_time_minutes=240).json()["context"]["visit_date"] == day  # 칩으로 고른 날짜
    assert ask(f"모레 안개 낀 풍경 보고 싶어, {FAR}").json()["context"]["visit_date"] == day  # 문장에서 다른 날을 말함
    explicit_today = ask(f"오늘 안개 낀 풍경 보고 싶어, {FAR}").json()
    assert explicit_today["context"]["visit_date"] == (TODAY + timedelta(days=1)).isoformat()  # 오늘이라고 해도 지난 시간대는 넘긴다
