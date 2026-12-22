from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

UNKNOWN = "미확인"
ATTRIBUTE_VALUES = ("가능", "불가", UNKNOWN)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Place(Base):
    __tablename__ = "places"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    area: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    themes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    emoji: Mapped[str] = mapped_column(String(16), nullable=False, default="📍")
    color: Mapped[str] = mapped_column(String(24), nullable=False, default="sage")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    osm_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="sample")
    # 노을 전용 속성: 직접 확인한 값만 넣는다. 확인 전에는 0 / "미확인".
    west_openness: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0 미평가, 1~5
    parking: Mapped[str] = mapped_column(String(8), nullable=False, default=UNKNOWN)
    toilet: Mapped[str] = mapped_column(String(8), nullable=False, default=UNKNOWN)
    car_camping: Mapped[str] = mapped_column(String(8), nullable=False, default=UNKNOWN)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_note: Mapped[str | None] = mapped_column(String(300), nullable=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Favorite(Base):
    __tablename__ = "favorites"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    place_id: Mapped[str] = mapped_column(ForeignKey("places.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CollectionRun(Base):
    """백그라운드 날씨 수집 1회 = 1행. (run_date, slot) 유니크로 중복 실행을 막는다."""
    __tablename__ = "collection_runs"
    __table_args__ = (UniqueConstraint("run_date", "slot", name="uq_collection_runs_date_slot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_date: Mapped[date] = mapped_column(Date, nullable=False)
    slot: Mapped[str] = mapped_column(String(32), nullable=False)  # morning / afternoon / pre_sunset / manual-HHMMSS
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")  # running/success/partial/failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    places_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    places_ok: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ForecastSnapshot(Base):
    """수집 시점의 장소별 노을 예측. 피드백 적중률 계산의 기준이 된다."""
    __tablename__ = "forecast_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("collection_runs.id", ondelete="SET NULL"), nullable=True)
    place_id: Mapped[str] = mapped_column(ForeignKey("places.id", ondelete="CASCADE"), nullable=False, index=True)
    target_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    slot: Mapped[str] = mapped_column(String(32), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    grade: Mapped[str] = mapped_column(String(16), nullable=False)
    points: Mapped[int] = mapped_column(Integer, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    weather: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Feedback(Base):
    """1탭 피드백. 그날 예측 등급을 함께 저장한다. (user, place, visit_date)당 1개, 다시 누르면 수정."""
    __tablename__ = "feedback"
    __table_args__ = (UniqueConstraint("user_id", "place_id", "visit_date", name="uq_feedback_user_place_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    place_id: Mapped[str] = mapped_column(ForeignKey("places.id", ondelete="CASCADE"), nullable=False)
    visit_date: Mapped[date] = mapped_column(Date, nullable=False)
    rating: Mapped[str] = mapped_column(String(8), nullable=False)  # bad / ok / good
    predicted_grade: Mapped[str | None] = mapped_column(String(16), nullable=True)
    predicted_points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prediction_source: Mapped[str] = mapped_column(String(16), nullable=False, default="none")  # snapshot / live / none
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("forecast_snapshots.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AiGuide(Base):
    """watsonx 가이드 캐시. 같은 장소·날짜·테마·날씨 구간이면 다시 호출하지 않는다."""
    __tablename__ = "ai_guides"

    cache_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    place_id: Mapped[str] = mapped_column(String(64), nullable=False)
    guide: Mapped[str] = mapped_column(String(2000), nullable=False)
    citations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AiCall(Base):
    """AI 호출 기록. status: success / error / limited / cache_hit. provider: watsonx / gemini(없으면 watsonx 로 본다)"""
    __tablename__ = "ai_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    place_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider: Mapped[str | None] = mapped_column(String(16), nullable=True)
