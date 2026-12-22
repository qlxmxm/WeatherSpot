"""노을 후보 CSV → places 테이블 (id 기준 upsert).

원칙: 장소 속성은 직접 확인한 값만. verified=Y 가 아닌 행은 시야/주차/화장실/차박을
강제로 0/"미확인"으로 저장한다(값을 적어 두었어도 무시하고 경고만 출력).

실행: python -m app.place_import [CSV 경로]
"""
import csv
import json
import math
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .database import SessionLocal
from .models import ATTRIBUTE_VALUES, UNKNOWN, Place

DEFAULT_CSV = Path(__file__).resolve().parents[1] / "data" / "sunset_candidates.csv"
SEOUL_PLACES = Path(__file__).resolve().parents[1] / "data" / "seoul_places.json"
CITY_HALL = (37.5665, 126.9780)
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
ATTRIBUTES = ("parking", "toilet", "car_camping")


@dataclass
class ImportReport:
    imported: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def distance_from_city_hall(lat: float, lon: float) -> float:
    lat1, lat2 = math.radians(CITY_HALL[0]), math.radians(lat)
    dlat, dlon = math.radians(lat - CITY_HALL[0]), math.radians(lon - CITY_HALL[1])
    value = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return round(6371 * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value)), 1)


def parse_row(row: dict, report: ImportReport) -> dict | None:
    place_id = (row.get("id") or "").strip()
    name = (row.get("name") or "").strip()
    if not ID_PATTERN.match(place_id) or not name:
        report.skipped.append(f"{place_id or '?'}: id(영문 소문자·숫자·-) 또는 이름이 올바르지 않음")
        return None
    try:
        lat, lon = float(row["latitude"]), float(row["longitude"])
    except (KeyError, TypeError, ValueError):
        report.skipped.append(f"{place_id}: 좌표 없음 (scripts/geocode_candidates.py 로 채우기)")
        return None

    verified = (row.get("verified") or "").strip().upper() in {"Y", "YES", "TRUE", "1"}
    verified_at = None
    if verified:
        try:
            verified_at = date.fromisoformat((row.get("verified_at") or "").strip())
        except ValueError:
            report.skipped.append(f"{place_id}: verified=Y 인데 verified_at(YYYY-MM-DD)이 없음")
            return None

    try:
        west = int((row.get("west_openness") or "0").strip())
    except ValueError:
        west = -1
    if not 0 <= west <= 5:
        report.skipped.append(f"{place_id}: west_openness 는 0~5")
        return None

    attributes = {}
    for key in ATTRIBUTES:
        value = (row.get(key) or UNKNOWN).strip() or UNKNOWN
        if value not in ATTRIBUTE_VALUES:
            report.skipped.append(f"{place_id}: {key} 는 {'/'.join(ATTRIBUTE_VALUES)} 중 하나")
            return None
        attributes[key] = value

    if not verified:
        if west or any(value != UNKNOWN for value in attributes.values()):
            report.warnings.append(f"{place_id}: 미확인 행이라 시야·주차·화장실·차박 값을 무시했어요")
        west = 0
        attributes = {key: UNKNOWN for key in ATTRIBUTES}

    tags = [tag.strip() for tag in (row.get("tags") or "").split("|") if tag.strip()]
    themes = ["sunset", "photo"]
    if attributes["car_camping"] == "가능":
        themes.append("car_camping")
    return {
        "id": place_id,
        "name": name[:120],
        "area": (row.get("area") or "").strip()[:120] or "수도권",
        "kind": (row.get("kind") or "").strip()[:80] or "노을 명소",
        "distance_km": distance_from_city_hall(lat, lon),
        "tags": tags,
        "themes": themes,
        "description": ((row.get("description") or "").strip() or "노을 후보지")[:500],
        "emoji": "🌅",
        "color": "peach",
        "latitude": lat,
        "longitude": lon,
        "osm_id": (row.get("osm_id") or "").strip() or None,
        "source": "curated",
        "west_openness": west,
        **attributes,
        "verified": verified,
        "verified_at": verified_at,
        "source_note": (row.get("source_note") or "").strip()[:300] or None,
    }


def import_rows(rows: list[dict], session) -> ImportReport:
    report = ImportReport()
    for row in rows:
        values = parse_row(row, report)
        if values is None:
            continue
        place = session.get(Place, values["id"])
        if place is None:
            session.add(Place(**values))
        else:
            for key, value in values.items():
                setattr(place, key, value)
        report.imported.append(values["id"])
    session.commit()
    return report


def import_csv(path: Path = DEFAULT_CSV) -> ImportReport:
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    with SessionLocal() as session:
        return import_rows(rows, session)


SEOUL_FIELDS = {
    "id", "name", "area", "kind", "distance_km", "tags", "themes", "description", "emoji", "color", "latitude", "longitude",
    "osm_id", "source", "west_openness", "parking", "toilet", "car_camping", "verified", "verified_at", "source_note",
}


def parse_seoul_place(item: dict, report: ImportReport) -> dict | None:
    """서울 도심 공원 목록(seoul_places.json) 한 건을 검사한다. 미확인 속성은 항상 '미확인'으로 저장한다."""
    place_id = str(item.get("id") or "")
    if not ID_PATTERN.match(place_id) or not str(item.get("name") or "").strip():
        report.skipped.append(f"{place_id or '?'}: id 또는 이름이 올바르지 않음")
        return None
    try:
        lat, lon = float(item["latitude"]), float(item["longitude"])
    except (KeyError, TypeError, ValueError):
        report.skipped.append(f"{place_id}: 좌표 없음")
        return None
    values = {key: item[key] for key in SEOUL_FIELDS if key in item}
    values.update(latitude=lat, longitude=lon, source="openstreetmap")
    for key in ATTRIBUTES:
        if values.get(key) not in ATTRIBUTE_VALUES:
            values[key] = UNKNOWN
    if not values.get("verified"):  # 직접 확인한 값만 쓴다
        values.update(verified=False, verified_at=None, west_openness=0, parking=UNKNOWN, toilet=UNKNOWN, car_camping=UNKNOWN)
    elif values.get("verified_at"):
        values["verified_at"] = date.fromisoformat(str(values["verified_at"]))
    return values


def import_seoul_places(path: Path = SEOUL_PLACES) -> ImportReport:
    """서울 도심 공원 목록을 넣는다. 이미 있는 장소는 건드리지 않는다(직접 확인해 고친 값을 덮어쓰지 않으려고)."""
    report = ImportReport()
    if not path.exists():
        return report
    items = json.loads(path.read_text(encoding="utf-8"))
    with SessionLocal() as session:
        for item in items:
            values = parse_seoul_place(item, report)
            if values is None:
                continue
            if session.get(Place, values["id"]) is None:
                session.add(Place(**values))
                report.imported.append(values["id"])
        session.commit()
    return report


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT_CSV
    if not path.exists():
        print(f"CSV 없음: {path} (건너뜀)")
        return 0
    report = import_csv(path)
    print(f"노을 장소 임포트: {len(report.imported)}곳 반영, {len(report.skipped)}곳 건너뜀")
    seoul = import_seoul_places()
    print(f"서울 도심 공원: {len(seoul.imported)}곳 새로 추가(이미 있는 곳은 유지), {len(seoul.skipped)}곳 건너뜀")
    report.skipped += seoul.skipped
    for line in report.skipped + report.warnings:
        print(f"  - {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
