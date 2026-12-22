from datetime import date
from types import SimpleNamespace

from app.spotscore import cloud_to_sky, code_to_pty, sunset_assessment

PLACE = SimpleNamespace(latitude=37.55, longitude=126.99, west_openness=4)


def wx(**kw):
    base = {"cloud_cover": 60, "weather_code": 2, "rain_probability": 10, "humidity": 50,
            "temperature": 12, "wind_speed": 2.0}
    return {**base, **kw}


def test_cloud_to_sky_uses_kma_bands():
    assert cloud_to_sky(0) == 1 and cloud_to_sky(55) == 1
    assert cloud_to_sky(70) == 3 and cloud_to_sky(85) == 3
    assert cloud_to_sky(95) == 4 and cloud_to_sky(None) is None


def test_code_to_pty():
    assert code_to_pty(61) == 1 and code_to_pty(95) == 1
    assert code_to_pty(73) == 3 and code_to_pty(2) == 0 and code_to_pty(None) == 0


def test_partly_cloudy_beats_clear_and_overcast():
    d = date(2026, 12, 22)
    some = sunset_assessment(PLACE, wx(cloud_cover=70), d)
    clear = sunset_assessment(PLACE, wx(cloud_cover=5), d)
    over = sunset_assessment(PLACE, wx(cloud_cover=100), d)
    assert some["points"] > clear["points"] > over["points"]


def test_rain_is_bad_and_times_present():
    r = sunset_assessment(PLACE, wx(weather_code=63, rain_probability=90, cloud_cover=100), date(2026, 12, 22))
    assert r["grade"] == "나쁨"
    assert r["golden_start"] < r["sunset_time"] < r["afterglow_end"]
    assert r["tips"]


def test_no_coordinates_returns_none():
    assert sunset_assessment(SimpleNamespace(latitude=None, longitude=None), wx(), date(2026, 12, 22)) is None
