from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr


class Settings(BaseSettings):
    bot_token: SecretStr | None = None
    database_url: SecretStr
    encryption_key: SecretStr
    admin_id: int
    admin_email: str | None = None
    redis_url: SecretStr | None = None
    webhook_secret: SecretStr | None = None
    dashboard_api_token: SecretStr | None = None
    rate_limit_per_hour: int = Field(default=20, ge=1, le=500)
    staging_mode: bool = False
    reply_route_ttl_days: int = Field(default=7, ge=1, le=30)
    market_api_base: str | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
