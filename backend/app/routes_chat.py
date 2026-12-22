"""자연어 추천 채팅 — POST /api/chat.

흐름: 질문 해석(nl_query, 규칙 → 필요할 때만 AI) → 기존 추천 엔진 → 결과 설명.
- 이해한 내용(테마·날짜·출발지·이동시간)을 그대로 돌려줘서 사용자가 확인·수정할 수 있게 한다(기본값은 표시).
- 잘 맞는 곳이 없으면 추천을 억지로 내지 않고, 예보 데이터를 근거로 이유를 설명한 뒤 더 좋은 날·대안을 제안한다.
- 점수·등급은 규칙 엔진이 계산한다. AI 는 테마 분류 보조로만 쓰고, 장소 정보를 만들어내지 않는다.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from .nl_ai import interpret
from .nl_query import (
    LOCATION_LABELS, MAX_FORECAST_DAYS, THEME_LABELS, ParsedQuery, date_label, format_minutes, parse_query,
)
from .predictions import KST, kst_today
from .profiles import PROFILES, CustomSpec, decode_spec, profile_window, resolve_profile, score_criteria, window_for
from .schemas import PlaceResponse, RecommendationFilters, WeatherResponse
from .weather import get_weather

router = APIRouter(prefix="/api/chat", tags=["chat"])

ChatTheme = Literal["sunset", "sunrise", "fog", "clear_sky", "rain", "snow", "stargazing", "moonlight", "cloudscape", "mild_walk"]
ChatLocation = Literal["city-hall", "hongdae", "gangnam", "jamsil"]
BAD_GRADES = {"나쁨", "판단 불가"}
GOOD_GRADES = {"좋음", "매우 좋음"}
MAX_PICKS = 3

# 안 좋을 때의 한 줄 헤드라인과, 날짜 뒤에 붙일 시간대 낱말(오늘 '밤', 내일 '아침')
POOR_TAILS = {
    "stargazing": "별을 보기 힘들 것 같아요",
    "fog": "안개가 낄 것 같지 않아요",
    "rain": "비 소식이 없어요",
    "snow": "눈 소식이 없어요",
    "clear_sky": "하늘이 맑지 않을 것 같아요",
    "sunrise": "일출을 보기 어려울 것 같아요",
    "sunset": "노을이 기대되지 않아요",
    "moonlight": "달을 보기 좋은 밤이 아니에요",
    "cloudscape": "구름 구경하기 어려울 것 같아요",
    "mild_walk": "산책하기 좋은 날씨가 아니에요",
    "custom": "원하시는 날씨 조건에 맞는 날이 아니에요",
}
TIME_WORD = {"stargazing": "밤", "moonlight": "밤", "fog": "아침", "sunrise": "아침"}
EXAMPLE_MESSAGES = [
    "오늘 밤 별이 보고 싶어",
    "안개 낀 고요한 풍경을 보고 싶어",
    "비 오는 날 빗소리 들으며 쉬고 싶어",
    "눈 오는 날 눈 구경하고 싶어",
    "맑은 하늘 아래 산책하고 싶어",
    "노을 보러 가고 싶어",
]


class ChatOverrides(BaseModel):
    """칩(제안 버튼)처럼 이미 확정된 값. 문장 해석보다 우선한다."""
    theme: ChatTheme | None = None
    visit_date: date | None = None
    location: ChatLocation | None = None
    travel_time_minutes: int | None = Field(default=None, ge=15, le=300)
    spec: str | None = Field(default=None, max_length=200)  # '내 취향 조건' 조합(칩에서 조건을 빼거나 날짜를 바꿀 때)

    @field_validator("spec")
    @classmethod
    def valid_spec(cls, value):
        if value:
            decode_spec(value)  # 목록 밖이면 ValueError → 422
        return value or None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=200)
    overrides: ChatOverrides | None = None


class UnderstoodItem(BaseModel):
    field: str
    label: str
    assumed: bool
    hint: str = ""
    spec_without: str | None = None  # 이 조건을 뺀 조합(비어 있으면 뺄 수 없음). field == "quality" 일 때만


class Suggestion(BaseModel):
    label: str
    message: str
    overrides: ChatOverrides | None = None


class ChatContext(BaseModel):
    theme: str | None
    theme_label: str | None
    location: str
    location_label: str
    visit_date: str
    travel_time_minutes: int
    radius_km: float
    spec: str | None = None  # theme == "custom" 일 때 조건 조합


class ChatResponse(BaseModel):
    verdict: Literal["ok", "poor", "unclear"]
    message: str
    explanation: list[str] = Field(default_factory=list)
    understood: list[UnderstoodItem]
    notes: list[str] = Field(default_factory=list)
    context: ChatContext
    recommendations: list[PlaceResponse] = Field(default_factory=list)
    weather: WeatherResponse | None = None
    suggestions: list[Suggestion] = Field(default_factory=list)


def topic_particle(word: str) -> str:
    """'오늘 밤' + 은/는. 마지막 한글 글자의 받침으로 고른다."""
    for char in reversed(word):
        if "가" <= char <= "힣":
            return "은" if (ord(char) - 0xAC00) % 28 else "는"
    return "는"


def is_good(spot: dict) -> bool:
    grade = spot.get("grade")
    return grade not in BAD_GRADES if grade else spot["score"] >= 50


def reasons_without_travel(spot: dict) -> list[str]:
    # 이동 정보와, 판단 없이 값만 적힌 줄("습도 79%")은 설명에서 뺀다.
    return [r for r in spot["score_reasons"] if not r.startswith("예상 차 이동") and r.endswith("요")]


def apply_overrides(parsed: ParsedQuery, overrides: ChatOverrides | None, today: date) -> None:
    if overrides is None:
        return
    if overrides.theme:
        parsed.theme, parsed.theme_source, parsed.custom_spec = overrides.theme, "keyword", None
    if overrides.spec:
        parsed.theme, parsed.theme_source, parsed.custom_spec = "custom", "keyword", decode_spec(overrides.spec)
    if overrides.visit_date:
        latest = today + timedelta(days=MAX_FORECAST_DAYS)
        parsed.visit_date, parsed.date_assumed = max(today, min(latest, overrides.visit_date)), False
    if overrides.location:
        parsed.location, parsed.location_assumed = overrides.location, False
    if overrides.travel_time_minutes:
        parsed.travel_time_minutes, parsed.travel_assumed = overrides.travel_time_minutes, False


def context_of(parsed: ParsedQuery, radius_km: float = 100) -> ChatContext:
    return ChatContext(
        theme=parsed.theme, theme_label=(profile_of(parsed).label if parsed.theme == "custom" else THEME_LABELS.get(parsed.theme)) if parsed.theme else None,
        location=parsed.location, location_label=LOCATION_LABELS[parsed.location],
        visit_date=parsed.visit_date.isoformat(), travel_time_minutes=parsed.travel_time_minutes, radius_km=radius_km,
        spec=parsed.custom_spec.encode() if parsed.custom_spec else None,
    )


def chip(parsed: ParsedQuery, today: date, theme: str, day: date, label: str, travel: int | None = None) -> Suggestion:
    custom = theme == "custom" and parsed.custom_spec is not None
    return Suggestion(
        label=label,
        message=f"{date_label(day, today)} {THEME_LABELS[theme]}",
        overrides=ChatOverrides(theme=None if custom else theme, spec=parsed.custom_spec.encode() if custom else None,
                                visit_date=day, location=parsed.location, travel_time_minutes=travel or parsed.travel_time_minutes),
    )


def profile_of(parsed: ParsedQuery):
    return resolve_profile(parsed.theme, parsed.custom_spec.encode() if parsed.custom_spec else None)


def window_of(parsed: ParsedQuery):
    return profile_window(profile_of(parsed)) if parsed.theme == "custom" else None


def kst_now() -> datetime:
    return datetime.now(KST)


def roll_past_window(parsed: ParsedQuery, today: date, now: datetime, origin: dict) -> None:
    """오늘의 평가 시간대가 이미 끝났으면 내일 예보로 넘긴다(예: 밤 11시에 '안개 낀 아침')."""
    if parsed.visit_date != today or parsed.theme is None:
        return
    custom_window = window_of(parsed)
    weather = get_weather(origin["latitude"], origin["longitude"], origin["label"], today.isoformat(), parsed.theme, custom_window)
    hours, label = weather.get("window_hours"), weather.get("forecast_window")
    if not hours:  # 예보에 시간대 정보가 없으면 프로필 정의에서 구한다
        window = custom_window or window_for(parsed.theme, weather.get("sunrise"))
        hours, label = ([window[0], window[1]], window[2]) if window else (None, None)
    if not hours or weather.get("source") != "open-meteo" or now.hour <= hours[1]:
        return  # 예보를 못 받았거나, 시간대가 진행 중이거나 아직 오지 않았다
    parsed.visit_date = today + timedelta(days=1)
    parsed.date_hint = "시간대가 지나 내일로"
    parsed.notes.insert(0, f"오늘 {label} 시간은 이미 지나서 내일 예보로 찾았어요.")


def evaluate_origin(theme: str, day: date, origin: dict, spec: str | None = None):
    """출발지 격자 예보 하나로 프로필을 평가한다(대략적인 날짜·테마 비교용)."""
    profile = resolve_profile(theme, spec)
    window = profile_window(profile) if theme == "custom" else None
    weather = get_weather(origin["latitude"], origin["longitude"], origin["label"], day.isoformat(), theme, window)
    return score_criteria(profile, weather, day)


def scan_alternatives(parsed: ParsedQuery, today: date, origin: dict):
    """더 좋은 날(같은 테마, 이후 7일)과 대신 볼 만한 테마(같은 날)를 한 번에 동시 조회한다."""
    latest = today + timedelta(days=MAX_FORECAST_DAYS)
    days = [parsed.visit_date + timedelta(days=k) for k in range(1, 8) if parsed.visit_date + timedelta(days=k) <= latest]
    spec = parsed.custom_spec.encode() if parsed.custom_spec else None
    jobs = [("day", day, parsed.theme, day, spec) for day in days]
    jobs += [("theme", key, key, parsed.visit_date, None) for key in PROFILES if key != parsed.theme]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda job: (job[0], job[1], evaluate_origin(job[2], job[3], origin, job[4])), jobs))
    better = sorted(((d, r) for kind, d, r in results if kind == "day" and r.grade in GOOD_GRADES),
                    key=lambda item: (-item[1].points, item[0]))
    alternatives = sorted(((k, r) for kind, k, r in results if kind == "theme" and r.grade in GOOD_GRADES),
                          key=lambda item: -item[1].points)[:2]
    return better, alternatives


def unclear_response(parsed: ParsedQuery, today: date) -> ChatResponse:
    return ChatResponse(
        verdict="unclear",
        message="어떤 날씨나 풍경을 원하시는지 조금만 더 알려주시겠어요? 예를 들어 이렇게 말씀해 주세요.",
        understood=[UnderstoodItem(**item) for item in parsed.understood(today)], notes=parsed.notes,
        context=context_of(parsed),
        suggestions=[Suggestion(label=text, message=text) for text in EXAMPLE_MESSAGES],
    )


def build_chat_response(request: ChatRequest) -> ChatResponse:
    from . import main as app_main  # 순환 import 방지: 추천 엔진은 main 에 있다

    today = kst_today()
    parsed = parse_query(request.message, today)
    apply_overrides(parsed, request.overrides, today)
    if parsed.theme is None:  # 규칙으로 못 알아들은 문장만 AI 가 성질 조합으로 해석한다
        if result := interpret(request.message):
            parsed.theme, parsed.theme_source, parsed.custom_spec = "custom", "ai", result.spec
            parsed.notes.append("AI가 문장을 날씨 조건으로 해석했어요. 아래 '이렇게 이해했어요'에서 조건을 빼면 다시 찾아요.")
            parsed.notes += result.notes
    if parsed.theme is None:
        return unclear_response(parsed, today)

    profile = profile_of(parsed) if parsed.theme in PROFILES or parsed.theme == "custom" else None
    theme_label = profile.label if parsed.theme == "custom" else THEME_LABELS[parsed.theme]
    origin = {**app_main.ORIGINS[parsed.location]}
    if not (request.overrides and request.overrides.visit_date):  # 칩으로 고른 날짜는 그대로 존중한다
        roll_past_window(parsed, today, kst_now(), origin)
    filters = RecommendationFilters(
        theme=parsed.theme, location=parsed.location, radius_km=100,
        visit_date=parsed.visit_date, travel_time_minutes=parsed.travel_time_minutes,
        spec=parsed.custom_spec.encode() if parsed.custom_spec else None,
    )
    found = app_main.recommendations(filters)
    spots = found["recommendations"]
    picks = [spot for spot in spots if is_good(spot)][:MAX_PICKS]

    base = dict(
        understood=[UnderstoodItem(**item) for item in parsed.understood(today)],
        context=context_of(parsed), weather=found["weather"],
    )
    notes = list(parsed.notes)
    when = date_label(parsed.visit_date, today)
    if parsed.theme in TIME_WORD:
        when = f"{when} {TIME_WORD[parsed.theme]}"

    if picks:
        for spot in picks:  # 점수에 반영하지 못한 정보(빛공해 등)를 숨기지 않는다
            for tip in spot.get("tips") or []:
                if profile is not None and tip not in notes and "핵심 조건" not in tip:
                    notes.append(tip)
        top = picks[0]
        weak = [spot for spot in picks if spot.get("grade") == "보통"]
        if weak:  # '보통'이 섞였는데 전부 잘 맞는다고 말하면 과장이다
            message = f"{when}{topic_particle(when)} {theme_label} 조건에 맞는 곳을 {len(picks)}곳 찾았어요. 다만 '보통'인 곳도 있어요."
        else:
            message = f"{when}{topic_particle(when)} {theme_label}에 잘 맞는 곳 {len(picks)}곳을 찾았어요."
        if len(picks) < MAX_PICKS:
            message += " 조건에 맞는 곳이 이만큼이에요."
        return ChatResponse(verdict="ok", message=message, explanation=reasons_without_travel(top)[:3],
                            notes=notes, recommendations=picks, **base)

    # 잘 맞는 곳이 없다 — 이유를 데이터로 설명하고 대안을 제안한다.
    suggestions: list[Suggestion] = []
    if not spots:
        wider = min(300, max(120, parsed.travel_time_minutes * 2))
        message = f"차로 {format_minutes(parsed.travel_time_minutes)} 안에 갈 수 있는 후보 장소가 없어요."
        explanation = ["후보 장소는 대부분 서울·수도권에 있어서, 이동시간이 너무 짧으면 비어 있을 수 있어요."]
        if wider > parsed.travel_time_minutes:
            suggestions.append(chip(parsed, today, parsed.theme, parsed.visit_date, f"이동시간 {format_minutes(wider)}로 넓혀 보기", wider))
        return ChatResponse(verdict="poor", message=message, explanation=explanation, notes=notes,
                            suggestions=suggestions, **base)

    top = spots[0]
    if top.get("grade") == "판단 불가":
        message = f"{when}의 {theme_label} 조건은 예보 자료가 부족해서 판단하기 어려워요."
        explanation = [note for note in top.get("tips", []) if "판단할 수 없" in note] or ["예보 자료를 충분히 가져오지 못했어요."]
    else:
        message = f"아쉽지만 {when}{topic_particle(when)} {POOR_TAILS[parsed.theme]}."
        explanation = top.get("cautions") or reasons_without_travel(top)[:3]  # 불리한 근거만

    if profile is not None:
        better, alternatives = scan_alternatives(parsed, today, origin)
        if better:
            day, result = better[0]
            explanation.append(f"{date_label(day, today, with_date=True)}에는 {result.grade} 예상이에요 — {result.reasons[0]}.")
            suggestions.append(chip(parsed, today, parsed.theme, day, f"{date_label(day, today)} {theme_label} 다시 찾기"))
        else:
            explanation.append("앞으로 일주일 안에는 이 조건에 잘 맞는 날이 보이지 않아요.")
        for key, result in alternatives:
            suggestions.append(chip(parsed, today, key, parsed.visit_date, f"대신 '{PROFILES[key].label}' 보기 ({result.grade})"))

    notes += [tip for tip in top.get("tips", []) if tip not in notes and "핵심 조건" not in tip and "판단할 수 없" not in tip]
    return ChatResponse(verdict="poor", message=message, explanation=explanation, notes=notes,
                        suggestions=suggestions, **base)


@router.post("", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    return build_chat_response(request)
