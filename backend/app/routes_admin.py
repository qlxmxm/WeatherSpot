"""관리자 통계: 수집 성공률, 피드백 적중률, watsonx 사용량, 장소 확인 현황. (ADMIN_EMAILS 사용자만)"""
from collections import Counter
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .ai_guard import today_start_utc
from .auth import require_admin
from .collector import run_collection
from .database import get_db
from .models import AiCall, CollectionRun, Feedback, Place, User
from .predictions import GRADE_EXPECTATION, KST, kst_now, kst_today
from .settings import settings

router = APIRouter(prefix="/api/admin", tags=["admin"])
GRADE_ORDER = ["매우 좋음", "좋음", "보통", "나쁨"]


def rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator * 100, 1) if denominator else None


def collection_stats(session: Session, since) -> dict:
    runs = session.scalars(select(CollectionRun).where(CollectionRun.run_date >= since)
                           .order_by(CollectionRun.run_date.desc(), CollectionRun.id.desc())).all()
    total = sum(run.places_total for run in runs)
    ok = sum(run.places_ok for run in runs)
    return {
        "runs": len(runs),
        "by_status": dict(Counter(run.status for run in runs)),
        "success_rate": rate(ok, total),
        "recent": [{
            "run_date": run.run_date.isoformat(), "slot": run.slot, "status": run.status,
            "places_ok": run.places_ok, "places_total": run.places_total, "attempts": run.attempts,
            "error": run.error,
            "started_at": run.started_at.isoformat() if run.started_at else None,
        } for run in runs[:20]],
    }


def feedback_stats(session: Session, since) -> dict:
    rows = session.scalars(select(Feedback).where(Feedback.visit_date >= since)).all()
    predicted = [row for row in rows if row.predicted_grade in GRADE_EXPECTATION]
    hits = [row for row in predicted if GRADE_EXPECTATION[row.predicted_grade] == row.rating]
    by_grade = {}
    for grade in GRADE_ORDER:
        group = [row for row in predicted if row.predicted_grade == grade]
        if not group:
            continue
        counts = Counter(row.rating for row in group)
        hit = sum(GRADE_EXPECTATION[grade] == row.rating for row in group)
        by_grade[grade] = {"count": len(group), "good": counts["good"], "ok": counts["ok"], "bad": counts["bad"],
                           "hit_rate": rate(hit, len(group))}
    return {
        "total": len(rows),
        "with_prediction": len(predicted),
        "by_rating": dict(Counter(row.rating for row in rows)),
        "hit_rate": rate(len(hits), len(predicted)),
        "by_grade": by_grade,
        "rule": "매우 좋음·좋음→좋았음, 보통→보통, 나쁨→별로 이면 적중",
    }


def ai_stats(session: Session) -> dict:
    today = today_start_utc()
    month_start = datetime.combine(kst_now().date().replace(day=1), dtime(0, 0), tzinfo=KST).astimezone(timezone.utc)
    today_counts = dict(session.execute(select(AiCall.status, func.count(AiCall.id))
                                        .where(AiCall.created_at >= today).group_by(AiCall.status)).all())
    tokens_today = session.scalar(select(func.sum(AiCall.tokens)).where(AiCall.created_at >= today)) or 0
    tokens_month = session.scalar(select(func.sum(AiCall.tokens)).where(AiCall.created_at >= month_start)) or 0
    used = today_counts.get("success", 0) + today_counts.get("error", 0)
    return {
        "configured": settings.watsonx_configured,
        "daily_limit": settings.watsonx_daily_limit,
        "used_today": used,
        "remaining_today": max(0, settings.watsonx_daily_limit - used),
        "today": today_counts,
        "tokens_today": int(tokens_today),
        "tokens_month": int(tokens_month),
        "note": "토큰은 우리 서버가 받은 응답 기준. 실제 남은 무료 한도는 IBM 콘솔에서 확인.",
    }


def place_stats(session: Session) -> dict:
    curated = session.scalars(select(Place).where(Place.source == "curated")).all()
    return {
        "curated": len(curated),
        "verified": sum(place.verified for place in curated),
        "unverified": [place.id for place in curated if not place.verified],
    }


@router.get("/stats")
def admin_stats(
    _: Annotated[User, Depends(require_admin)],
    session: Annotated[Session, Depends(get_db)],
    days: int = Query(default=14, ge=1, le=90),
):
    since = kst_today() - timedelta(days=days - 1)
    return {
        "days": days,
        "since": since.isoformat(),
        "collector_enabled": settings.collector_enabled,
        "collection": collection_stats(session, since),
        "feedback": feedback_stats(session, since),
        "ai": ai_stats(session),
        "places": place_stats(session),
    }


@router.post("/collect", status_code=status.HTTP_202_ACCEPTED)
def trigger_collection(_: Annotated[User, Depends(require_admin)], background: BackgroundTasks):
    slot = f"manual-{kst_now():%H%M%S}"
    background.add_task(run_collection, slot)
    return {"accepted": True, "slot": slot}
