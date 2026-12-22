from datetime import date

from app.clothing import clothing_tips
from app.scoring import WeatherInput, sunset_score
from app.sun import evening_sun_times


def test_sunset_seoul_winter_and_summer():
    w = evening_sun_times(date(2026, 12, 20), 37.5665, 126.978)
    assert 17 <= w["sunset"].hour <= 17 and 10 <= w["sunset"].minute <= 30
    assert w["golden_start"] < w["sunset"] < w["afterglow_end"]
    s = evening_sun_times(date(2026, 6, 21), 37.5665, 126.978)
    assert s["sunset"].hour == 19 and 50 <= s["sunset"].minute <= 59


def test_score_rain_is_bad():
    r = sunset_score(WeatherInput(sky=4, pty=1, pop=90))
    assert r.grade == "나쁨"


def test_score_partly_cloudy_beats_overcast_and_clear():
    cloudy = sunset_score(WeatherInput(sky=3, pop=10, reh=50, pm25_grade=1, west_openness=5))
    clear = sunset_score(WeatherInput(sky=1, pop=0, reh=50, pm25_grade=1, west_openness=5))
    over = sunset_score(WeatherInput(sky=4, pop=20, reh=60, west_openness=5))
    assert cloudy.points > clear.points > over.points
    assert cloudy.grade in ("매우 좋음", "좋음")
    assert cloudy.reasons


def test_score_bad_dust_penalty():
    a = sunset_score(WeatherInput(sky=3, pm25_grade=1)).points
    b = sunset_score(WeatherInput(sky=3, pm25_grade=4)).points
    assert a - b >= 25


def test_clothing():
    assert any("패딩" in t for t in clothing_tips(-3, 2))
    assert any("바람" in t for t in clothing_tips(15, 10))
    assert clothing_tips(None, None) == []


