from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime config comes from env vars prefixed SAHAYAK_ (or a .env file)."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="SAHAYAK_", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    log_json: bool = False
    record_calls: bool = False
    recordings_dir: Path = Path("recordings")

    sarvam_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None
    redis_url: str = "redis://localhost:6379/0"
    database_url: str = "postgresql+asyncpg://sahayak:sahayak@localhost:5432/sahayak"
    pipeline: Literal["fakes", "sarvam"] = "fakes"
    asr_language: str = "auto"
    tts_language: str = "hi-IN"  # until the caller has said something
    tts_speaker: str | None = None  # set it to use one Bulbul v4 speaker for every language
    tts_pace: float = 1.1
    tts_temperature: float = 0.4  # lower is calmer; Sarvam's default is 0.6
    client_dir: Path = Path("client")
    max_call_seconds: int = 600
    max_live_calls: int = 0  # 0 = no limit; the public demo sets these
    calls_per_ip_hour: int = 0
    calls_per_day: int = 0


@lru_cache
def get_settings() -> Settings:
    return Settings()
