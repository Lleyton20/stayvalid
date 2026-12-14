import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    secret_key: str = os.getenv(
        "STAYVALID_SECRET_KEY", "dev-only-change-me-in-production"
    )
    database_url: str = os.getenv(
        "STAYVALID_DATABASE_URL", "sqlite:///./stayvalid.db"
    )
    enable_demo: bool = (
        os.getenv("STAYVALID_ENABLE_DEMO", "true").lower() == "true"
    )
    token_ttl_hours: int = 24 * 7
    algorithm: str = "HS256"


settings = Settings()
