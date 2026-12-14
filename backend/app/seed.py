"""Seed the demo account: python -m app.seed"""

from .database import SessionLocal, init_db
from .services.demo import DEMO_EMAIL, DEMO_PASSWORD, ensure_demo_user


def main() -> None:
    init_db()
    with SessionLocal() as db:
        ensure_demo_user(db)
    print(f"Demo account ready: {DEMO_EMAIL} / {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
