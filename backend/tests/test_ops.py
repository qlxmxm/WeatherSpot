"""운영 설정: 준비 상태 확인, CORS 설정 파싱."""
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app
from app.settings import Settings


def test_ready_checks_database():
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        assert client.get("/api/ready").json() == {"status": "ok", "service": "weather-spot-api"}


def test_ready_returns_503_when_db_down(monkeypatch):
    from sqlalchemy.exc import OperationalError

    class Broken:
        def __enter__(self):
            raise OperationalError("SELECT 1", {}, Exception("down"))

        def __exit__(self, *args):
            return False
    Base.metadata.create_all(engine)
    with TestClient(app) as client:  # 시작(시드)은 정상 DB 로, 그 뒤 장애를 흉내 낸다
        monkeypatch.setattr("app.main.SessionLocal", lambda: Broken())
        assert client.get("/api/ready").status_code == 503


def test_cors_and_admin_parsing(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example.com, https://b.example.com ,")
    monkeypatch.setenv("ADMIN_EMAILS", " Me@Example.com ,")
    s = Settings()
    assert s.cors_origin_list == ["https://a.example.com", "https://b.example.com"]
    assert s.admin_email_set == {"me@example.com"}
