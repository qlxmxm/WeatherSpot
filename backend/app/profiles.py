"""선호 날씨 프로필 엔진 — 규칙 기반 추정.

사람마다 좋아하는 날씨가 다르므로, '원하는 날씨 조건'을 프로필(조건 묶음)로 정의하고
실제 예보가 그 조건에 얼마나 맞는지를 공통 방식으로 계산한다. 노을은 기존 전용 규칙(scoring.py)을 그대로 쓴다.

- 각 조건은 이상 구간(lo~hi)과 허용 폭(tol)을 가진다. 구간 안이면 1, 벗어날수록 0으로 줄어든다.
- 점수 = 가중 평균 × 100. 확률(%)이 아니라 등급 + 한 줄 근거로 보여준다.
- 값은 검증되지 않은 경험칙이며 사용자 피드백으로 보정할 예정이다.
- 장소 속성(시야·빛공해 등)은 직접 확인한 값만 쓰므로, 확인되지 않은 것은 점수에 넣지 않고 notes 로 알린다.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .scoring import grade_for

KST = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True)
class Criterion:
    metric: str  # 날씨 dict 의 키 (moon_illumination 은 날짜로 계산)
    label: str
    weight: float
    lo: float | None = None  # 이 값 이상이 이상적 (None 이면 하한 없음)
    hi: float | None = None  # 이 값 이하가 이상적 (None 이면 상한 없음)
    lo_tol: float = 1.0  # lo 아래로 이만큼 벗어나면 적합도 0
    hi_tol: float = 1.0  # hi 위로 이만큼 벗어나면 적합도 0
    unit: str = ""
    decimals: int = 0
    scale: float = 1.0  # 표시용 배율(달 밝기 0~1 → %)
    core: bool = False  # 이 테마를 정의하는 핵심 조건(전부 안 맞으면 등급을 '나쁨'으로 제한)
    limit_fit: float = 0.0  # 이 조건의 적합도가 이 값 미만이면
    limit_points: int = 100  # 점수를 이 값까지만 허용한다(예: 달이 밝으면 최고 등급 불가)
    good: str = ""  # 적합도 0.7 이상일 때의 근거 ({v} 에 값)
    bad: str = ""  # 적합도 0.3 이하일 때의 근거
    bad_lo: str = ""  # 하한 미달일 때(없으면 bad)
    bad_hi: str = ""  # 상한 초과일 때(없으면 bad)

    def fit(self, value: float) -> float:
        if self.lo is not None and value < self.lo:
            return max(0.0, 1 - (self.lo - value) / self.lo_tol)
        if self.hi is not None and value > self.hi:
            return max(0.0, 1 - (value - self.hi) / self.hi_tol)
        return 1.0

    def reason(self, value: float, fit: float) -> str:
        shown = f"{value * self.scale:.{self.decimals}f}"
        template = ""
        if fit >= 0.7:
            template = self.good
        elif fit <= 0.3:
            below = self.lo is not None and value < self.lo
            template = (self.bad_lo if below else self.bad_hi) or self.bad
        if template:
            return template.format(v=shown)
        return f"{self.label} {shown}{self.unit}"  # 중간 적합도는 값만 보여준다


@dataclass(frozen=True)
class Profile:
    key: str
    label: str
    emoji: str
    description: str
    window: tuple[int, int]  # 평가 시간대(시)
    window_name: str
    criteria: tuple[Criterion, ...]
    notes: tuple[str, ...] = ()
    anchor: str | None = None  # "sunrise" 면 일출 시각 기준으로 창을 옮긴다


@dataclass
class ProfileResult:
    points: int
    grade: str
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    against: list[str] = field(default_factory=list)  # 이 날씨에 불리한 근거만(왜 안 좋은지 설명할 때 사용)


GLOSSARY_FILE = Path(__file__).resolve().parent / "knowledge" / "weather_glossary.json"


@dataclass(frozen=True)
class Quality:
    """날씨 성질 하나: 예보 수치 하나를 어떻게 판단하는지의 기본 규칙(사전의 qualities)."""
    id: str
    label: str  # 화면 칩에 보이는 짧은 이름
    ask: str  # AI 프롬프트에 쓰는 한 줄 설명
    aliases: tuple[str, ...]
    opposite: str | None
    basis: str  # 값의 근거(정의인지 경험칙인지)
    metric: str
    defaults: dict
    window: tuple[int, int] | None = None  # 이 성질이 주로 나타나는 시간대(시, 끝 포함)
    window_name: str = ""


def load_glossary(path: Path = GLOSSARY_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def build_criterion(quality: Quality, weight: float, **overrides) -> Criterion:
    return Criterion(metric=quality.metric, weight=weight, **{**quality.defaults, **overrides})


def _build(glossary: dict) -> tuple[dict[str, Quality], dict[str, Profile]]:
    qualities = {
        qid: Quality(qid, q["label"], q["ask"], tuple(q["aliases"]), q["opposite"], q["basis"], q["metric"], dict(q["criterion"]),
                     tuple(q["window"]) if q.get("window") else None, q.get("window_name", ""))
        for qid, q in glossary["qualities"].items()
    }
    profiles = {}
    for key, preset in glossary["presets"].items():
        criteria = []
        for entry in preset["criteria"]:
            entry = dict(entry)
            quality, weight = qualities[entry.pop("quality")], entry.pop("weight")
            criteria.append(build_criterion(quality, weight, **entry))
        profiles[key] = Profile(
            key=key, label=preset["label"], emoji=preset["emoji"], description=preset["description"],
            window=tuple(preset["window"]), window_name=preset["window_name"], criteria=tuple(criteria),
            notes=tuple(preset["notes"]), anchor=preset.get("anchor"),
        )
    return qualities, profiles


GLOSSARY = load_glossary()
QUALITIES, PROFILES = _build(GLOSSARY)
TIME_WINDOWS = {k: (v["label"], tuple(v["hours"])) for k, v in GLOSSARY["time_windows"].items()}

PROFILE_THEMES = frozenset(PROFILES)

# 노을은 전용 규칙(scoring.py / spotscore.py)을 쓰므로 프로필 엔진 대상이 아니지만 목록에는 함께 보여준다.
SUNSET_ENTRY = {"key": "sunset", "label": "노을", "emoji": "🌇", "description": "해 질 무렵 골든아워와 노을", "engine": "sunset"}

CORE_MIN_FIT = 0.2  # 핵심 조건의 적합도가 모두 이 값 미만이면
CORE_CAP_POINTS = 34  # 점수를 '나쁨' 구간으로 제한한다
MIN_COVERAGE = 0.6  # 가중치 기준으로 이만큼 이상의 항목 자료가 있어야 점수를 낸다

SYNODIC_DAYS = 29.530588853
NEW_MOON_REFERENCE = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)


def moon_illumination(day: date) -> float:
    """해당 날짜 밤 9시(KST)의 달 밝기(0~1). 평균 삭망월 기준 근사값이라 하루 안팎 오차가 있다."""
    at = datetime(day.year, day.month, day.day, 21, tzinfo=KST).astimezone(timezone.utc)
    phase = ((at - NEW_MOON_REFERENCE).total_seconds() / 86400 % SYNODIC_DAYS) / SYNODIC_DAYS
    return round((1 - math.cos(2 * math.pi * phase)) / 2, 2)


def window_for(key: str, sunrise: str | None = None) -> tuple[int, int, str] | None:
    """프리셋 프로필의 평가 시간대. 프리셋이 아니면 None."""
    profile = PROFILES.get(key)
    return profile_window(profile, sunrise) if profile else None


def profile_window(profile: "Profile", sunrise: str | None = None) -> tuple[int, int, str]:
    start, end = profile.window
    if profile.anchor == "sunrise" and sunrise:
        hour = int(sunrise[:2])
        start, end = max(0, hour - 1), min(23, hour + 1)
    return start, end, f"{profile.window_name} {start:02d}:00–{end:02d}:00"


def catalog() -> list[dict]:
    items = [SUNSET_ENTRY]
    for profile in PROFILES.values():
        items.append({
            "key": profile.key, "label": profile.label, "emoji": profile.emoji,
            "description": profile.description, "engine": "profile",
            "window": f"{profile.window_name} {profile.window[0]:02d}:00–{profile.window[1]:02d}:00",
        })
    return items


# ── 사용자 문장에서 만든 임시 조합(AI 가 고른 성질 + 가중치) ─────────────────────────────────
# 서버에 저장하지 않고 spec 문자열("원하는:가중치,…|피할 것,…|시간대")로 매번 복원한다. 목록 밖의 값은 모두 거부한다.
CUSTOM = GLOSSARY["custom"]


@dataclass(frozen=True)
class CustomSpec:
    wants: tuple[tuple[str, float], ...] = ()  # (성질 id, 가중치)
    avoids: tuple[str, ...] = ()  # 피하고 싶은 성질 id (반대 성질로 바뀌어 계산된다)
    time: str | None = None  # TIME_WINDOWS 의 키

    def encode(self) -> str:
        wants = ",".join(f"{qid}:{weight:g}" for qid, weight in self.wants)
        return f"{wants}|{','.join(self.avoids)}|{self.time or ''}"


def sanitize_spec(wants, avoids=(), time: str | None = None, strict: bool = False) -> tuple[CustomSpec, list[str]]:
    """원하는 성질·피할 성질·시간대를 검증하고 충돌을 정리한다. strict 면 알 수 없는 값에 ValueError, 아니면 빼고 안내한다."""
    notes: list[str] = []

    def unknown(what: str):
        if strict:
            raise ValueError(f"알 수 없는 {what}")
        notes.append(f"알 수 없는 {what}은(는) 반영하지 않았어요.")

    chosen: dict[str, float] = {}
    for qid, weight in wants:
        if qid not in QUALITIES:
            unknown(f"조건 '{str(qid)[:30]}'")
            continue
        try:
            weight = float(weight)
        except (TypeError, ValueError):
            if strict:
                raise ValueError(f"'{qid}'의 가중치가 숫자가 아님")
            weight = CUSTOM["default_weight"]
        if not math.isfinite(weight):
            weight = CUSTOM["default_weight"]
        weight = min(CUSTOM["weight_max"], max(CUSTOM["weight_min"], weight))
        chosen[qid] = max(chosen.get(qid, 0.0), weight)
    # 서로 반대인 성질을 함께 원하면 가중치가 높은 쪽만 남긴다.
    for qid in list(chosen):
        opposite = QUALITIES[qid].opposite
        if qid in chosen and opposite in chosen:
            keep, drop = (qid, opposite) if chosen[qid] >= chosen[opposite] else (opposite, qid)
            del chosen[drop]
            notes.append(f"'{QUALITIES[qid].label}'과 '{QUALITIES[opposite].label}'은 함께 원할 수 없어 '{QUALITIES[keep].label}'만 반영했어요.")

    kept_avoids: list[str] = []
    for qid in avoids:
        if qid not in QUALITIES:
            unknown(f"피할 조건 '{str(qid)[:30]}'")
            continue
        opposite = QUALITIES[qid].opposite
        if opposite is None:
            notes.append(f"'{QUALITIES[qid].label}'을(를) 피하는 조건은 아직 지원하지 않아 반영하지 않았어요.")
        elif qid in chosen:
            notes.append(f"'{QUALITIES[qid].label}'을(를) 원하면서 피할 수는 없어 원하는 쪽만 반영했어요.")
        elif opposite in chosen or qid in kept_avoids:
            continue  # 이미 같은 조건이 들어 있다
        else:
            kept_avoids.append(qid)

    limit = CUSTOM["max_qualities"]
    if len(chosen) + len(kept_avoids) > limit:  # 가중치가 큰 원하는 조건을 우선 남긴다
        ranked = sorted(chosen.items(), key=lambda item: -item[1])[:limit]
        chosen = {qid: chosen[qid] for qid, _ in ranked}
        kept_avoids = kept_avoids[: max(0, limit - len(chosen))]
        notes.append(f"조건은 최대 {limit}개까지만 반영해요.")

    if time:
        if time not in TIME_WINDOWS:
            unknown(f"시간대 '{str(time)[:20]}'")
            time = None
    return CustomSpec(tuple(chosen.items()), tuple(kept_avoids), time or None), notes


def decode_spec(text: str) -> CustomSpec:
    """주소로 받은 spec 문자열을 엄격하게 복원한다(잘못되면 ValueError)."""
    parts = (text or "").strip().split("|")
    if len(parts) > 3:
        raise ValueError("형식이 올바르지 않음")
    parts += [""] * (3 - len(parts))
    wants = []
    for token in filter(None, (t.strip() for t in parts[0].split(","))):
        qid, _, weight = token.partition(":")
        wants.append((qid, weight if weight else CUSTOM["default_weight"]))
    avoids = [t.strip() for t in parts[1].split(",") if t.strip()]
    spec, _ = sanitize_spec(wants, avoids, parts[2].strip() or None, strict=True)
    if not spec.wants and not spec.avoids:
        raise ValueError("조건이 비어 있음")
    return spec


@dataclass(frozen=True)
class CustomBuild:
    profile: "Profile"
    items: tuple[dict, ...]  # 화면 칩용: 어떤 성질을 어떤 가중치로 썼는지


def build_custom_profile(spec: CustomSpec, title: str | None = None) -> CustomBuild:
    criteria, items = [], []
    for qid, weight in spec.wants:
        quality = QUALITIES[qid]
        strong = weight >= CUSTOM["core_weight"]
        # 강하게(가중치 2 이상) 원한 조건이 완전히 안 맞으면 다른 조건이 좋아도 '나쁨'으로 제한한다
        extra = {"core": True, "limit_fit": CORE_MIN_FIT, "limit_points": CORE_CAP_POINTS} if strong else {}
        criteria.append(build_criterion(quality, weight, **extra))
        items.append({"quality": qid, "label": quality.label, "weight": weight, "avoid": False})
    for qid in spec.avoids:  # 피하고 싶은 것은 반대 성질을 원하는 것으로 바꿔 계산한다
        opposite = QUALITIES[QUALITIES[qid].opposite]
        criteria.append(build_criterion(opposite, CUSTOM["avoid_weight"]))
        items.append({"quality": qid, "label": QUALITIES[qid].label, "weight": CUSTOM["avoid_weight"], "avoid": True})

    if spec.time:
        name, hours = TIME_WINDOWS[spec.time]
        window, window_name = hours, f"{name} 시간대"
    else:
        lead = next((QUALITIES[qid] for qid, _ in spec.wants if QUALITIES[qid].window), None)
        if lead:
            window, window_name = lead.window, lead.window_name
        else:
            default = CUSTOM["default_window"]
            window, window_name = tuple(default["hours"]), default["name"]

    names = [QUALITIES[qid].label for qid, _ in spec.wants] or [f"{QUALITIES[qid].label} 피하기" for qid in spec.avoids]
    label = (title or " · ".join(names))[:30]
    notes = ["사용자 문장을 해석해 만든 조건이에요. 기준값은 검증 전 경험칙이에요."]
    notes += sorted({q.basis for qid in [*(w for w, _ in spec.wants), *spec.avoids] for q in [QUALITIES[qid]] if "근사" in q.basis})
    profile = Profile(key="custom", label=label, emoji="✨", description="사용자 문장에서 만든 조건 조합",
                      window=tuple(window), window_name=window_name, criteria=tuple(criteria), notes=tuple(notes))
    return CustomBuild(profile, tuple(items))


@lru_cache(maxsize=256)
def custom_profile_from_spec(spec_text: str) -> Profile:
    return build_custom_profile(decode_spec(spec_text)).profile


def resolve_profile(theme: str, spec: str | None = None) -> Profile | None:
    """테마 이름(프리셋) 또는 theme='custom' + spec 으로 프로필을 구한다. 프로필이 아닌 테마는 None."""
    if theme in PROFILES:
        return PROFILES[theme]
    if theme == "custom":
        return custom_profile_from_spec(spec or "")
    return None


def score_profile(key: str, weather: dict, visit_date: date) -> ProfileResult:
    return score_criteria(PROFILES[key], weather, visit_date)


def score_criteria(profile: Profile, weather: dict, visit_date: date) -> ProfileResult:
    """프로필(프리셋이든 AI가 만든 임시 조합이든) 하나를 예보에 대어 점수·등급·근거를 계산한다."""
    metrics = dict(weather)
    metrics["moon_illumination"] = moon_illumination(visit_date)

    total_weight = used_weight = accumulated = 0.0
    scored: list[tuple[float, float, str]] = []  # (영향도, 적합도, 근거)
    core_fits: list[float] = []
    limits: list[tuple[str, int]] = []
    missing: list[str] = []
    for criterion in profile.criteria:
        total_weight += criterion.weight
        value = metrics.get(criterion.metric)
        if value is None:
            missing.append(criterion.label)
            continue
        fit = criterion.fit(value)
        used_weight += criterion.weight
        accumulated += criterion.weight * fit
        if criterion.core:
            core_fits.append(fit)
        if fit < criterion.limit_fit:
            limits.append((criterion.label, criterion.limit_points))
        scored.append((criterion.weight * abs(fit - 0.5), fit, criterion.reason(value, fit)))

    notes = list(profile.notes)
    if weather.get("source") == "sample":
        notes.append("예보 연결 전 샘플값이라 참고용이에요.")
    if used_weight == 0:
        return ProfileResult(0, "판단 불가", [], [*notes, "날씨 자료를 가져오지 못해 판단할 수 없어요."])
    if used_weight / total_weight < MIN_COVERAGE:
        # 핵심 항목 자료가 모자라면 남은 항목만으로 그럴듯한 점수를 내지 않는다.
        return ProfileResult(0, "판단 불가", [], [*notes, f"{', '.join(missing)} 자료가 없어 판단할 수 없어요."])
    if missing:
        notes.append(f"{', '.join(missing)} 자료가 없어 나머지 항목으로 계산했어요.")

    points = round(accumulated / used_weight * 100)
    if core_fits and max(core_fits) < CORE_MIN_FIT and points > CORE_CAP_POINTS:
        points = CORE_CAP_POINTS
        notes.append("이 날씨를 정의하는 핵심 조건이 맞지 않아 등급을 낮췄어요.")
    for label, ceiling in limits:
        if points > ceiling:
            points = ceiling
            notes.append(f"{label} 조건이 맞지 않아 최고 등급은 어려워요.")
    # 등급과 같은 방향의 근거를 앞에 보여주고, 반대 방향 근거는 유의점으로 뒤에 붙인다.
    positive = points >= 55
    ranked = sorted(scored, key=lambda item: item[0], reverse=True)
    aligned = [item for item in ranked if (item[1] >= 0.5) == positive][:3]
    opposite = [item for item in ranked if (item[1] >= 0.5) != positive][: 4 - len(aligned)]
    reasons = [text for _, _, text in (*aligned, *opposite)]
    against = [text for _, fit, text in ranked if fit <= 0.3][:3]  # 판단 문장이 붙는 확실한 불리 항목만
    return ProfileResult(points=points, grade=grade_for(points), reasons=reasons, notes=notes, against=against)
