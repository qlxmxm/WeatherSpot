"""1탭 피드백 (로그인 사용자만). 그날의 예측 등급을 서버가 찾아 함께 저장한다."""
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import get_current_user
from .database import get_db
from .models import Feedback, Place, User, utc_now
from .predictions import kst_today, live_prediction, snapshot_for_feedback
from .schemas import FeedbackRequest, FeedbackResponse

router = APIRouter(tags=["feedback"])
FEEDBACK_WINDOW_DAYS = 3  # 오늘 포함 최근 3일 전까지 남길 수 있다.


def serialize(feedback: Feedback) -> dict:
    return {
        "place_id": feedback.place_id,
        "visit_date": feedback.visit_date,
        "rating": feedback.rating,
        "predicted_grade": feedback.predicted_grade,
        "predicted_points": feedback.predicted_points,
        "prediction_source": feedback.prediction_source,
    }


@router.post("/api/feedback", response_model=FeedbackResponse)
def submit_feedback(
    payload: FeedbackRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
):
    today = kst_today()
    if payload.visit_date > today:
        raise HTTPException(status_code=422, detail="다녀온 뒤에 평가해 주세요. 미래 날짜는 평가할 수 없어요.")
    if payload.visit_date < today - timedelta(days=FEEDBACK_WINDOW_DAYS):
        raise HTTPException(status_code=422, detail=f"최근 {FEEDBACK_WINDOW_DAYS}일 이내 방문만 평가할 수 있어요.")
    place = session.get(Place, payload.place_id)
    if place is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="장소를 찾을 수 없습니다.")

    feedback = session.scalar(select(Feedback).where(
        Feedback.user_id == user.id, Feedback.place_id == place.id, Feedback.visit_date == payload.visit_date))
    if feedback is None:
        # 예측은 처음 남길 때 한 번만 고정한다(다시 눌러도 '그날의 예측'이 바뀌지 않도록).
        snapshot = snapshot_for_feedback(session, place.id, payload.visit_date)
        if snapshot is not None:
            prediction = {"grade": snapshot.grade, "points": snapshot.points, "source": "snapshot", "snapshot_id": snapshot.id}
        else:
            live = live_prediction(place, payload.visit_date)
            prediction = ({"grade": live["grade"], "points": live["points"], "source": "live", "snapshot_id": None}
                          if live else {"grade": None, "points": None, "source": "none", "snapshot_id": None})
        feedback = Feedback(
            user_id=user.id, place_id=place.id, visit_date=payload.visit_date, rating=payload.rating,
            predicted_grade=prediction["grade"], predicted_points=prediction["points"],
            prediction_source=prediction["source"], snapshot_id=prediction["snapshot_id"],
        )
        session.add(feedback)
    else:
        feedback.rating = payload.rating
        feedback.updated_at = utc_now()
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="동시에 저장 요청이 들어왔어요. 다시 시도해 주세요.")
    return serialize(feedback)


@router.get("/api/me/feedback", response_model=list[FeedbackResponse])
def my_feedback(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
    visit_date: date | None = Query(default=None),
):
    statement = select(Feedback).where(Feedback.user_id == user.id)
    if visit_date is not None:
        statement = statement.where(Feedback.visit_date == visit_date)
    rows = session.scalars(statement.order_by(Feedback.visit_date.desc(), Feedback.id.desc()).limit(200)).all()
    return [serialize(row) for row in rows]
