from __future__ import annotations
import os
from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "InfraScan API"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # Database: defaults to local SQLite for zero-config dev/tests; set PostgreSQL/PostGIS URL in .env or Docker.
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'storage' / 'infrascan.db').as_posix()}"

    # Security / JWT
    SECRET_KEY: str = "infrascan-dev-secret-change-in-production-32chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://localhost:8080"

    # Storage
    STORAGE_DIR: str = str(BASE_DIR / "storage")
    MODEL_WEIGHTS_DIR: str = str(BASE_DIR / "weights")
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024

    # Optional S3 / MinIO config (documented for cloud deployment)
    STORAGE_BACKEND: str = "local"  # local | s3
    S3_BUCKET: str = ""
    S3_ENDPOINT_URL: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.DATABASE_URL.startswith("postgresql")

    def ensure_dirs(self) -> None:
        root = Path(self.STORAGE_DIR)
        for sub in ("uploads", "preprocessed", "masks", "overlays", "heatmaps", "comparisons", "reports"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        Path(self.MODEL_WEIGHTS_DIR).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
