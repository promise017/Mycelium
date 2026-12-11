from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    screenshot_bucket: str | None = None
    screenshot_region: str | None = None
    screenshot_endpoint_url: str | None = None
    screenshot_local_directory: Path | None = None
    screenshot_url_ttl_seconds: int = 600

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()
