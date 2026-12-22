"""자연어 질문 해석: 테마·날짜·출발지·이동시간, 부정문, 기본값 표시, AI 답변 검증."""
from datetime import date

import pytest

from app.nl_query import parse_query

TODAY = date(2026, 12, 22)  # 화요일


@pytest.mark.parametrize("text,theme", [
    ("혼자서 안개가 자욱한 경치를 느끼고 싶어", "fog"),
    ("별이 보고 싶은 밤이야", "stargazing"),
    ("오늘 밤 별멍 하고 싶다", "stargazing"),
    ("밝게 빛나는 큰 달을 보고 싶어", "moonlight"),
    ("보름달 보러 가고 싶다", "moonlight"),
    ("다음 달에 별 보고 싶어", "stargazing"),  # '달'이 들어가도 월(月)은 달 구경이 아니다
    ("내일 비 오는 날 빗소리 들으며 쉬고 싶어", "rain"),
    ("눈 오는 곳 가고 싶어", "snow"),
    ("일출 보러 가고 싶어", "sunrise"),
    ("노을 명소 알려줘", "sunset"),
    ("맑은 하늘 보고 싶어", "clear_sky"),
    ("구름이 멋진 날 사진 찍고 싶어", "cloudscape"),
    ("기분이 우울해서 바람 쐬고 싶다", "mild_walk"),
    ("안개 없는 맑은 날 가고 싶어", "clear_sky"),  # 부정된 안개는 건너뛴다
    ("비 안 오는 날 산책하고 싶어", "mild_walk"),
    ("특별한 하루를 보내고 싶어", None),  # '특별'의 별에 반응하지 않는다
    ("눈이 아파서 쉬고 싶어", None),
    ("오늘 분위기 좋은 곳", None),
])
def test_theme_detection(text, theme):
    assert parse_query(text, TODAY).theme == theme


def test_first_matching_theme_wins_with_a_note():
    parsed = parse_query("안개 낀 새벽에 일출 보고 싶어", TODAY)
    assert parsed.theme == "fog" and any("여러 조건" in note and "일출" in note for note in parsed.notes)


@pytest.mark.parametrize("text,expected", [
    ("오늘 밤 별", date(2026, 12, 22)),
    ("내일 별", date(2026, 12, 23)),
    ("모레 별", date(2026, 12, 24)),
    ("3일 뒤 별", date(2026, 12, 25)),
    ("이번 주 토요일 별", date(2026, 12, 26)),
    ("이번 주말에 별", date(2026, 12, 26)),
    ("다음 주 금요일 일출", date(2027, 1, 1)),
    ("1월 3일에 눈", date(2027, 1, 3)),
    ("화요일에 별", date(2026, 12, 22)),  # 오늘과 같은 요일이면 오늘
])
def test_date_parsing(text, expected):
    parsed = parse_query(text, TODAY)
    assert parsed.visit_date == expected and not parsed.date_assumed


def test_far_date_is_clamped_with_a_note():
    parsed = parse_query("3월 20일 별 보고 싶어", TODAY)
    assert parsed.visit_date == date(2027, 1, 6) and any("16일" in note for note in parsed.notes)


@pytest.mark.parametrize("text,minutes", [
    ("차로 1시간", 60), ("한 시간 반 거리", 90), ("2시간 안에", 120), ("1시간 30분", 90),
    ("30분 이내", 30), ("두 시간쯤", 120), ("10분 거리", 15), ("10시간 거리", 300),
])
def test_travel_time(text, minutes):
    assert parse_query(f"별 보고 싶어 {text}", TODAY).travel_time_minutes == minutes


def test_fuzzy_distance_words():
    assert parse_query("별 보고 싶어 가까운 곳", TODAY).travel_time_minutes == 30
    assert parse_query("별 보고 싶어 멀리 가도 좋아", TODAY).travel_time_minutes == 180


@pytest.mark.parametrize("text,location", [
    ("홍대에서 출발", "hongdae"), ("강남 근처", "gangnam"), ("잠실에서", "jamsil"), ("광화문에서", "city-hall"),
])
def test_location(text, location):
    parsed = parse_query(f"별 보고 싶어 {text}", TODAY)
    assert parsed.location == location and not parsed.location_assumed


def test_defaults_are_marked_as_assumed():
    parsed = parse_query("별이 보고 싶어", TODAY)
    assert parsed.location == "city-hall" and parsed.travel_time_minutes == 90
    items = {item["field"]: item for item in parsed.understood(TODAY)}
    assert items["theme"]["assumed"] is False
    assert items["date"]["assumed"] and items["location"]["assumed"] and items["travel"]["assumed"]
    assert items["date"]["label"] == "오늘 12/22(화)" and items["travel"]["label"] == "차로 1시간 30분 이내"


def test_unverifiable_wishes_become_notes_not_scores():
    parsed = parse_query("혼자 조용히 별 보고 싶어, 주차도 되면 좋겠어", TODAY)
    assert any("혼자" in note for note in parsed.notes) and any("주차" in note for note in parsed.notes)
    assert any("자동차 기준" in note for note in parse_query("지하철로 갈 수 있는 노을 명소", TODAY).notes)
