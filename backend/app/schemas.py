from datetime import date
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str


class WeatherResponse(BaseModel):
    city: str
    temperature: int
    condition: str
    humidity: int
    wind_speed: float
    cloud_cover: int | None = None
    rain_probability: int | None
    sunset: str | None
    forecast_date: str | None = None
    forecast_window: str | None = None
    source: Literal["open-meteo", "sample"]
    observed_at: str | None
    is_stale: bool = False


class PlaceResponse(BaseModel):
    id: str
    name: str
    area: str
    kind: str
    distance_km: float
    tags: list[str]
    themes: list[str]
    description: str
    emoji: str
    color: str
    latitude: float | None = None
    longitude: float | None = None
    osm_id: str | None = None
    source: str = "sample"
    west_openness: int = 0
    parking: str = "미확인"
    toilet: str = "미확인"
    car_camping: str = "미확인"
    verified: bool = False
    verified_at: date | None = None
    estimated_drive_minutes: int | None = None
    score: int | None = None
    score_reasons: list[str] = Field(default_factory=list)
    grade: str | None = None
    golden_start: str | None = None
    sunset_time: str | None = None
    afterglow_end: str | None = None
    tips: list[str] = Field(default_factory=list)
    cautions: list[str] = Field(default_factory=list)  # 선택한 날씨 프로필에 불리한 근거


class PlaceDetailResponse(PlaceResponse):
    guide_source: Literal["local-rag", "watsonx-rag"]
    guide_citations: list[str]
    best_time: str
    weather_tip: str
    checklist: list[str]
    guide: str
    visit_date: str
    selected_theme: str


class LocationResponse(BaseModel):
    id: str
    label: str
    latitude: float
    longitude: float


class RecommendationFilters(BaseModel):
    theme: Literal[
        "all", "walk", "photo", "sunset", "night", "picnic", "stargazing", "drive", "car_camping",
        "fog", "clear_sky", "rain", "snow", "sunrise", "cloudscape", "mild_walk", "moonlight", "custom",
    ] = "all"
    spec: str | None = Field(default=None, max_length=200)  # theme=custom 일 때 조건 조합(profiles.decode_spec)
    location: Literal["city-hall", "hongdae", "gangnam", "jamsil"] = "city-hall"
    radius_km: float = Field(default=15, ge=3, le=100)
    visit_date: date
    travel_time_minutes: int = Field(default=60, ge=15, le=300)


class RecommendationsResponse(BaseModel):
    weather: WeatherResponse
    theme: str
    theme_label: str
    location: str
    location_label: str
    radius_km: float
    visit_date: str
    travel_time_minutes: int
    summary: str
    recommendations: list[PlaceResponse]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    is_admin: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserResponse


class FavoriteStateResponse(BaseModel):
    saved: bool


class FeedbackRequest(BaseModel):
    place_id: str = Field(min_length=1, max_length=64)
    visit_date: date
    rating: Literal["bad", "ok", "good"]


class FeedbackResponse(BaseModel):
    place_id: str
    visit_date: date
    rating: Literal["bad", "ok", "good"]
    predicted_grade: str | None
    predicted_points: int | None
    prediction_source: Literal["snapshot", "live", "none"]
