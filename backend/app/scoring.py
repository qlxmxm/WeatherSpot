"""노을 점수 v0 — 규칙 기반 추정. 검증되지 않은 경험칙이며 사용자 피드백으로 보정할 예정.

확률(%)이 아니라 등급 + 한 줄 근거로 보여준다 (거짓 정밀도 방지).
SKY 코드는 1 맑음, 3 구름많음, 4 흐림 만 존재 (구름조금은 2019년 맑음에 통합).
"""
from dataclasses import dataclass, field

GRADES = [(75, "매우 좋음"), (55, "좋음"), (35, "보통"), (-999, "나쁨")]


@dataclass
class WeatherInput:
    sky: int | None = None  # 1/3/4
    pty: int = 0  # 0 없음, 1 비, 2 비/눈, 3 눈, 4 소나기
    pop: int | None = None  # 강수확률 %
    reh: float | None = None  # 습도 %
    pm25_grade: int | None = None  # 1 좋음 2 보통 3 나쁨 4 매우나쁨
    pm10_grade: int | None = None
    west_openness: int = 0  # 0 미평가, 1~5 (일몰 방향 시야 개방도)


@dataclass
class ScoreResult:
    points: int
    grade: str
    reasons: list[str] = field(default_factory=list)


def grade_for(points: int) -> str:
    for threshold, name in GRADES:
        if points >= threshold:
            return name
    return "나쁨"


def sunset_score(w: WeatherInput) -> ScoreResult:
    pts = 60
    reasons: list[str] = []

    if w.pty and w.pty != 0:
        pts = min(pts, 25) - 20
        reasons.append("비/눈 예보로 노을을 보기 어려워요")

    if w.pop is not None:
        if w.pop >= 60:
            pts -= 30
            reasons.append(f"강수확률 {w.pop}%")
        elif w.pop >= 30:
            pts -= 12
            reasons.append(f"강수확률 {w.pop}%로 구름이 변할 수 있어요")

    if w.sky == 4:
        pts -= 35
        reasons.append("흐림 — 구름이 해를 가릴 가능성이 높아요")
    elif w.sky == 3:
        pts += 15
        reasons.append("구름이 적당히 있어 노을색이 풍부할 수 있어요")
    elif w.sky == 1:
        pts -= 5
        reasons.append("구름이 거의 없어 노을색은 단조로울 수 있어요")
    else:
        reasons.append("하늘 상태 정보가 없어 보수적으로 계산했어요")

    if w.reh is not None and w.reh >= 85:
        pts -= 10
        reasons.append(f"습도 {int(w.reh)}%로 대기가 뿌옇거나 안개 가능")

    if w.pm25_grade == 4:
        pts -= 25
        reasons.append("초미세먼지 매우 나쁨 — 시야가 흐려요")
    elif w.pm25_grade == 3:
        pts -= 15
        reasons.append("초미세먼지 나쁨 — 시야가 흐릴 수 있어요")
    elif w.pm25_grade == 1:
        pts += 5
        reasons.append("공기가 맑아 원경이 선명해요")

    if w.pm10_grade and w.pm10_grade >= 3:
        pts -= 5

    if w.west_openness:
        pts += (w.west_openness - 3) * 5
        if w.west_openness >= 4:
            reasons.append("일몰 방향 시야가 트인 장소예요")
        elif w.west_openness <= 2:
            reasons.append("일몰 방향 시야가 막힌 편이에요")

    pts = max(0, min(100, pts))
    return ScoreResult(points=pts, grade=grade_for(pts), reasons=reasons)
