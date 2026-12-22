"""CSV의 빈 좌표를 OSM Nominatim으로 채운다 (1초에 1건, 이미 좌표가 있으면 건너뜀).

사용: python scripts/geocode_candidates.py [data/sunset_candidates.csv]
좌표는 검색 결과일 뿐이므로 지도에서 위치를 한 번 확인한 뒤 임포트하는 것을 권장한다.
"""
import csv
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
DEFAULT_CSV = Path(__file__).resolve().parents[1] / "data" / "sunset_candidates.csv"
# 수도권 범위를 벗어난 엉뚱한 결과는 버린다.
BOUNDS = {"lat": (36.8, 38.0), "lon": (126.0, 127.9)}


def geocode(query: str):
    params = {"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "kr",
              "viewbox": "126.0,38.0,127.9,36.8", "bounded": 1}
    request = Request(f"{NOMINATIM_URL}?{urlencode(params)}", headers={
        "User-Agent": "WeatherSpot/0.2 local non-commercial development",
        "Accept": "application/json",
    })
    with urlopen(request, timeout=15) as response:
        results = json.loads(response.read().decode("utf-8"))
    return results[0] if results else None


def main(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fields = reader.fieldnames
        rows = list(reader)

    missing = []
    first = True
    for row in rows:
        if row["latitude"] and row["longitude"]:
            continue
        if not first:
            time.sleep(1.1)
        first = False
        try:
            result = geocode(row["query"] or row["name"])
        except OSError as error:
            print(f"실패 {row['id']}: {error}")
            missing.append(row["id"])
            continue
        if not result:
            print(f"결과 없음 {row['id']} ({row['query']})")
            missing.append(row["id"])
            continue
        lat, lon = float(result["lat"]), float(result["lon"])
        if not (BOUNDS["lat"][0] <= lat <= BOUNDS["lat"][1] and BOUNDS["lon"][0] <= lon <= BOUNDS["lon"][1]):
            print(f"범위 밖 {row['id']}: {lat}, {lon}")
            missing.append(row["id"])
            continue
        row["latitude"], row["longitude"] = f"{lat:.6f}", f"{lon:.6f}"
        row["osm_id"] = f"{result.get('osm_type')}/{result.get('osm_id')}"
        print(f"좌표 {row['id']}: {row['latitude']}, {row['longitude']} ({result.get('display_name', '')[:60]})")

    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"완료: 좌표 없음 {len(missing)}곳 {missing}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CSV)
