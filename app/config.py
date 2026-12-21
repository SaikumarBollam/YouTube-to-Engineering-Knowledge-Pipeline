from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "YouTube Engineering Knowledge Pipeline"
    app_env: str = "development"
    max_transcript_chars: int = 120_000
    max_playlist_videos: int = 30
    request_timeout_seconds: float = 45.0
    job_db_path: str = "data/jobs.sqlite3"
    youtube_api_key: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)


@lru_cache
def get_settings() -> Settings:
    return Settings()
