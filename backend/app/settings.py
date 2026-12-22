from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_minutes: int = Field(default=60, ge=5, le=1440)
    watsonx_enabled: bool = Field(default=False, validation_alias="WATSONX_ENABLED")
    watsonx_api_key: str | None = Field(default=None, validation_alias="WATSONX_API_KEY")
    watsonx_project_id: str | None = Field(default=None, validation_alias="WATSONX_PROJECT_ID")
    watsonx_url: str | None = Field(default=None, validation_alias="WATSONX_URL")
    watsonx_model_id: str | None = Field(default=None, validation_alias="WATSONX_MODEL_ID")
    # 무료 한도 보호: 하루 watsonx 호출 상한. 넘으면 로컬 RAG 로 자동 전환.
    watsonx_daily_limit: int = Field(default=10, ge=0, le=10000, validation_alias="WATSONX_DAILY_LIMIT")
    # 문장 이해(NL) 제공자: 기본 watsonx. 한도가 모자라면 NL_PROVIDER=gemini 로 바꾸거나, NL_AUTO_FALLBACK=true 로 한도 초과·실패 때만
    # gemini 로 넘길 수 있다. 자동 폴백은 사용자 문장이 Google 로 나가므로 기본 꺼짐이다. 키는 .env 에만 둔다.
    nl_provider: Literal["watsonx", "gemini"] = Field(default="watsonx", validation_alias="NL_PROVIDER")
    nl_auto_fallback: bool = Field(default=False, validation_alias="NL_AUTO_FALLBACK")
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    gemini_model: str | None = Field(default=None, validation_alias="GEMINI_MODEL")
    gemini_daily_limit: int = Field(default=50, ge=0, le=10000, validation_alias="GEMINI_DAILY_LIMIT")
    # 백그라운드 날씨 수집(오전·오후·일몰 2시간 전). 테스트에서는 끈다.
    collector_enabled: bool = Field(default=True, validation_alias="COLLECTOR_ENABLED")
    # 관리자 통계 API 를 볼 수 있는 이메일(쉼표 구분).
    admin_emails: str = Field(default="", validation_alias="ADMIN_EMAILS")
    # 운영 설정: 운영 서버에서는 ENABLE_DOCS=false 로 /docs 를 숨긴다.
    enable_docs: bool = Field(default=True, validation_alias="ENABLE_DOCS")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(default="INFO", validation_alias="LOG_LEVEL")
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173", validation_alias="CORS_ORIGINS")

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def admin_email_set(self) -> set[str]:
        return {email.strip().lower() for email in self.admin_emails.split(",") if email.strip()}

    @property
    def watsonx_configured(self) -> bool:
        return bool(self.watsonx_enabled and self.watsonx_api_key and self.watsonx_project_id
                    and self.watsonx_url and self.watsonx_model_id)

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_model)


settings = Settings()
