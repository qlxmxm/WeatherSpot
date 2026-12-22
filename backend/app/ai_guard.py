"""watsonx 무료 한도 보호.

1) 캐시: 같은 장소·날짜·테마·날씨 구간이면 6시간 동안 저장된 가이드를 재사용 (DB ai_guides).
2) 하루 상한: 오늘(KST) 실제 호출(success+error)이 WATSONX_DAILY_LIMIT 이상이면 로컬 RAG 로 전환.
3) 기록: 호출마다 ai_calls 에 success / error / limited / cache_hit 와 지연시간·토큰을 남긴다.
동시에 여러 요청이 들어오면 상한을 1~2건 넘길 수 있다(엄격한 과금 한도가 아니라 보호용).
"""
import logging
from datetime import datetime, time as dtime, timedelta, timezone
from time import monotonic

from sqlalchemy import func, or_, select

from . import rag
from .database import SessionLocal
from .models import AiCall, AiGuide
from .predictions import KST, as_utc, kst_now
from .settings import settings

log = logging.getLogger("weatherspot.ai")
CACHE_TTL = timedelta(hours=6)
COUNTED = ("success", "error")


def _band(value, edges):
    if value is None:
        return "na"
    return str(sum(value >= edge for edge in edges))


def guide_cache_key(place_id: str, visit_date: str | None, theme: str, weather: dict) -> str:
    parts = [
        place_id, visit_date or weather.get("forecast_date") or "", theme,
        "r" + _band(weather.get("rain_probability"), (30, 60)),
        "w" + _band(weather.get("wind_speed"), (5, 7)),
        "c" + _band(weather.get("cloud_cover"), (25, 50, 75)),
        "t" + _band(weather.get("temperature"), (0, 8, 16, 24)),
    ]
    return "|".join(parts)[:200]


def today_start_utc() -> datetime:
    return datetime.combine(kst_now().date(), dtime(0, 0), tzinfo=KST).astimezone(timezone.utc)


def calls_today(session, provider: str = "watsonx") -> int:
    """오늘(KST) 이 제공자의 실제 호출 수. provider 기록이 없는 옛 행은 watsonx 로 본다."""
    same = AiCall.provider == provider
    if provider == "watsonx":
        same = or_(same, AiCall.provider.is_(None))
    return session.scalar(select(func.count(AiCall.id)).where(
        AiCall.status.in_(COUNTED), AiCall.created_at >= today_start_utc(), same)) or 0


def _record(session, place_id, status, latency_ms=None, tokens=None, provider="watsonx"):
    session.add(AiCall(place_id=place_id, status=status, latency_ms=latency_ms, tokens=tokens, provider=provider))


def guarded_visit_guide(place: dict, weather: dict, theme: str = "all", visit_date: str | None = None,
                        estimated_drive_minutes: int | None = None) -> dict:
    args = (place, weather, theme, visit_date, estimated_drive_minutes)
    if not settings.watsonx_configured:
        return _public(rag.create_visit_guide(*args, allow_llm=False))

    place_id = place.get("id") or ""
    key = guide_cache_key(place_id, visit_date, theme, weather)
    with SessionLocal() as session:
        cached = session.get(AiGuide, key)
        if cached is not None and datetime.now(timezone.utc) - as_utc(cached.created_at) < CACHE_TTL:
            _record(session, place_id, "cache_hit")
            session.commit()
            return {"guide": cached.guide, "source": "watsonx-rag", "citations": cached.citations}
        if calls_today(session) >= settings.watsonx_daily_limit:
            _record(session, place_id, "limited")
            session.commit()
            log.info("watsonx daily limit reached; using local RAG")
            return _public(rag.create_visit_guide(*args, allow_llm=False))

    started = monotonic()
    result = rag.create_visit_guide(*args, allow_llm=True)
    latency = round((monotonic() - started) * 1000)
    success = result.get("source") == "watsonx-rag"
    with SessionLocal() as session:
        _record(session, place_id, "success" if success else "error", latency, result.get("tokens"))
        if success:
            entry = session.get(AiGuide, key)
            if entry is None:
                session.add(AiGuide(cache_key=key, place_id=place_id, guide=result["guide"][:2000],
                                    citations=result.get("citations", [])))
            else:
                entry.guide, entry.citations = result["guide"][:2000], result.get("citations", [])
                entry.created_at = datetime.now(timezone.utc)
        session.commit()
    return _public(result)


def _public(result: dict) -> dict:
    return {"guide": result["guide"], "source": result["source"], "citations": result.get("citations", [])}
