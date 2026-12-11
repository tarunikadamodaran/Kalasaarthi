"""Typed application settings loaded from environment variables."""

import secrets
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration parsed from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "KalaSaarthi"
    app_env: Literal["development", "test", "production"] = "development"
    app_base_url: str = "http://localhost:8000"
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:8000"]
    )
    log_level: str = "INFO"
    cookie_secure: bool = False

    # PostgreSQL
    database_url: str = (
        "postgresql+asyncpg://kalasaarthi:kalasaarthi_dev_pass@localhost:5432/kalasaarthi"
    )

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Auth & Security
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    csrf_secret_key: str = ""
    firebase_scrypt_signer_key: str = ""
    firebase_scrypt_salt_separator: str = ""
    firebase_scrypt_rounds: int = 8
    firebase_scrypt_mem_cost: int = 14

    # SMS / OTP
    sms_provider: Literal["console", "twilio", "msg91"] = "console"
    otp_ttl_seconds: int = 300
    auth_max_failed_attempts: int = 5
    auth_lockout_seconds: int = 900

    # Object Storage (S3 / MinIO / R2)
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_endpoint_url: str = "http://localhost:9000"
    s3_bucket_name: str = "kalasaarthi-media"
    s3_region: str = "us-east-1"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    voice_clip_retention_days: int = 30

    # AI Pipeline
    ai_provider: Literal["gemini", "mock"] = "mock"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    whisper_model_size: str = "base"
    whisper_compute_type: str = "int8"
    ai_daily_quota_per_seller: int = 30
    ai_request_timeout_seconds: int = 30
    embedding_onnx_model_path: str = ""

    # Payments
    razorpay_mode: Literal["test", "live"] = "test"
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    # Observability
    otel_exporter_otlp_endpoint: str = ""

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _parse_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        if self.app_env == "production":
            if len(self.jwt_secret_key) < 32:
                raise ValueError("JWT_SECRET_KEY must be at least 32 characters in production")
            if len(self.csrf_secret_key) < 32:
                raise ValueError("CSRF_SECRET_KEY must be at least 32 characters in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
        else:
            if not self.jwt_secret_key:
                self.jwt_secret_key = secrets.token_urlsafe(32)
            if not self.csrf_secret_key:
                self.csrf_secret_key = secrets.token_urlsafe(32)
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
