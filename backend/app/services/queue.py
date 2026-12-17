"""Redis-backed reminder queue (Phase B step 3).

Until now the scheduler delivered reminders itself, in-process: a
slow SMTP provider stalled the tick, and the tick stalled everything
behind it. This module splits the work the way backend postings
expect — the scheduler only *enqueues* the IDs of due reminders, and
delivery happens by *claiming* IDs from the queue:

- **Dedupe on enqueue.** A Redis set remembers which reminder IDs are
  already queued, so an hourly scheduler tick that finds the same due
  row again never queues it twice.
- **Claim / ack.** Claiming atomically moves an ID from the pending
  list to a processing list (``BRPOPLPUSH``). ``ack`` removes it after
  the row is marked sent. A worker that crashes mid-delivery leaves
  the ID in processing; :meth:`RedisReminderQueue.recover` moves
  those IDs back to pending on the next start, so nothing is lost.
- **At-least-once, made safe by the outbox.** Delivery can therefore
  happen more than once for the same ID — but the queue worker checks
  the outbox row first and only sends rows still ``due``, marking each
  ``sent`` only after the notifier accepts it. A redelivered ID for an
  already-sent row is acked and skipped, never re-sent.

Only reminder IDs travel through the queue — never an email address,
a document, or any other student data. ``InMemoryReminderQueue``
implements the same contract for local runs and tests; the Redis
implementation is exercised against a fake client implementing the
same list/set commands, and a live Redis send is verified separately
when a server is available (see README limitations).
"""

import logging
from datetime import date
from typing import Callable, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Reminder, ReminderChannel, ReminderStatus, User
from .notifier import Notifier
from .reminders import deliver_reminder, refresh_due

logger = logging.getLogger("stayvalid.queue")

PENDING_KEY = "stayvalid:reminders:pending"
PROCESSING_KEY = "stayvalid:reminders:processing"
QUEUED_KEY = "stayvalid:reminders:queued"


class ReminderQueue(Protocol):
    def enqueue(self, reminder_id: int) -> bool:
        """Queue an ID; True only when it was not already queued."""
        ...

    def claim(self, timeout_seconds: int = 0) -> int | None:
        """Atomically move the next ID to processing and return it."""
        ...

    def ack(self, reminder_id: int) -> None:
        """Delivery finished (sent or permanently skipped): forget it."""
        ...

    def release(self, reminder_id: int) -> None:
        """Delivery failed: drop the claim so it can be re-enqueued."""
        ...

    def recover(self) -> int:
        """Return crashed workers' claimed IDs to pending."""
        ...

    def depth(self) -> int:
        ...


class InMemoryReminderQueue:
    """The queue contract in plain lists/sets — local runs and tests."""

    def __init__(self) -> None:
        self._pending: list[int] = []
        self._processing: list[int] = []
        self._queued: set[int] = set()

    def enqueue(self, reminder_id: int) -> bool:
        if reminder_id in self._queued:
            return False
        self._queued.add(reminder_id)
        self._pending.append(reminder_id)
        return True

    def claim(self, timeout_seconds: int = 0) -> int | None:
        if not self._pending:
            return None
        reminder_id = self._pending.pop(0)
        self._processing.append(reminder_id)
        return reminder_id

    def ack(self, reminder_id: int) -> None:
        if reminder_id in self._processing:
            self._processing.remove(reminder_id)
        self._queued.discard(reminder_id)

    def release(self, reminder_id: int) -> None:
        if reminder_id in self._processing:
            self._processing.remove(reminder_id)
        self._queued.discard(reminder_id)

    def recover(self) -> int:
        recovered = len(self._processing)
        self._pending = self._processing + self._pending
        self._processing = []
        return recovered

    def depth(self) -> int:
        return len(self._pending)


class RedisReminderQueue:
    """The queue contract over a Redis list + set.

    ``client`` is any object with the redis-py list/set commands used
    here (``sadd``, ``lpush``, ``brpoplpush``, ``lrem``, ``srem``,
    ``rpoplpush``, ``llen``) — the real ``redis.Redis`` in production,
    a fake in tests. Values are stored as strings and parsed back to
    ints; a malformed value is dropped on claim rather than crashing
    the worker.
    """

    def __init__(self, client) -> None:
        self._client = client

    def enqueue(self, reminder_id: int) -> bool:
        if not self._client.sadd(QUEUED_KEY, reminder_id):
            return False
        self._client.lpush(PENDING_KEY, reminder_id)
        return True

    def claim(self, timeout_seconds: int = 0) -> int | None:
        raw = self._client.brpoplpush(
            PENDING_KEY, PROCESSING_KEY, timeout=timeout_seconds
        )
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            logger.warning("dropping malformed queue value %r", raw)
            self._client.lrem(PROCESSING_KEY, 1, raw)
            return None

    def ack(self, reminder_id: int) -> None:
        self._client.lrem(PROCESSING_KEY, 1, reminder_id)
        self._client.srem(QUEUED_KEY, reminder_id)

    def release(self, reminder_id: int) -> None:
        self._client.lrem(PROCESSING_KEY, 1, reminder_id)
        self._client.srem(QUEUED_KEY, reminder_id)

    def recover(self) -> int:
        recovered = 0
        while self._client.rpoplpush(PROCESSING_KEY, PENDING_KEY) is not None:
            recovered += 1
        return recovered

    def depth(self) -> int:
        return int(self._client.llen(PENDING_KEY))


def enqueue_due(
    db: Session,
    queue: ReminderQueue,
    today: date,
    user_id: int | None = None,
) -> int:
    """Queue every due reminder's ID; returns how many were newly queued."""
    refresh_due(db, today, user_id=user_id)
    query = (
        select(Reminder)
        .where(Reminder.status == ReminderStatus.due.value)
        .order_by(Reminder.remind_on)
    )
    if user_id is not None:
        query = query.where(Reminder.user_id == user_id)
    queued = 0
    for row in db.scalars(query).all():
        owner = db.get(User, row.user_id)
        if owner is not None and owner.reminder_channel != ReminderChannel.email.value:
            # In-app only: never queued for email delivery; the row
            # stays due and visible in the student's dashboard.
            continue
        if queue.enqueue(row.id):
            queued += 1
    db.commit()
    return queued


def drain_queue(
    db: Session,
    queue: ReminderQueue,
    notifier: Notifier,
    today_for: Callable[[User], date],
    *,
    max_messages: int | None = None,
) -> int:
    """Deliver queued reminders until the queue is empty; returns sent.

    Crash-claimed IDs are recovered first. Each claimed ID is checked
    against its outbox row: only a still-``due`` row is delivered (a
    redelivery of an already-sent row is acked and skipped). Success
    acks; a delivery failure releases the claim — the row stays due
    and a later tick re-enqueues it.
    """
    queue.recover()
    sent = 0
    handled = 0
    while max_messages is None or handled < max_messages:
        reminder_id = queue.claim()
        if reminder_id is None:
            break
        handled += 1
        row = db.get(Reminder, reminder_id)
        if row is None or row.status != ReminderStatus.due.value:
            queue.ack(reminder_id)  # gone or already sent: never re-send
            continue
        owner = db.get(User, row.user_id)
        if owner is None:
            queue.ack(reminder_id)
            continue
        if owner.reminder_channel != ReminderChannel.email.value:
            # Queued before the student switched to in-app only: ack
            # (forget the claim) without sending; the row stays due.
            queue.ack(reminder_id)
            continue
        if deliver_reminder(db, row, today_for(owner), notifier):
            db.commit()
            queue.ack(reminder_id)
            sent += 1
        else:
            db.commit()  # persist a possible cancellation
            queue.release(reminder_id)
    return sent


def get_queue(settings=None) -> ReminderQueue | None:
    """Build the queue selected by configuration.

    ``STAYVALID_QUEUE=direct`` (default) returns None — the scheduler
    delivers in-process exactly as before. ``memory`` gives the
    in-process queue (demos/tests). ``redis`` builds a real
    ``redis.Redis`` from ``STAYVALID_REDIS_URL`` and fails fast when
    the URL is missing or the redis package is unavailable — it never
    silently falls back to pretending reminders were queued.
    """
    if settings is None:
        from ..config import settings as settings  # local import: cycle-safe

    kind = (settings.queue or "direct").strip().lower()
    if kind == "direct":
        return None
    if kind == "memory":
        return InMemoryReminderQueue()
    if kind == "redis":
        if not settings.redis_url:
            raise RuntimeError(
                "STAYVALID_QUEUE=redis requires STAYVALID_REDIS_URL to be set."
            )
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError(
                "STAYVALID_QUEUE=redis requires the 'redis' package "
                "(see requirements.txt)."
            ) from exc
        return RedisReminderQueue(
            redis.Redis.from_url(settings.redis_url, decode_responses=True)
        )
    raise RuntimeError(f"Unknown STAYVALID_QUEUE value: {kind!r}")
