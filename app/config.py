from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = Field(
        default="mysql+pymysql://root:password@127.0.0.1:3306/api_notification?charset=utf8mb4"
    )
    worker_enabled: bool = True
    worker_interval_seconds: int = 3
    http_timeout_seconds: float = 5
    max_claim_batch_size: int = 20

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    return Settings()
