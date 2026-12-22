"""테스트 공용: 가짜 예보, 장소, 가입 헬퍼."""
from app.models import Place


def fake_weather(lat, lon, city, target_date, theme, cloud=70, rain=10, code=2):
    return {
        "city": city, "temperature": 12, "condition": "구름 조금", "weather_code": code,
        "humidity": 50, "wind_speed": 2.0, "cloud_cover": cloud, "rain_probability": rain,
        "sunset": "17:20", "forecast_date": target_date, "forecast_window": "w",
        "source": "open-meteo", "observed_at": None, "is_stale": False,
    }


def make_place(pid, lat=37.45, lon=126.37, source="curated", west=0):
    return Place(id=pid, name=pid, area="인천", kind="해변", distance_km=1.0, tags=[], themes=["sunset"],
                 description="d", emoji="x", color="peach", latitude=lat, longitude=lon, source=source,
                 west_openness=west)


def register(client, email="user@weatherspot-tests.com"):
    r = client.post("/api/auth/register", json={"email": email, "password": "password-1234"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
