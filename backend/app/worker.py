"""Standalone reminder worker: ``python -m app.worker``.

Runs the scheduler loop (Phase B step 2) as its own process, separate
from the web API, so a slow email provider never delays a request and
the API can restart without touching reminder delivery. The notifier
is built from the environment first and fails fast when email is
selected without SMTP settings — the worker never starts up
pretending it can send.

One-shot mode for cron-style hosting: set
``STAYVALID_SCHEDULER_MAX_TICKS=1`` to run a single tick and exit.
"""

import logging
import os

from .config import settings
from .database import SessionLocal, init_db
from .services.notifier import get_notifier
from .services.queue import get_queue
from .services.scheduler import run_scheduler


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    init_db()
    notifier = get_notifier(settings)  # fail fast on bad SMTP config
    queue = get_queue(settings)  # None = direct delivery (the default)
    max_ticks_raw = os.getenv("STAYVALID_SCHEDULER_MAX_TICKS", "")
    max_ticks = int(max_ticks_raw) if max_ticks_raw.strip() else None
    logging.getLogger("stayvalid.worker").info(
        "reminder worker starting (interval %ds, max_ticks %s)",
        settings.scheduler_interval_seconds,
        max_ticks,
    )
    run_scheduler(
        SessionLocal,
        interval_seconds=settings.scheduler_interval_seconds,
        notifier=notifier,
        max_ticks=max_ticks,
        queue=queue,
    )


if __name__ == "__main__":
    main()
