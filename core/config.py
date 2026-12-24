from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr


class Settings(BaseSettings):
    bot_token: SecretStr | None = None
    database_url: SecretStr
    encryption_key: SecretStr
    admin_id: int
    redis_url: SecretStr | None = None
    telegram_api_base_url: str | None = None
    webhook_secret: SecretStr | None = None
    dashboard_api_token: SecretStr | None = None
    rate_limit_per_hour: int = Field(default=500, ge=1, le=500)
    market_api_base: str | None = None
    notrack_api_key: SecretStr | None = None
    nvidia_api_key: SecretStr | None = None
    ai_provider: str = "auto"
    nvidia_api_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "nvidia/llama-3.1-nemotron-ultra-253b-v1"
    nvidia_vision_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    notrack_model: str = "notrack-uncensored"
    ai_temperature: float = Field(default=0.35, ge=0, le=1.5)
    ai_max_tokens: int = Field(default=4096, ge=128, le=8192)
    urlhaus_auth_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    gemini_vision_model: str = "gemini-3.8-flash"
    gemini_image_model: str = "gemini-3.1-flash-image"
    ai_timeout_seconds: float = Field(default=90, ge=10, le=180)

    @property
    def ai_text_ready(self) -> bool:
        provider = self.ai_provider.strip().lower()
        if provider == "nvidia":
            return bool(self.nvidia_api_key)
        if provider == "notrack":
            return bool(self.notrack_api_key)
        if provider == "gemini":
            return bool(self.gemini_api_key)
        return bool(self.nvidia_api_key or self.notrack_api_key or self.gemini_api_key)

    @property
    def active_ai_provider(self) -> str:
        provider = self.ai_provider.strip().lower()
        if provider == "auto":
            if self.gemini_api_key:
                return "gemini"
            return "nvidia" if self.nvidia_api_key else "notrack"
        return provider

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
