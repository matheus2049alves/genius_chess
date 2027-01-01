from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    chesscom_default_username: str = "Drunk_Magnus77"
    chesscom_user_agent: str = "LotusLocalTrainer/0.1 (user: Drunk_Magnus77)"
    database_path: Path = PROJECT_ROOT / "data" / "lotus.db"
    stockfish_path: str = "/usr/games/stockfish"
    stockfish_depth: int = 14
    stockfish_time_limit_sec: float = 0.15
    stockfish_threads: int = 2
    stockfish_hash_mb: int = 128
    stockfish_workers: int = 2
    stockfish_shared_engine: bool = False
    auto_analyze_on_startup: bool = True
    auto_analyze_after_sync: bool = True
    lichess_api_token: str | None = None
    lichess_explorer_enabled: bool = True
    lichess_explorer_cache_ttl_days: int = 30
    lichess_explorer_base_url: str = "https://explorer.lichess.ovh"
    cors_origins: list[str] = ["http://localhost:8080", "http://127.0.0.1:8080"]
    app_auth_username: str = "admin"
    app_auth_password: str | None = None
    frontend_dist_dir: Path | None = None

    @field_validator("app_auth_password", mode="before")
    @classmethod
    def normalize_optional_password(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        return value

    @field_validator("frontend_dist_dir", mode="before")
    @classmethod
    def resolve_optional_frontend_dist_dir(cls, value: str | Path | None) -> Path | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        path = Path(value)
        if not path.is_absolute():
            return (PROJECT_ROOT / path).resolve()
        return path

    @field_validator("database_path", mode="before")
    @classmethod
    def resolve_database_path(cls, value: str | Path) -> Path:
        path = Path(value)
        if not path.is_absolute():
            return (PROJECT_ROOT / path).resolve()
        return path


def get_settings() -> Settings:
    return Settings()
