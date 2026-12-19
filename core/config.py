from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr


class Settings(BaseSettings):
    bot_token: SecretStr | None = None
    database_url: SecretStr
    encryption_key: SecretStr
    admin_id: int
    redis_url: SecretStr | None = None
    webhook_secret: SecretStr | None = None
    dashboard_api_token: SecretStr | None = None
    rate_limit_per_hour: int = Field(default=20, ge=1, le=500)
    reply_route_ttl_days: int = Field(default=7, ge=1, le=30)
    market_api_base: str | None = None
    ai_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    gemini_vision_model: str = "gemini-3.8-flash"
    gemini_image_model: str = "gemini-3.1-flash-image"
    ai_model: str = "nvidia/nemotron-3-ultra-550b-a55b"
    ai_api_base_url: str = "https://integrate.api.nvidia.com/v1"
    ai_timeout_seconds: float = Field(default=90, ge=10, le=180)
    image_api_url: str = "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b"
    image_api_key: SecretStr | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
