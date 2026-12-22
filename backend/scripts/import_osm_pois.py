"""Import a one-time curated snapshot of Seoul outdoor places via Nominatim."""

import json
import math
import time
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal
from app.models import Place

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
SEOUL_LAT, SEOUL_LON = 37.5665, 126.9780
PLACES = [
    {"id": "haneul-park", "queries": ["하늘공원, 서울", "하늘공원, 마포구, 서울"], "name": "하늘공원", "area": "마포구", "kind": "공원", "tags": ["공원", "일몰", "사진"], "themes": ["walk", "sunset", "photo"], "description": "서울 서쪽의 넓은 공원과 전망을 즐길 수 있는 장소입니다. 방문 전 운영 시간과 접근 안내를 확인해 주세요.", "emoji": "🌾", "color": "peach"},
    {"id": "yeouido-hanggang", "queries": ["여의도한강공원, 서울", "여의도 한강공원, 서울"], "name": "여의도한강공원", "area": "영등포구", "kind": "한강공원", "tags": ["한강", "산책", "일몰"], "themes": ["walk", "sunset", "photo"], "description": "한강변 산책과 풍경 감상을 즐길 수 있는 공원입니다. 기상과 현장 통제 안내를 확인해 주세요.", "emoji": "🌇", "color": "blue"},
    {"id": "olympic-park", "queries": ["올림픽공원, 서울", "올림픽공원, 송파구, 서울"], "name": "올림픽공원", "area": "송파구", "kind": "공원", "tags": ["공원", "산책", "사진"], "themes": ["walk", "photo"], "description": "넓은 산책 공간과 야외 조형물을 둘러볼 수 있는 공원입니다. 운영 시간과 행사 일정을 확인해 주세요.", "emoji": "🌳", "color": "sage"},
    {"id": "seoul-botanic-park", "queries": ["서울식물원, 서울", "서울식물원, 강서구, 서울"], "name": "서울식물원", "area": "강서구", "kind": "식물원", "tags": ["정원", "산책", "사진"], "themes": ["walk", "photo"], "description": "정원과 식물 전시를 둘러볼 수 있는 장소입니다. 실내 시설은 운영 시간과 이용 안내를 확인해 주세요.", "emoji": "🌿", "color": "sage"},
    {"id": "bukseoul-dreamforest", "queries": ["북서울꿈의숲, 서울", "북서울 꿈의숲, 서울"], "name": "북서울꿈의숲", "area": "강북구", "kind": "공원", "tags": ["공원", "산책", "전망"], "themes": ["walk", "sunset", "photo"], "description": "산책로와 전망 공간을 둘러볼 수 있는 도심 공원입니다. 현장 운영 및 출입 안내를 확인해 주세요.", "emoji": "🌲", "color": "sage"},
    {"id": "gyeongui-line-forest", "queries": ["경의선숲길, 서울", "경의선 숲길, 마포구, 서울"], "name": "경의선숲길", "area": "마포구", "kind": "도심 산책로", "tags": ["산책", "도심", "사진"], "themes": ["walk", "photo"], "description": "도심을 지나는 산책 공간입니다. 보행자 통행과 주변 주민을 배려해 이용해 주세요.", "emoji": "🌿", "color": "blue"},
    {"id": "childrens-grand-park", "queries": ["서울어린이대공원, 서울", "어린이대공원, 광진구, 서울"], "name": "서울어린이대공원", "area": "광진구", "kind": "공원", "tags": ["공원", "산책", "가족"], "themes": ["walk", "photo"], "description": "산책과 야외 활동을 즐길 수 있는 공원입니다. 시설별 운영 시간과 이용 수칙을 확인해 주세요.", "emoji": "🌼", "color": "peach"},
    {"id": "naksan-park", "queries": ["낙산공원, 서울", "낙산공원, 종로구, 서울"], "name": "낙산공원", "area": "종로구", "kind": "전망 공원", "tags": ["전망", "일몰", "야경"], "themes": ["walk", "sunset", "night", "photo"], "description": "성곽길과 도심 전망을 둘러볼 수 있는 공원입니다. 야간에는 지정된 길을 이용하고 귀가 교통편을 확인해 주세요.", "emoji": "🌃", "color": "peach"},
]


def distance_from_seoul(latitude: float, longitude: float) -> float:
    earth_radius = 6371
    lat1, lat2 = math.radians(SEOUL_LAT), math.radians(latitude)
    delta_lat = math.radians(latitude - SEOUL_LAT)
    delta_lon = math.radians(longitude - SEOUL_LON)
    value = math.sin(delta_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    return round(earth_radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value)), 1)


def geocode(query: str) -> dict | None:
    params = {"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "kr", "addressdetails": 1}
    request = Request(
        f"{NOMINATIM_URL}?{urlencode(params)}",
        headers={"User-Agent": "WeatherSpot/0.1 local non-commercial development", "Accept": "application/json"},
    )
    with urlopen(request, timeout=15) as response:
        results = json.loads(response.read().decode("utf-8"))
    return results[0] if results else None


def main():
    inserted = 0
    request_count = 0
    with SessionLocal() as session:
        for definition in PLACES:
            if session.get(Place, definition["id"]):
                print(f"Already cached: {definition['name']}")
                continue

            result = None
            for query in definition["queries"]:
                if request_count:
                    time.sleep(1.1)
                request_count += 1
                result = geocode(query)
                if result:
                    break
            if not result:
                print(f"No Nominatim result: {definition['name']}")
                continue

            latitude, longitude = float(result["lat"]), float(result["lon"])
            address = result.get("address", {})
            place = Place(
                id=definition["id"],
                name=definition["name"],
                area=(address.get("suburb") or address.get("city_district") or definition["area"])[:120],
                kind=definition["kind"],
                distance_km=distance_from_seoul(latitude, longitude),
                tags=definition["tags"],
                themes=definition["themes"],
                description=definition["description"],
                emoji=definition["emoji"],
                color=definition["color"],
                latitude=latitude,
                longitude=longitude,
                osm_id=f"{result.get('osm_type')}/{result.get('osm_id')}",
                source="openstreetmap",
            )
            session.add(place)
            inserted += 1
            print(f"Cached {definition['name']} ({place.osm_id})")
        session.commit()

    print(f"Cached {inserted} additional OSM places in PostgreSQL.")


if __name__ == "__main__":
    main()
