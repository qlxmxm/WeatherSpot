"""예측 조회: 백그라운드 수집 스냅샷 우선, 없으면 실시간 계산."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ForecastSnapshot, Place
from .spotscore import sunset_assessment
from .weather import get_weather

KST = ZoneInfo("Asia/Seoul")
SNAPSHOT_FRESH = timedelta(hours=2)
# 예측 등급 → 기대하는 피드백. 적중률 계산 기준.
GRADE_EXPECTATION = {"매우 좋음": "good", "좋음": "good", "보통": "ok", "나쁨": "bad"}


def kst_now() -> datetime:
    return datetime.now(KST)


def kst_today() -> date:
    return kst_now().date()


def as_utc(value: datetime) -> datetime:
    """SQLite 는 tz 정보 없이 돌려주므로 UTC 로 간주한다."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def snapshot_for_feedback(session: Session, place_id: str, target_date: date) -> ForecastSnapshot | None:
    """그날의 '일몰 2시간 전' 스냅샷을 우선, 없으면 가장 최근 스냅샷."""
    rows = session.scalars(
        select(ForecastSnapshot)
        .where(ForecastSnapshot.place_id == place_id, ForecastSnapshot.target_date == target_date)
        .order_by(ForecastSnapshot.collected_at.desc(), ForecastSnapshot.id.desc())
    ).all()
    for row in rows:
        if row.slot == "pre_sunset":
            return row
    return rows[0] if rows else None


def live_prediction(place: Place, target_date: date) -> dict | None:
    """오늘·미래 날짜만 실시간 계산이 가능하다. 예보 연결 실패(샘플값)면 None."""
    if place.latitude is None or target_date < kst_today():
        return None
    weather = get_weather(place.latitude, place.longitude, place.area, target_date.isoformat(), "sunset")
    if weather.get("source") != "open-meteo":
        return None
    return sunset_assessment(place, weather, target_date)


def latest_snapshot_weather(session: Session, place_ids: list[str], target_date: date) -> dict[str, tuple[datetime, dict]]:
    """{place_id: (collected_at_utc, weather)} — 장소별 가장 최근 스냅샷."""
    if not place_ids:
        return {}
    rows = session.execute(
        select(ForecastSnapshot.place_id, ForecastSnapshot.collected_at, ForecastSnapshot.weather)
        .where(ForecastSnapshot.place_id.in_(place_ids), ForecastSnapshot.target_date == target_date)
        .order_by(ForecastSnapshot.collected_at.desc(), ForecastSnapshot.id.desc())
    ).all()
    result: dict[str, tuple[datetime, dict]] = {}
    for place_id, collected_at, weather in rows:
        result.setdefault(place_id, (as_utc(collected_at), weather))
    return result


def is_fresh(collected_at: datetime, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    return now - as_utc(collected_at) < SNAPSHOT_FRESH
