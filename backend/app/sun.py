"""태양 고도 기반 일몰/골든아워 계산 (NOAA 알고리즘, 외부 API 불필요).

기준(관례적 정의, 한국천문연구원 값과 교차 검증 권장):
- golden_start: 태양고도 +6° 도달
- sunset: 태양고도 -0.833° (대기굴절 + 태양 반지름)
- afterglow_end: 태양고도 -6° (시민박명 끝)
"""
import math
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))


def solar_elevation(when: datetime, lat: float, lon: float) -> float:
    """aware datetime 의 태양 고도(도). 굴절 보정 없음."""
    utc = when.astimezone(timezone.utc)
    jd = utc.timestamp() / 86400.0 + 2440587.5
    jc = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360
    m = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    e = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    mr = math.radians(m)
    c = (
        math.sin(mr) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
        + math.sin(2 * mr) * (0.019993 - 0.000101 * jc)
        + math.sin(3 * mr) * 0.000289
    )
    true_long = l0 + c
    omega = 125.04 - 1934.136 * jc
    app = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    mean_obl = 23 + (26 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60) / 60
    obl = mean_obl + 0.00256 * math.cos(math.radians(omega))
    decl = math.asin(math.sin(math.radians(obl)) * math.sin(math.radians(app)))
    y = math.tan(math.radians(obl) / 2) ** 2
    l0r = math.radians(l0)
    eqtime = 4 * math.degrees(
        y * math.sin(2 * l0r)
        - 2 * e * math.sin(mr)
        + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
        - 0.5 * y * y * math.sin(4 * l0r)
        - 1.25 * e * e * math.sin(2 * mr)
    )
    minutes = utc.hour * 60 + utc.minute + utc.second / 60
    tst = (minutes + eqtime + 4 * lon) % 1440
    ha = tst / 4 - 180
    if ha < -180:
        ha += 360
    latr = math.radians(lat)
    cos_zen = math.sin(latr) * math.sin(decl) + math.cos(latr) * math.cos(decl) * math.cos(math.radians(ha))
    cos_zen = max(-1.0, min(1.0, cos_zen))
    return 90.0 - math.degrees(math.acos(cos_zen))


def _evening_crossing(day: date, lat: float, lon: float, target_deg: float) -> datetime | None:
    """당일 정오~자정 사이 태양고도가 target 아래로 내려가는 시각(KST aware)."""
    lo = datetime(day.year, day.month, day.day, 12, 0, tzinfo=KST)
    hi = lo + timedelta(hours=12) - timedelta(minutes=1)
    if solar_elevation(lo, lat, lon) < target_deg or solar_elevation(hi, lat, lon) > target_deg:
        return None
    for _ in range(40):
        mid = lo + (hi - lo) / 2
        if solar_elevation(mid, lat, lon) > target_deg:
            lo = mid
        else:
            hi = mid
    return (lo + (hi - lo) / 2).replace(microsecond=0)


def evening_sun_times(day: date, lat: float, lon: float) -> dict[str, datetime] | None:
    golden = _evening_crossing(day, lat, lon, 6.0)
    sunset = _evening_crossing(day, lat, lon, -0.833)
    end = _evening_crossing(day, lat, lon, -6.0)
    if not (golden and sunset and end):
        return None
    return {"golden_start": golden, "sunset": sunset, "afterglow_end": end}
