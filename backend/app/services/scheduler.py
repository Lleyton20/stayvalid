"""Reminder scheduler — the outbox worker on a clock (Phase B step 2).

Until now the outbox worker only ran when someone called
``POST /reminders/process``. This module is what runs it in
production: a standalone worker process (``python -m app.worker``)
wakes on an interval and, on every tick, sends the reminders that are
due *in each student's own timezone*.

Design rules:

- **Per-user local date.** "Today" is computed per user from their
  stored IANA timezone (``users.timezone``, default ``UTC``), never
  from the server's clock. A reminder flips due on the student's local
  date, so a student in Chicago is not nudged a day early because the
  server runs on UTC, and a student in Auckland is not nudged late.
- **Idempotent across restarts.** The scheduler holds no state of its
  own — due-ness and sent-ness live in the outbox rows. Killing and
  restarting the worker mid-day re-runs the same tick and sends
  nothing twice, because :func:`process_due_reminders` only ever
  touches ``due`` rows and marks each ``sent`` only after delivery.
- **One bad tick never kills the worker.** An exception during a tick
  is logged (counts only, never a recipient) and the loop waits for
  the next interval instead of exiting.
"""

import logging
import time
from datetime import date, datetime, timezone
from typing import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import User
from .notifier import Notifier, get_notifier
from .reminders import process_due_reminders

logger = logging.getLogger("stayvalid.scheduler")


def local_now(now_utc: datetime, tz_name: str | None) -> datetime:
    """Instant ``now_utc`` expressed in ``tz_name``.

    An unknown or missing timezone falls back to UTC — a bad stored
    value must never crash the worker or silently shift a reminder.
    (Writes are validated against IANA names, so this is defence in
    depth for rows created before validation existed.)
    """
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    try:
        zone = ZoneInfo(tz_name or "UTC")
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        logger.warning("unknown timezone %r; falling back to UTC", tz_name)
        zone = ZoneInfo("UTC")
    return now_utc.astimezone(zone)


def local_today(now_utc: datetime, tz_name: str | None) -> date:
    """The calendar date in ``tz_name`` at instant ``now_utc``."""
    return local_now(now_utc, tz_name).date()


def _hhmm(value: str) -> int:
    """Minutes since midnight for a validated "HH:MM" string."""
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def in_quiet_hours(
    moment: datetime, quiet_start: str | None, quiet_end: str | None
) -> bool:
    """True when ``moment``'s local time is inside the quiet window.

    The window is [start, end) in the student's own timezone. A
    window whose start is after its end wraps midnight (22:00–07:00
    is the normal case: quiet overnight). No pair — or an equal pair,
    which the settings API rejects — means no quiet hours.
    """
    if not quiet_start or not quiet_end or quiet_start == quiet_end:
        return False
    start, end = _hhmm(quiet_start), _hhmm(quiet_end)
    now_minutes = moment.hour * 60 + moment.minute
    if start < end:
        return start <= now_minutes < end
    return now_minutes >= start or now_minutes < end


def run_once(
    db: Session,
    *,
    notifier: Notifier | None = None,
    now_utc: datetime | None = None,
    queue=None,
) -> dict:
    """Run one scheduler tick: send every reminder due today, per user.

    Each user is processed with their own local date. With a ``queue``
    (Phase B step 3) the tick only enqueues due reminder IDs per user
    and then drains the queue — delivery is claimed from the queue,
    never done inline while scanning users. Returns counts only —
    ``{"sent": int, "users": int}`` — safe to log.
    """
    notifier = notifier or get_notifier()
    now = now_utc or datetime.now(timezone.utc)
    users = db.scalars(select(User)).all()
    # Quiet hours (Phase B step 4): a student inside their quiet
    # window is skipped entirely this tick — nothing is enqueued or
    # sent; their reminders stay due and go out on the first tick
    # after the window ends. Counts only are logged, never a user.
    active_users = []
    for user in users:
        if in_quiet_hours(
            local_now(now, user.timezone), user.quiet_start, user.quiet_end
        ):
            logger.info("scheduler tick: one user deferred by quiet hours")
            continue
        active_users.append(user)
    if queue is not None:
        from .queue import drain_queue, enqueue_due

        for user in active_users:
            enqueue_due(
                db, queue, local_today(now, user.timezone), user_id=user.id
            )
        sent = drain_queue(
            db,
            queue,
            notifier,
            today_for=lambda owner: local_today(now, owner.timezone),
        )
        return {"sent": sent, "users": len(users)}
    sent = 0
    for user in active_users:
        today = local_today(now, user.timezone)
        sent += process_due_reminders(
            db, today, notifier=notifier, user_id=user.id
        )
    return {"sent": sent, "users": len(users)}


def run_scheduler(
    session_factory: Callable[[], Session],
    *,
    interval_seconds: int = 3600,
    notifier: Notifier | None = None,
    max_ticks: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
    now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    queue=None,
) -> int:
    """Loop :func:`run_once` on an interval; returns total sent.

    A fresh session is opened per tick and always closed, so a
    restart (or a crashed tick) can never leak a half-committed
    session into the next tick. ``max_ticks`` exists for tests and
    one-shot cron-style runs; ``None`` loops forever.
    """
    if interval_seconds < 1:
        raise ValueError("interval_seconds must be at least 1")
    total_sent = 0
    ticks = 0
    while max_ticks is None or ticks < max_ticks:
        ticks += 1
        db = session_factory()
        try:
            result = run_once(db, notifier=notifier, now_utc=now_fn(), queue=queue)
            total_sent += result["sent"]
            logger.info(
                "scheduler tick %d: sent %d reminder(s) across %d user(s)",
                ticks,
                result["sent"],
                result["users"],
            )
        except Exception:
            logger.exception("scheduler tick %d failed; will retry next tick", ticks)
        finally:
            db.close()
        if max_ticks is None or ticks < max_ticks:
            sleep(interval_seconds)
    return total_sent
