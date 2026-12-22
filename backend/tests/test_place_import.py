"""노을 후보 CSV 임포트: 확인한 값만 저장되는지."""
import csv
from datetime import date
from pathlib import Path

import pytest

from app.database import Base, SessionLocal, engine
from app.models import Place
from app.place_import import DEFAULT_CSV, import_rows


def row(**kw):
    base = {"id": "test-beach", "name": "테스트해변", "area": "인천", "kind": "해변", "query": "",
            "latitude": "37.45", "longitude": "126.37", "osm_id": "", "west_openness": "0",
            "parking": "미확인", "toilet": "미확인", "car_camping": "미확인", "verified": "N",
            "verified_at": "", "source_note": "", "description": "", "tags": "노을|서해"}
    return {**base, **kw}


@pytest.fixture()
def session():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        yield s


def test_unverified_row_forces_unknown(session):
    report = import_rows([row(west_openness="5", parking="가능", toilet="가능")], session)
    place = session.get(Place, "test-beach")
    assert report.imported == ["test-beach"] and report.warnings
    assert place.west_openness == 0 and place.parking == "미확인" and place.toilet == "미확인"
    assert place.verified is False and place.source == "curated" and "sunset" in place.themes
    assert place.tags == ["노을", "서해"]


def test_verified_row_keeps_values_and_upserts(session):
    import_rows([row()], session)
    import_rows([row(west_openness="4", parking="가능", toilet="불가", car_camping="가능",
                     verified="Y", verified_at="2026-12-20", source_note="현장 방문")], session)
    place = session.get(Place, "test-beach")
    assert place.west_openness == 4 and place.parking == "가능" and place.toilet == "불가"
    assert place.verified and place.verified_at == date(2026, 12, 20)
    assert "car_camping" in place.themes
    assert session.query(Place).count() == 1


@pytest.mark.parametrize("bad", [
    {"latitude": ""},
    {"id": "Bad ID"},
    {"west_openness": "9"},
    {"parking": "있음"},
    {"verified": "Y", "verified_at": ""},
])
def test_invalid_rows_are_skipped(session, bad):
    report = import_rows([row(**bad)], session)
    assert report.imported == [] and len(report.skipped) == 1


def test_bundled_csv_is_valid_and_unverified():
    with Path(DEFAULT_CSV).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 30
    assert len({r["id"] for r in rows}) == 30
    # 현장 확인 전이므로 모두 미확인이어야 한다.
    assert all(r["verified"] == "N" and r["parking"] == "미확인" for r in rows)
