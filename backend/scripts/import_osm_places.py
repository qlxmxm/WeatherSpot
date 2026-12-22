"""One-time geocoding of the current Seoul sample places via OSM Nominatim.

The app uses cached coordinates from PostgreSQL and does not query Nominatim
while users browse or request recommendations.
"""

import json
import math
from pathlib import Path
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal
from app.main import initialize_database
from app.models import Place

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
SEARCH_TERMS = {
    "seoul-forest": "서울숲, 성동구, 서울",
    "eungbong": ["응봉산 팔각정, 서울", "응봉산, 서울"],
    "seoul-ro": "서울로 7017, 중구, 서울",
    "namsan": ["남산 둘레길, 서울", "남산공원, 서울"],
    "banpo": "반포한강공원, 서초구, 서울",
    "seokchon": "석촌호수, 송파구, 서울",
}
SEOUL_LAT, SEOUL_LON = 37.5665, 126.9780


def distance_from_seoul(latitude, longitude):
    radius = 6371
    lat1, lat2 = math.radians(SEOUL_LAT), math.radians(latitude)
    delta_lat = math.radians(latitude - SEOUL_LAT)
    delta_lon = math.radians(longitude - SEOUL_LON)
    value = math.sin(delta_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    return round(radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value)), 1)


def geocode(query):
    params = {"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "kr", "addressdetails": 1}
    request = Request(
        f"{NOMINATIM_URL}?{urlencode(params)}",
        headers={
            "User-Agent": "WeatherSpot/0.1 local non-commercial development",
            "Accept": "application/json",
        },
    )
    with urlopen(request, timeout=15) as response:
        results = json.loads(response.read().decode("utf-8"))
    return results[0] if results else None


def main():
    initialize_database()
    resolved = []
    request_count = 0
    with SessionLocal() as session:
        for place_id, queries in SEARCH_TERMS.items():
            place = session.get(Place, place_id)
            if place is None:
                print(f"Skipped missing place: {place_id}")
                continue
            if place.latitude is not None and place.osm_id:
                print(f"Already cached: {place.name}")
                continue
            result = None
            for query in queries if isinstance(queries, list) else [queries]:
                if request_count:
                    time.sleep(1.1)
                request_count += 1
                result = geocode(query)
                if result:
                    break
            if not result:
                print(f"No OSM result: {place.name}")
                continue
            latitude, longitude = float(result["lat"]), float(result["lon"])
            address = result.get("address", {})
            area = address.get("suburb") or address.get("city_district") or address.get("borough") or place.area
            resolved.append((place_id, latitude, longitude, result.get("osm_type"), result.get("osm_id"), area))

        for place_id, latitude, longitude, osm_type, osm_id, area in resolved:
            place = session.get(Place, place_id)
            place.latitude = latitude
            place.longitude = longitude
            place.distance_km = distance_from_seoul(latitude, longitude)
            place.osm_id = f"{osm_type}/{osm_id}" if osm_type and osm_id else None
            place.area = area[:120]
            place.source = "openstreetmap"
        session.commit()

    print(f"Cached OSM coordinates for {len(resolved)} places in PostgreSQL.")


if __name__ == "__main__":
    main()
