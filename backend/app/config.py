from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    groq_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"
    llm_enabled: bool = True

    database_url: str = "sqlite:///./var/centsure.db"
    upload_dir: str = "./var/uploads"
    max_upload_mb: int = 5

    embedding_model: str = "BAAI/bge-small-en-v1.5"

    app_secret: str = "change-me"
    public_demo: bool = False
    allowed_origins: str = "http://localhost:5173"

    log_level: str = "INFO"
    rules_path: str = "rules/in/ty2026_27.yaml"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def rules_file(self) -> Path:
        return Path(self.rules_path)


@lru_cache
def get_settings() -> Settings:
    return Settings()
