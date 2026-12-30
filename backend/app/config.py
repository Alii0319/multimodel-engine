"""Typed environment configuration with paths anchored to the project root."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Settings for model assets, HTTP behavior, and bounded inference."""

    model_config = SettingsConfigDict(
        env_prefix="MULTIMODEL_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        validate_default=True,
    )

    model_dir: Path = PROJECT_ROOT / "model" / "epoch_02"
    catalog_dir: Path = PROJECT_ROOT / "model" / "catalog"
    image_cache_dir: Path = PROJECT_ROOT / ".cache" / "catalog-images"
    device: str = "auto"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    max_upload_pixels: int = Field(default=40_000_000, ge=1, le=80_000_000)
    max_top_k: int = Field(default=20, ge=1, le=20)
    default_top_k: int = Field(default=5, ge=1, le=20)
    max_query_chars: int = Field(default=300, ge=1, le=300)
    inference_concurrency: int = Field(default=1, ge=1, le=16)
    inference_queue_limit: int = Field(default=2, ge=0, le=128)
    inference_wait_seconds: float = Field(default=0.05, ge=0, le=5)
    cache_lock_timeout_seconds: int = Field(default=600, ge=1, le=3600)
    log_level: str = "INFO"
    debug: bool = False
    cuda_autocast: bool = True
    database_url: str | None = None
    database_pool_min: int = Field(default=1, ge=1, le=16)
    database_pool_max: int = Field(default=5, ge=1, le=32)
    hnsw_ef_search: int = Field(default=100, ge=10, le=1000)

    @field_validator("model_dir", "catalog_dir", "image_cache_dir", mode="before")
    @classmethod
    def resolve_project_paths(cls, value: Path | str) -> Path:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path.resolve(strict=False)

    @field_validator("device")
    @classmethod
    def validate_device(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized in {"auto", "cpu", "cuda"} or re.fullmatch(r"cuda:\d+", normalized):
            return normalized
        raise ValueError("device must be auto, cpu, cuda, or cuda:<index>")

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, origins: list[str]) -> list[str]:
        cleaned: list[str] = []
        for origin in origins:
            value = origin.strip().rstrip("/")
            if not value.startswith(("http://", "https://")) or "://" not in value:
                raise ValueError("CORS origins must be absolute http or https origins")
            if "/" in value.split("://", 1)[1]:
                raise ValueError("CORS origins must not include a path")
            if value and value not in cleaned:
                cleaned.append(value)
        return cleaned

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return normalized

    @model_validator(mode="after")
    def validate_limits(self) -> Self:
        if self.default_top_k > self.max_top_k:
            raise ValueError("default_top_k cannot exceed max_top_k")
        if self.database_pool_min > self.database_pool_max:
            raise ValueError("database_pool_min cannot exceed database_pool_max")
        return self
