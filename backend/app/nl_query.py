"""자연어 질문 해석 — 규칙 기반(무료·결정적).

'오늘 밤 별 보고 싶어, 시청에서 차로 1시간' 같은 문장에서 테마·날짜·출발지·이동시간을 뽑는다.
말씀이 없는 항목은 기본값을 쓰되 '기본값'이라고 표시해서 사용자가 이해한 내용을 확인·수정할 수 있게 한다.
규칙으로 테마를 못 찾을 때만 호출하는 쪽(routes_chat)이 AI(watsonx)를 보조로 쓴다.
확인되지 않은 장소 속성(조용함·혼자·주차 등)은 점수에 넣지 않고 notes 로 솔직하게 알린다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from .profiles import PROFILES, CustomSpec, build_custom_profile

WEEKDAYS = "월화수목금토일"
MAX_FORECAST_DAYS = 15
DEFAULT_TRAVEL_MINUTES = 90
NEAR_MINUTES = 30
FAR_MINUTES = 180
MIN_TRAVEL, MAX_TRAVEL = 15, 300

THEME_LABELS = {"sunset": "노을", **{key: profile.label for key, profile in PROFILES.items()}, "custom": "내 취향 조건"}

# 먼저 나온 항목이 우선한다(여러 조건이 한 문장에 있을 때). 구체적인 현상일수록 앞에 둔다.
THEME_RULES: list[tuple[str, re.Pattern]] = [
    ("fog", re.compile(r"안개|물안개|운해|운무|자욱")),
    ("moonlight", re.compile(r"보름달|슈퍼문|달빛|달맞이|(?:큰|밝은|둥근|예쁜|커다란)\s*달|달\s*(?:보|구경|사진|뜨|이\s*(?:밝|크|예쁘))")),
    ("stargazing", re.compile(
        r"별멍|별빛|별\s*(?:보|구경|관측|사진|이|을|를)|(?:^|\s)별(?:\s|$)|은하|별똥|유성|별자리|밤하늘|천체")),
    ("snow", re.compile(r"눈\s*(?:오|온|내리|내려|쌓|구경|풍경)|눈이\s*(?:오|온|내|쌓)|함박눈|폭설|설경|첫눈|눈꽃")),
    ("rain", re.compile(r"비\s*(?:오|온|내리|내려|올)|비가\s*(?:오|온|내|올)|빗소리|빗속|빗방울|우중|장마")),
    ("sunrise", re.compile(r"일출|해돋이|해\s*뜨|해뜨|떠오르는\s*해|새벽\s*해")),
    ("sunset", re.compile(r"노을|일몰|석양|해\s*지|해질|저녁놀|황혼|골든\s*아워")),
    ("clear_sky", re.compile(r"맑은\s*(?:하늘|날)|쾌청|파란\s*하늘|청명|하늘이\s*맑|화창|날씨\s*좋|구름\s*없")),
    ("cloudscape", re.compile(r"구름\s*(?:구경|사진)|뭉게구름|양떼구름|구름이\s*(?:예쁜|멋진|많|좋)|구름\s*멋")),
    ("mild_walk", re.compile(r"산책|포근|선선|걷기|걷고|바람\s*쐬|바람쐬")),
]
NEGATION_TAIL = re.compile(r"\s*(?:지\s*(?:않|말)|없|말고|싫)")

LOCATION_RULES: list[tuple[str, re.Pattern]] = [
    ("city-hall", re.compile(r"시청|광화문|종로|명동|서울역|중구")),
    ("hongdae", re.compile(r"홍대|마포|신촌|합정|연남|망원|상암")),
    ("gangnam", re.compile(r"강남|서초|역삼|삼성|선릉|양재|논현")),
    ("jamsil", re.compile(r"잠실|송파|석촌|강동|천호")),
]
LOCATION_LABELS = {"city-hall": "시청", "hongdae": "홍대입구", "gangnam": "강남역", "jamsil": "잠실역"}
DEFAULT_LOCATION = "city-hall"

HOUR_WORDS = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}
HOURS_RE = re.compile(r"(\d+(?:\.\d+)?|한|두|세|네|다섯)\s*시간\s*(반)?")
MINUTES_RE = re.compile(r"(\d+)\s*분(?!위)")

MOOD_RE = re.compile(r"혼자|혼자서|조용|한적|사람\s*(?:적|없|붐비지)|고즈넉|여유")
FACILITY_RE = re.compile(r"주차|화장실|차박|캠핑|편의점")
TRANSPORT_RE = re.compile(r"대중교통|지하철|버스|도보|걸어서|자전거|택시|기차")


@dataclass
class ParsedQuery:
    theme: str | None = None
    theme_source: str | None = None  # "keyword" | "ai"
    custom_spec: CustomSpec | None = None  # theme == "custom" 일 때의 조건 조합
    location: str = DEFAULT_LOCATION
    location_assumed: bool = True
    visit_date: date | None = None
    date_assumed: bool = True
    date_hint: str = ""  # 날짜를 바꿨을 때 칩에 붙일 설명(예: 지난 시간대라 내일로)
    travel_time_minutes: int = DEFAULT_TRAVEL_MINUTES
    travel_assumed: bool = True
    notes: list[str] = field(default_factory=list)

    def understood(self, today: date) -> list[dict]:
        """사용자에게 '이렇게 이해했어요'로 보여줄 항목."""
        items = []
        if self.theme == "custom" and self.custom_spec:
            built = build_custom_profile(self.custom_spec)
            how = "AI가 해석했어요" if self.theme_source == "ai" else ""
            items.append({"field": "theme", "label": built.profile.label, "assumed": False, "hint": how})
            for item in built.items:  # 조건 하나씩 보여주고, 빼면 어떻게 되는지(spec_without)를 함께 준다
                rest = CustomSpec(
                    tuple(w for w in self.custom_spec.wants if w[0] != item["quality"] or item["avoid"]),
                    tuple(a for a in self.custom_spec.avoids if a != item["quality"] or not item["avoid"]),
                    self.custom_spec.time,
                )
                items.append({"field": "quality", "label": ("피함: " if item["avoid"] else "") + item["label"], "assumed": False,
                              "hint": f"가중치 {item['weight']:g}", "spec_without": rest.encode() if (rest.wants or rest.avoids) else ""})
            items.append({"field": "window", "label": built.profile.window_name, "assumed": False, "hint": f"{built.profile.window[0]:02d}:00–{built.profile.window[1]:02d}:00"})
        elif self.theme:
            how = "AI가 해석했어요" if self.theme_source == "ai" else ""
            items.append({"field": "theme", "label": THEME_LABELS[self.theme], "assumed": False, "hint": how})
        items.append({"field": "date", "label": date_label(self.visit_date, today, with_date=True), "assumed": self.date_assumed, "hint": self.date_hint or ("기본값" if self.date_assumed else "")})
        items.append({"field": "location", "label": f"{LOCATION_LABELS[self.location]} 출발", "assumed": self.location_assumed, "hint": "기본값" if self.location_assumed else ""})
        items.append({"field": "travel", "label": f"차로 {format_minutes(self.travel_time_minutes)} 이내", "assumed": self.travel_assumed, "hint": "기본값" if self.travel_assumed else ""})
        return items


def format_minutes(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours}시간 {rest}분"
    return f"{hours}시간" if hours else f"{rest}분"


def date_label(day: date, today: date, with_date: bool = False) -> str:
    offset = (day - today).days
    short = f"{day.month}/{day.day}({WEEKDAYS[day.weekday()]})"
    word = {0: "오늘", 1: "내일", 2: "모레"}.get(offset)
    if word:
        return f"{word} {short}" if with_date else word
    return short


def _not_negated(text: str, match: re.Match) -> bool:
    return not NEGATION_TAIL.match(text[match.end(): match.end() + 6])


def find_themes(text: str) -> list[str]:
    found = []
    for key, pattern in THEME_RULES:
        for match in pattern.finditer(text):
            if _not_negated(text, match):
                found.append(key)
                break
    return found


def parse_date(text: str, today: date) -> date | None:
    if match := re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", text):
        try:
            day = date(today.year, int(match[1]), int(match[2]))
        except ValueError:
            return None
        return day if day >= today else date(today.year + 1, day.month, day.day)
    if match := re.search(r"(\d{1,2})\s*일\s*(?:뒤|후)", text):
        return today + timedelta(days=int(match[1]))
    for word, offset in (("글피", 3), ("모레", 2)):
        if word in text:
            return today + timedelta(days=offset)
    if "내일" in text or re.search(r"(?<![가-힣])낼(?![가-힣])", text):
        return today + timedelta(days=1)
    if re.search(r"오늘|지금|금일|tonight", text):
        return today
    if match := re.search(r"(다음\s*주|담\s*주)?\s*([월화수목금토일])\s*요일", text):
        index = WEEKDAYS.index(match[2])
        if match[1]:
            return today + timedelta(days=7 - today.weekday() + index)
        return today + timedelta(days=(index - today.weekday()) % 7)
    if "주말" in text:
        return today + timedelta(days=(5 - today.weekday()) % 7 if today.weekday() != 6 else 0)
    return None


def parse_travel_minutes(text: str) -> tuple[int | None, bool]:
    """(분, 값이 범위를 벗어나 조정됐는지)."""
    minutes = None
    if match := HOURS_RE.search(text):
        number = HOUR_WORDS.get(match[1]) or float(match[1])
        minutes = round(number * 60) + (30 if match[2] else 0)
        if rest := MINUTES_RE.search(text, match.end()):
            minutes += int(rest[1])
    elif match := MINUTES_RE.search(text):
        minutes = int(match[1])
    if minutes is None:
        return None, False
    clamped = max(MIN_TRAVEL, min(MAX_TRAVEL, minutes))
    return clamped, clamped != minutes


def parse_query(message: str, today: date) -> ParsedQuery:
    text = message.strip()
    parsed = ParsedQuery()

    themes = find_themes(text)
    if themes:
        parsed.theme, parsed.theme_source = themes[0], "keyword"
        if len(themes) > 1:
            others = "·".join(THEME_LABELS[key] for key in themes[1:])
            parsed.notes.append(f"여러 조건이 함께 나와서 '{THEME_LABELS[themes[0]]}' 쪽을 먼저 찾았어요. 다른 조건({others})은 따로 말씀해 주시면 찾아볼게요.")

    for key, pattern in LOCATION_RULES:
        if pattern.search(text):
            parsed.location, parsed.location_assumed = key, False
            break

    day = parse_date(text, today)
    parsed.visit_date, parsed.date_assumed = (day, False) if day else (today, True)
    latest = today + timedelta(days=MAX_FORECAST_DAYS)
    if parsed.visit_date > latest:
        parsed.visit_date = latest
        parsed.notes.append(f"날짜별 예보는 오늘부터 16일까지만 볼 수 있어서 {date_label(latest, today)}로 맞췄어요.")

    minutes, clamped = parse_travel_minutes(text)
    if minutes is not None:
        parsed.travel_time_minutes, parsed.travel_assumed = minutes, False
        if clamped:
            parsed.notes.append(f"이동시간은 {MIN_TRAVEL}분~{MAX_TRAVEL // 60}시간 사이로 맞췄어요.")
    elif re.search(r"근처|가까운|가까이|동네", text):
        parsed.travel_time_minutes, parsed.travel_assumed = NEAR_MINUTES, False
    elif re.search(r"멀리|멀어도|먼\s*곳", text):
        parsed.travel_time_minutes, parsed.travel_assumed = FAR_MINUTES, False

    if TRANSPORT_RE.search(text):
        parsed.notes.append("이동시간은 자동차 기준으로만 추정해요. 대중교통·도보 기준은 아직 지원하지 않아요.")
    if MOOD_RE.search(text):
        parsed.notes.append("'혼자·조용한 분위기'는 장소별로 확인된 정보가 없어서 날씨 조건만 반영했어요.")
    if FACILITY_RE.search(text):
        parsed.notes.append("주차·화장실·차박 가능 여부는 직접 확인한 장소만 안내해요. 상세 화면에서 '미확인' 항목을 확인해 주세요.")
    return parsed
