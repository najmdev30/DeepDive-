"""DeepDive online service — configuration.

Every secret comes from the environment. Nothing sensitive ships inside the
Android app; the app only knows the public base URL.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def utcnow() -> datetime:
    """Naive UTC — stored the same way on SQLite and PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


class Settings:
    # --- storage -----------------------------------------------------------
    # Local dev + the test suite use SQLite. On Faable the disk is ephemeral,
    # so production MUST point DATABASE_URL at a network database
    # (Neon free PostgreSQL, or Turso/libSQL). See docs/DEPLOY-FAABLE-AR.md.
    database_url: str = env("DATABASE_URL", "sqlite:///./deepdive.db")
    sql_echo: bool = env("SQL_ECHO", "0") == "1"

    # --- auth --------------------------------------------------------------
    jwt_secret: str = env("JWT_SECRET", "dev-only-change-me")
    jwt_ttl_days: int = int(env("JWT_TTL_DAYS", "30"))
    admin_token: str = env("ADMIN_TOKEN", "")

    # --- game rules used by the server-side score validator ----------------
    min_duration: float = float(env("MIN_DURATION", "10"))
    max_duration: float = float(env("MAX_DURATION", "1200"))
    max_score_per_second: float = float(env("MAX_SCORE_PER_SECOND", "320"))
    max_score_abs: int = int(env("MAX_SCORE_ABS", "400000"))
    run_max_age_hours: int = int(env("RUN_MAX_AGE_HOURS", "48"))

    # --- rate limiting (per process, single instance on the free plan) -----
    rl_window_seconds: int = int(env("RL_WINDOW_SECONDS", "60"))
    rl_submit_per_minute: int = int(env("RL_SUBMIT_PER_MINUTE", "20"))
    rl_read_per_minute: int = int(env("RL_READ_PER_MINUTE", "240"))
    rl_write_per_minute: int = int(env("RL_WRITE_PER_MINUTE", "60"))

    # --- housekeeping ------------------------------------------------------
    leaderboard_size: int = int(env("LEADERBOARD_SIZE", "100"))
    cors_origins: str = env("CORS_ORIGINS", "*")

    def is_production(self) -> bool:
        return not self.database_url.startswith("sqlite")


settings = Settings()


def check_production_secrets() -> list[str]:
    """Returns a list of human readable problems (empty when all good)."""
    problems: list[str] = []
    if settings.is_production():
        if settings.jwt_secret == "dev-only-change-me" or len(settings.jwt_secret) < 24:
            problems.append("JWT_SECRET is missing or too short (need 24+ random chars)")
        if settings.database_url.startswith("sqlite"):
            problems.append("DATABASE_URL points at a local SQLite file")
        if not settings.admin_token:
            problems.append("ADMIN_TOKEN is empty — admin endpoints are disabled")
    return problems
