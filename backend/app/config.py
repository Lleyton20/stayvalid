"""Runtime configuration, read once from the environment.

Security posture:
- In production (STAYVALID_ENV=production) the app refuses to start
  without a strong STAYVALID_SECRET_KEY, the demo account is off unless
  explicitly enabled, refresh cookies are Secure, and the OpenAPI docs
  are disabled. Development defaults exist only so the demo runs with
  zero setup — they must never reach a real deployment.
"""

import os
from dataclasses import dataclass, field

_DEV_SECRET = "dev-only-change-me-in-production"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _cors_origins() -> tuple[str, ...]:
    raw = os.getenv(
        "STAYVALID_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    return tuple(o.strip() for o in raw.split(",") if o.strip())


@dataclass(frozen=True)
class Settings:
    env: str = os.getenv("STAYVALID_ENV", "development").strip().lower()
    secret_key: str = os.getenv("STAYVALID_SECRET_KEY", _DEV_SECRET)
    database_url: str = os.getenv(
        "STAYVALID_DATABASE_URL", "sqlite:///./stayvalid.db"
    )
    # Demo is a development convenience. In production it stays off
    # unless someone explicitly turns it on.
    enable_demo: bool = _env_bool(
        "STAYVALID_ENABLE_DEMO",
        os.getenv("STAYVALID_ENV", "development").strip().lower()
        != "production",
    )
    cors_origins: tuple[str, ...] = field(default_factory=_cors_origins)
    # Short-lived access tokens + rotating, revocable refresh tokens.
    access_token_ttl_minutes: int = int(
        os.getenv("STAYVALID_ACCESS_TOKEN_TTL_MINUTES", "30")
    )
    refresh_token_ttl_days: int = int(
        os.getenv("STAYVALID_REFRESH_TOKEN_TTL_DAYS", "14")
    )
    # Password reset (Phase C step 6): a reset link lives for one hour
    # by default — long enough to reach an inbox and be used, short
    # enough that a stale link in an old mailbox is worthless.
    password_reset_ttl_minutes: int = int(
        os.getenv("STAYVALID_PASSWORD_RESET_TTL_MINUTES", "60")
    )
    # Public base URL of the frontend, used to build the reset link
    # emailed to the student (the token rides in the URL fragment,
    # which browsers never send to a server or write to server logs).
    app_base_url: str = os.getenv(
        "STAYVALID_APP_BASE_URL", "http://localhost:5173"
    ).rstrip("/")
    algorithm: str = "HS256"
    # Reminder delivery. Console is the local/demo default; "email"
    # sends real mail over SMTP and fails fast at worker start when
    # the SMTP settings are missing (never a fake send).
    notifier: str = os.getenv("STAYVALID_NOTIFIER", "console")
    smtp_host: str = os.getenv("STAYVALID_SMTP_HOST", "")
    smtp_port: int = int(os.getenv("STAYVALID_SMTP_PORT", "587"))
    smtp_username: str = os.getenv("STAYVALID_SMTP_USERNAME", "")
    smtp_password: str = os.getenv("STAYVALID_SMTP_PASSWORD", "")
    smtp_from: str = os.getenv("STAYVALID_SMTP_FROM", "")
    smtp_use_starttls: bool = _env_bool("STAYVALID_SMTP_STARTTLS", True)
    email_max_attempts: int = int(
        os.getenv("STAYVALID_EMAIL_MAX_ATTEMPTS", "3")
    )
    # Reminder scheduler (Phase B step 2): the standalone worker
    # process (`python -m app.worker`) wakes on this interval and runs
    # the outbox once per tick. One hour is the default: reminders are
    # date-granular, so hourly is far more often than they can change.
    scheduler_interval_seconds: int = int(
        os.getenv("STAYVALID_SCHEDULER_INTERVAL_SECONDS", "3600")
    )
    # Reminder queue (Phase B step 3): "direct" (default) delivers in
    # the scheduler process as before; "redis" routes due reminders
    # through a Redis list so delivery never stalls a tick and a slow
    # provider never delays the API; "memory" is the same contract
    # in-process, for demos and tests.
    queue: str = os.getenv("STAYVALID_QUEUE", "direct")
    redis_url: str = os.getenv("STAYVALID_REDIS_URL", "")
    # WhatsApp channel (Phase B step 5): Meta Cloud API credentials,
    # env only, never in the repo. The notifier interface exists and
    # is tested with a fake transport, but WhatsApp is not a selectable
    # reminder channel until the opt-in flow in docs/WHATSAPP.md is
    # built and the Meta account steps are completed by the owner.
    whatsapp_phone_number_id: str = os.getenv(
        "STAYVALID_WHATSAPP_PHONE_NUMBER_ID", ""
    )
    whatsapp_access_token: str = os.getenv("STAYVALID_WHATSAPP_ACCESS_TOKEN", "")
    whatsapp_max_attempts: int = int(
        os.getenv("STAYVALID_WHATSAPP_MAX_ATTEMPTS", "3")
    )

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    def validate(self) -> None:
        """Fail fast on unsafe production configuration."""
        if self.is_production:
            if self.secret_key == _DEV_SECRET or len(self.secret_key) < 32:
                raise RuntimeError(
                    "STAYVALID_SECRET_KEY must be set to a random value "
                    "of at least 32 characters in production."
                )
            if "*" in self.cors_origins:
                raise RuntimeError(
                    "STAYVALID_CORS_ORIGINS must list explicit origins "
                    "in production, never '*'."
                )


settings = Settings()
settings.validate()
