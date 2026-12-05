"""Application configuration management using pydantic-settings.

Production safety: when ``ENVIRONMENT=production`` the settings object refuses to load
if insecure development defaults are still in place (see ``Settings.check_production_safety``).
"""

import json
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

APP_VERSION = "2.8.1"

DEFAULT_SECRET_KEY = "change-this-in-production-use-32-char-min"
DEFAULT_DB_PASSWORD = "gst_pass"
MIN_SECRET_KEY_LENGTH = 32


class InsecureConfigurationError(RuntimeError):
    """Raised when production starts with unsafe settings."""


class Settings(BaseSettings):
    """Global application settings and environment variable configuration."""

    ENVIRONMENT: Literal["development", "test", "production"] = "development"

    DATABASE_URL: str = (
        f"postgresql+asyncpg://gst_user:{DEFAULT_DB_PASSWORD}@localhost:5432/gst_reconciliation"
    )
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=5, ge=0, le=50)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=120)
    DB_POOL_RECYCLE: int = Field(default=300, ge=30, le=3600)
    DB_CONNECT_TIMEOUT: int = Field(default=15, ge=1, le=60)

    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    # bcrypt work factor (2^n rounds). Lower only for automated tests.
    BCRYPT_ROUNDS: int = 12

    # Brute-force protection for the login endpoints (per client IP + email).
    LOGIN_MAX_FAILED_ATTEMPTS: int = 10
    LOGIN_LOCKOUT_MINUTES: int = 15

    MAX_UPLOAD_SIZE_MB: int = 50
    MAX_UPLOAD_ROWS: int = Field(default=100_000, ge=100, le=1_000_000)
    MAX_XLSX_UNCOMPRESSED_MB: int = Field(default=100, ge=5, le=1024)
    MAX_XLSX_COMPRESSION_RATIO: int = Field(default=100, ge=10, le=1000)
    DB_INSERT_BATCH_SIZE: int = Field(default=1000, ge=50, le=1500)
    # Upper bound a reviewer may choose for rupee tolerance when running the matching engine.
    MAX_MATCH_TOLERANCE: Decimal = Decimal("100.00")

    # Accepts either a JSON list (["http://a","http://b"]) or a comma-separated string.
    ALLOWED_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:3000",
    ]
    # Optional regex for dynamic preview domains (e.g. Vercel preview deployments).
    ALLOWED_ORIGIN_REGEX: str | None = None
    # Reverse proxies whose X-Forwarded-For headers are trusted when determining client IP.
    TRUSTED_PROXY_IPS: Annotated[list[str], NoDecode] = [
        "127.0.0.1",
        "::1",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "fc00::/7",
    ]

    # Public "Create account" (sign-up): registers a NEW firm with the caller as its Admin.
    # Unset = on outside production, off in production; set true/false to force it.
    # Staff of an existing firm are always added by that firm's Admin (Team page).
    ALLOW_TENANT_SELF_REGISTRATION: bool | None = None
    # Sign-up attempts allowed per client IP per hour.
    SIGNUP_MAX_PER_HOUR: int = 5
    # "Forgot password" requests allowed per client IP + email per hour.
    PASSWORD_RESET_MAX_PER_HOUR: int = 5
    PASSWORD_RESET_TOKEN_MINUTES: int = 60
    EMAIL_VERIFY_TOKEN_HOURS: int = 48
    # Used or expired reset / confirmation link records are deleted by the daily retention
    # job this many days after they were used or expired.
    AUTH_TOKEN_KEEP_DAYS: int = Field(default=30, ge=1, le=3650)

    # ── Email ──
    # Public URL of the web app, used in links inside emails (reset / verify).
    # Defaults to the first ALLOWED_ORIGINS entry.
    APP_BASE_URL: str | None = None
    # brevo | resend | smtp | console | memory.
    # Unset: "brevo" when BREVO_API_KEY is set, else "resend" when RESEND_API_KEY is set,
    # else "smtp" when SMTP_HOST is set, else "console".
    # EMAIL_BACKEND is kept as a backwards-compatible alias for EMAIL_PROVIDER.
    EMAIL_PROVIDER: Literal["brevo", "resend", "smtp", "console", "memory"] | None = None
    EMAIL_BACKEND: Literal["brevo", "resend", "smtp", "console", "memory"] | None = None
    BREVO_API_KEY: str | None = None
    BREVO_API_URL: str = "https://api.brevo.com/v3/smtp/email"
    RESEND_API_KEY: str | None = None
    RESEND_API_URL: str = "https://api.resend.com/emails"
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    # starttls (port 587) | ssl (port 465) | none
    SMTP_SECURITY: Literal["starttls", "ssl", "none"] = "starttls"
    SMTP_TIMEOUT_SECONDS: int = Field(default=15, ge=1, le=120)
    EMAIL_FROM: str = "GST Reconciliation Assistant <no-reply@localhost>"

    # Optional error monitoring (Sentry). Leave unset to disable.
    SENTRY_DSN: str | None = None
    SENTRY_TRACES_SAMPLE_RATE: float = Field(default=0.0, ge=0.0, le=1.0)

    APP_NAME: str = "GST Reconciliation Assistant"
    DEBUG: bool = False
    # Swagger / ReDoc. Defaults to on outside production.
    ENABLE_API_DOCS: bool | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator(
        "APP_BASE_URL",
        "ALLOWED_ORIGIN_REGEX",
        "EMAIL_PROVIDER",
        "EMAIL_BACKEND",
        "BREVO_API_KEY",
        "RESEND_API_KEY",
        "SMTP_HOST",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("ALLOWED_ORIGINS", "TRUSTED_PROXY_IPS", mode="before")
    @classmethod
    def _parse_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                return json.loads(raw)
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def self_registration_enabled(self) -> bool:
        if self.ALLOW_TENANT_SELF_REGISTRATION is not None:
            return self.ALLOW_TENANT_SELF_REGISTRATION
        return not self.is_production

    @property
    def email_provider(self) -> str:
        explicit = self.EMAIL_PROVIDER or self.EMAIL_BACKEND
        if explicit:
            return explicit
        if self.BREVO_API_KEY:
            return "brevo"
        if self.RESEND_API_KEY:
            return "resend"
        if self.SMTP_HOST:
            return "smtp"
        return "console"

    @property
    def email_backend(self) -> str:
        return self.email_provider

    @property
    def app_base_url(self) -> str:
        base = self.APP_BASE_URL or (self.ALLOWED_ORIGINS[0] if self.ALLOWED_ORIGINS else "http://localhost:5173")
        return base.rstrip("/")

    @property
    def api_docs_enabled(self) -> bool:
        if self.ENABLE_API_DOCS is not None:
            return self.ENABLE_API_DOCS
        return not self.is_production

    def production_problems(self) -> list[str]:
        """Return a list of insecure settings that must not be used in production."""
        problems: list[str] = []
        if self.SECRET_KEY == DEFAULT_SECRET_KEY or self.SECRET_KEY.startswith("change-this"):
            problems.append("SECRET_KEY is still the placeholder value")
        if len(self.SECRET_KEY) < MIN_SECRET_KEY_LENGTH:
            problems.append(f"SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters")
        if f":{DEFAULT_DB_PASSWORD}@" in self.DATABASE_URL:
            problems.append("DATABASE_URL uses the default development password")
        db_lower = self.DATABASE_URL.strip().lower()
        if "sqlite" in db_lower or not db_lower.startswith(
            ("postgres://", "postgresql://", "postgresql+asyncpg://", "postgresql+psycopg://", "postgresql+psycopg2://")
        ):
            problems.append("DATABASE_URL must point to PostgreSQL in production")
        if self.DEBUG:
            problems.append("DEBUG must be false")
        if "*" in self.ALLOWED_ORIGINS:
            problems.append("ALLOWED_ORIGINS must not contain '*' (credentials are allowed)")
        if not self.ALLOWED_ORIGINS:
            problems.append("ALLOWED_ORIGINS must list the frontend origin(s)")
        if self.BCRYPT_ROUNDS < 12:
            problems.append("BCRYPT_ROUNDS must be at least 12")
        return problems

    @model_validator(mode="after")
    def check_production_safety(self) -> "Settings":
        if self.is_production:
            problems = self.production_problems()
            if problems:
                raise InsecureConfigurationError(
                    "Refusing to start with insecure production settings: " + "; ".join(problems)
                )
        return self


settings = Settings()
