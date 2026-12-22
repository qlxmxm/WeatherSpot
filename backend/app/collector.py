"""백그라운드 날씨 수집: 하루 3회(오전 08:00, 오후 14:00, 일몰 2시간 전).

- 노을 후보 장소의 오늘·내일 예보를 격자별로 한 번씩 가져와 노을 예측을 forecast_snapshots 에 저장.
- (run_date, slot) 유니크 행으로 중복 실행을 막는다(서버 재시작·여러 워커에도 1번만).
- 실패한 격자는 30초, 2분 뒤 재시도. 결과는 collection_runs 에 success/partial/failed 로 남는다.
- 수동 실행: python -m app.collector  (slot=manual-HHMMSS)
"""
import logging
import sys
import threading
import time
from datetime import date, datetime, time as dtime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .database import SessionLocal
from .models import CollectionRun, ForecastSnapshot, Place
from .predictions import KST, kst_now
from .spotscore import sunset_assessment
from .sun import evening_sun_times
from .weather import FETCH_ERRORS, fetch_weather_strict, grid_key

log = logging.getLogger("weatherspot.collector")
REFERENCE = (37.5665, 126.9780)  # 일몰 시각 기준점(서울 시청)
FIXED_SLOTS = {"morning": dtime(8, 0), "afternoon": dtime(14, 0)}
SLOT_GRACE = timedelta(hours=3)  # 서버가 꺼져 있었어도 3시간 안에 켜지면 그 회차를 수집
RETRY_DELAYS = (30, 120)
TARGET_DAYS = (0, 1)  # 오늘, 내일
TICK_SECONDS = 60


def slot_times(day: date) -> dict[str, datetime]:
    times = {name: datetime.combine(day, at, tzinfo=KST) for name, at in FIXED_SLOTS.items()}
    sun = evening_sun_times(day, *REFERENCE)
    sunset = sun["sunset"].astimezone(KST) if sun else datetime.combine(day, dtime(18, 0), tzinfo=KST)
    times["pre_sunset"] = (sunset - timedelta(hours=2)).replace(second=0)
    return times


def due_slots(now: datetime) -> list[str]:
    now = now.astimezone(KST)
    return [name for name, at in sorted(slot_times(now.date()).items(), key=lambda item: item[1])
            if at <= now < at + SLOT_GRACE]


def sunset_places(session) -> list[Place]:
    places = session.scalars(select(Place).where(Place.latitude.is_not(None), Place.longitude.is_not(None))).all()
    return [place for place in places if "sunset" in (place.themes or [])]


def claim_run(session, run_date: date, slot: str) -> CollectionRun | None:
    run = CollectionRun(run_date=run_date, slot=slot, status="running")
    session.add(run)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return None
    return run


def _fetch_with_retry(lat, lon, city, target: str, sleep, attempts_counter: list[int]):
    last_error = None
    for delay in (0, *RETRY_DELAYS):
        if delay:
            sleep(delay)
        attempts_counter[0] += 1
        try:
            return fetch_weather_strict(lat, lon, city, target, "sunset"), None
        except FETCH_ERRORS as error:
            last_error = error
    return None, last_error


def run_collection(slot: str, now: datetime | None = None, sleep=time.sleep) -> CollectionRun | None:
    """한 회차 수집. 이미 같은 회차가 있으면 None."""
    now = (now or kst_now()).astimezone(KST)
    with SessionLocal() as session:
        run = claim_run(session, now.date(), slot)
        if run is None:
            return None
        try:
            places = sunset_places(session)
            groups: dict[tuple[float, float], list[Place]] = {}
            for place in places:
                groups.setdefault(grid_key(place.latitude, place.longitude), []).append(place)
            targets = [now.date() + timedelta(days=offset) for offset in TARGET_DAYS]
            run.places_total = len(places) * len(targets)
            attempts = [0]
            errors: list[str] = []
            ok = 0
            for (lat, lon), group in groups.items():
                for target in targets:
                    weather, error = _fetch_with_retry(lat, lon, group[0].area, target.isoformat(), sleep, attempts)
                    if weather is None:
                        errors.append(f"{lat},{lon} {target}: {type(error).__name__}")
                        continue
                    for place in group:
                        assessment = sunset_assessment(place, {**weather, "city": place.area}, target)
                        if assessment is None:
                            continue
                        session.add(ForecastSnapshot(
                            run_id=run.id, place_id=place.id, target_date=target, slot=slot,
                            grade=assessment["grade"], points=assessment["points"],
                            reasons=assessment["reasons"], weather={**weather, "city": place.area},
                        ))
                        ok += 1
            run.places_ok = ok
            run.attempts = attempts[0]
            run.status = "success" if ok == run.places_total else ("failed" if ok == 0 else "partial")
            run.error = "; ".join(errors)[:500] or None
        except Exception as error:  # 수집이 앱 전체를 멈추지 않도록 기록만 남긴다
            session.rollback()
            run = session.get(CollectionRun, run.id)
            run.status = "failed"
            run.error = f"{type(error).__name__}: {error}"[:500]
            log.exception("collection run failed")
        run.finished_at = datetime.now(timezone.utc)
        session.commit()
        log.info("collection %s %s: %s %s/%s", run.run_date, slot, run.status, run.places_ok, run.places_total)
        return run


def tick(now: datetime | None = None, sleep=time.sleep) -> list[CollectionRun]:
    now = now or kst_now()
    return [run for slot in due_slots(now) if (run := run_collection(slot, now, sleep)) is not None]


class CollectorThread:
    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="weather-collector", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        if self._stop.wait(5):  # 앱이 뜬 직후 DB 준비 시간을 준다
            return
        while True:
            try:
                tick(sleep=self._stop.wait)
            except Exception:
                log.exception("collector tick failed")
            if self._stop.wait(TICK_SECONDS):
                return


collector = CollectorThread()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    result = run_collection(f"manual-{kst_now():%H%M%S}")
    print(f"{result.status} {result.places_ok}/{result.places_total} attempts={result.attempts} error={result.error}")
    sys.exit(0 if result.status != "failed" else 1)
