"""Typed configuration and the loopback bind guard (F7).

Every setting is read from an ``ACCESSLENS_``-prefixed environment variable or from
``.env``. The prefix is deliberate: ``HOST`` and ``PORT`` exist in many shells and CI
images, and an ambient value must never be able to move the bind address of a tool
that can fetch arbitrary URLs.

Secrets use ``SecretStr`` so that an accidental ``repr(settings)`` or log line cannot
leak them.
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "AccessLens AI"
APP_VERSION = "0.1.0"
API_PREFIX = "/api/v1"

#: Storage paths do not depend on the directory uvicorn is started from.
#: ``backend/`` is the backend package root; the project root holds ``.env``,
#: ``frontend/dist`` and ``backups/``.
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
ENV_FILE = PROJECT_ROOT / ".env"
DEFAULT_FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
SQLITE_PREFIX = "sqlite+aiosqlite:///"

#: Verified against the npm ``latest`` dist-tag on 2026-12-05. Pinned exactly:
#: the vendored bundle, the recorded scan metadata and the help URLs must agree.
AXE_VERSION = "4.14.1"
SCORING_VERSION = "1.0"

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


class Settings(BaseSettings):
    """Application settings, validated once at startup."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        env_prefix="ACCESSLENS_",
        extra="ignore",
        case_sensitive=False,
    )

    env: Literal["development", "test", "production"] = "development"

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    api_token: SecretStr = SecretStr("")
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    database_url: str = "sqlite+aiosqlite:///./data/accesslens.db"
    evidence_dir: Path = Path("./data/evidence")
    #: Built SPA served by FastAPI for a single-process production deployment.
    #: When the folder has no ``index.html`` the API runs alone (development).
    frontend_dist: Path = DEFAULT_FRONTEND_DIST

    scan_timeout_s: int = Field(default=90, ge=5, le=600)
    scan_max_pages: int = Field(default=3, ge=1, le=10)
    scan_concurrency: int = Field(default=2, ge=1, le=8)
    scan_queue_max: int = Field(default=20, ge=1, le=200)
    viewport_width: int = Field(default=1280, ge=320, le=3840)
    viewport_height: int = Field(default=800, ge=240, le=2160)

    ai_provider: Literal["null", "gemini"] = "null"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-2.5-flash"
    ai_timeout_s: int = Field(default=30, ge=5, le=120)
    ai_daily_call_limit: int = Field(default=200, ge=0)
    #: Hard budget for one before/after sandbox trial. It is intentionally
    #: separate from the scan budget: verification never fetches a page.
    verify_timeout_s: int = Field(default=45, ge=5, le=180)

    #: ``None`` means "decide from the environment": enabled in development,
    #: disabled everywhere else. A public deployment must opt in explicitly, and
    #: only once its network isolation has been verified.
    allow_arbitrary_url_scans: bool | None = None

    browser_enabled: bool = True
    browser_headless: bool = True
    browser_launch_timeout_ms: int = Field(default=30_000, ge=1_000, le=120_000)

    log_level: str = "INFO"

    # -- validators ---------------------------------------------------------

    @field_validator("host")
    @classmethod
    def _normalise_host(cls, value: str) -> str:
        host = value.strip().lower()
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]
        if not host:
            raise ValueError("ACCESSLENS_HOST must not be empty")
        return host

    @field_validator("log_level")
    @classmethod
    def _normalise_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be one of DEBUG, INFO, WARNING, ERROR, CRITICAL")
        return level

    @field_validator("database_url")
    @classmethod
    def _require_async_sqlite(cls, value: str) -> str:
        if not value.startswith("sqlite+aiosqlite://"):
            raise ValueError("DATABASE_URL must use sqlite+aiosqlite:// (SQLite is the only store)")
        raw = value[len(SQLITE_PREFIX) :]
        if raw and raw != ":memory:" and not Path(raw).is_absolute():
            # Relative paths are anchored to ``backend/`` so ``./data/accesslens.db``
            # means the same file whatever directory the server starts in.
            value = f"{SQLITE_PREFIX}{(BACKEND_DIR / raw).resolve().as_posix()}"
        return value

    @field_validator("evidence_dir")
    @classmethod
    def _resolve_evidence_dir(cls, value: Path) -> Path:
        path = Path(value)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @field_validator("frontend_dist")
    @classmethod
    def _resolve_frontend_dist(cls, value: Path) -> Path:
        path = Path(value)
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    @model_validator(mode="after")
    def _enforce_bind_guard(self) -> Settings:
        """F7: never expose an unauthenticated URL scanner to the network."""
        if not self.is_loopback_bind and not self.bearer_token:
            raise ValueError(
                "Refusing to bind a non-loopback address without ACCESSLENS_API_TOKEN. "
                f"HOST={self.host!r} would act as an unauthenticated URL-scanning proxy "
                "for the network. Set a token or bind 127.0.0.1."
            )
        return self

    # -- derived values -----------------------------------------------------

    @property
    def bearer_token(self) -> str:
        return self.api_token.get_secret_value().strip()

    @property
    def gemini_key(self) -> str:
        return self.gemini_api_key.get_secret_value().strip()

    @property
    def is_loopback_bind(self) -> bool:
        if self.host in LOOPBACK_HOSTS:
            return True
        try:
            return ipaddress.ip_address(self.host).is_loopback
        except ValueError:
            return False

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def arbitrary_url_scans_enabled(self) -> bool:
        """Whether ``type: url`` scans may be requested (demo scans are unaffected)."""
        if self.allow_arbitrary_url_scans is not None:
            return self.allow_arbitrary_url_scans
        return self.env == "development"

    @property
    def active_ai_provider(self) -> str:
        """The provider a call would actually reach: a keyless Gemini is not active."""
        if self.ai_provider == "gemini" and self.gemini_key:
            return "gemini"
        return "null"

    @property
    def ai_enabled(self) -> bool:
        return self.active_ai_provider != "null"

    @property
    def sqlite_path(self) -> Path | None:
        if not self.database_url.startswith(SQLITE_PREFIX):
            return None
        raw = self.database_url[len(SQLITE_PREFIX) :]
        if not raw or raw == ":memory:":
            return None
        return Path(raw)

    def ensure_directories(self) -> None:
        """Create the runtime directories SQLite and the evidence store need."""
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        database_path = self.sqlite_path
        if database_path is not None:
            database_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings. Tests construct ``Settings`` directly instead."""
    return Settings()
