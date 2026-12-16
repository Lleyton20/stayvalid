"""Redis-backed reminder queue (Phase B step 3).

Two levels: the queue contract itself — dedupe, claim/ack, release,
crash recovery — against both the in-memory queue and the Redis
implementation driven by a fake client with the same list/set
semantics; and the end-to-end path, where due outbox rows are
enqueued, drained exactly once, and a failed delivery is released
back for a later tick instead of being lost or marked sent.
"""

from datetime import date, datetime, timezone

import pytest

from app.database import SessionLocal
from app.models import Document, Reminder, User
from app.services.queue import (
    InMemoryReminderQueue,
    RedisReminderQueue,
    drain_queue,
    enqueue_due,
    get_queue,
)
from app.services.scheduler import run_once


class FakeRedis:
    """The slice of redis-py the queue uses, with real semantics."""

    def __init__(self):
        self.lists = {}
        self.sets = {}

    def sadd(self, key, value):
        members = self.sets.setdefault(key, set())
        before = len(members)
        members.add(str(value))
        return len(members) - before

    def srem(self, key, value):
        members = self.sets.setdefault(key, set())
        if str(value) in members:
            members.remove(str(value))
            return 1
        return 0

    def lpush(self, key, value):
        lst = self.lists.setdefault(key, [])
        lst.insert(0, str(value))
        return len(lst)

    def rpoplpush(self, source, dest):
        src = self.lists.setdefault(source, [])
        if not src:
            return None
        value = src.pop()
        self.lists.setdefault(dest, []).insert(0, value)
        return value

    def brpoplpush(self, source, dest, timeout=0):
        return self.rpoplpush(source, dest)

    def lrem(self, key, count, value):
        lst = self.lists.setdefault(key, [])
        removed = 0
        kept = []
        for item in lst:
            if item == str(value) and removed < count:
                removed += 1
            else:
                kept.append(item)
        self.lists[key] = kept
        return removed

    def llen(self, key):
        return len(self.lists.get(key, []))


def both_queues():
    return [InMemoryReminderQueue(), RedisReminderQueue(FakeRedis())]


def test_enqueue_dedupes_and_claim_ack_cycle():
    for queue in both_queues():
        assert queue.enqueue(7) is True
        assert queue.enqueue(7) is False  # already queued: no duplicate
        assert queue.depth() == 1
        assert queue.claim() == 7
        assert queue.depth() == 0
        assert queue.claim() is None  # claimed, not pending
        queue.ack(7)
        assert queue.enqueue(7) is True  # acked IDs can queue again
        queue.ack(queue.claim())


def test_release_allows_reenqueue_after_failure():
    for queue in both_queues():
        queue.enqueue(3)
        assert queue.claim() == 3
        queue.release(3)
        assert queue.enqueue(3) is True
        assert queue.claim() == 3
        queue.ack(3)


def test_recover_returns_crashed_claims_to_pending():
    for queue in both_queues():
        queue.enqueue(1)
        queue.enqueue(2)
        assert queue.claim() is not None  # worker "crashes" before ack
        assert queue.recover() == 1
        assert queue.depth() == 2  # the claim is pending again
        # Recovered IDs stay deduped while they wait.
        assert queue.enqueue(1) is False
        assert queue.enqueue(2) is False


def test_redis_queue_drops_malformed_values():
    fake = FakeRedis()
    queue = RedisReminderQueue(fake)
    fake.lpush("stayvalid:reminders:pending", "not-an-int")
    assert queue.claim() is None
    assert queue.depth() == 0


class RecordingNotifier:
    def __init__(self, fail_first=False):
        self.subjects = []
        self._fail_first = fail_first

    def notify(self, *, to_email, subject, body):
        if self._fail_first:
            self._fail_first = False
            raise RuntimeError("provider down")
        self.subjects.append(subject)


@pytest.fixture()
def db_session(client):
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _seed_due(db, email="queue@example.edu"):
    user = User(
        email=email,
        display_name="Queue Test",
        hashed_password="not-a-real-hash",
        timezone="UTC",
    )
    db.add(user)
    db.flush()
    doc = Document(
        user_id=user.id,
        type="passport",
        label="Passport",
        expiry_date=date(2027, 4, 15),
    )
    db.add(doc)
    db.flush()
    reminder = Reminder(
        user_id=user.id,
        document_id=doc.id,
        offset_days=90,
        remind_on=date(2027, 1, 15),
        status="due",
    )
    db.add(reminder)
    db.commit()
    return user, reminder


def test_enqueue_and_drain_sends_exactly_once(db_session):
    user, reminder = _seed_due(db_session)
    queue = InMemoryReminderQueue()
    notifier = RecordingNotifier()
    today = date(2027, 1, 15)

    assert enqueue_due(db_session, queue, today, user_id=user.id) == 1
    # A second tick before draining queues nothing new.
    assert enqueue_due(db_session, queue, today, user_id=user.id) == 0

    sent = drain_queue(db_session, queue, notifier, today_for=lambda _u: today)
    assert sent == 1
    assert len(notifier.subjects) == 1
    db_session.refresh(reminder)
    assert reminder.status == "sent"

    # Redelivery of the same ID (at-least-once) is acked, not re-sent.
    queue.enqueue(reminder.id)
    assert drain_queue(db_session, queue, notifier, today_for=lambda _u: today) == 0
    assert len(notifier.subjects) == 1


def test_failed_delivery_is_released_and_retried_next_tick(db_session):
    user, reminder = _seed_due(db_session)
    queue = InMemoryReminderQueue()
    notifier = RecordingNotifier(fail_first=True)
    today = date(2027, 1, 15)

    enqueue_due(db_session, queue, today, user_id=user.id)
    assert drain_queue(db_session, queue, notifier, today_for=lambda _u: today) == 0
    db_session.refresh(reminder)
    assert reminder.status == "due"  # never marked sent
    assert queue.depth() == 0  # claim released, not stuck in processing

    # Next tick re-enqueues the still-due row and delivery succeeds.
    assert enqueue_due(db_session, queue, today, user_id=user.id) == 1
    assert drain_queue(db_session, queue, notifier, today_for=lambda _u: today) == 1
    assert len(notifier.subjects) == 1


def test_scheduler_tick_can_run_through_the_queue(db_session):
    _seed_due(db_session)
    queue = RedisReminderQueue(FakeRedis())
    notifier = RecordingNotifier()
    now = datetime(2027, 1, 15, 12, 0, tzinfo=timezone.utc)
    result = run_once(db_session, notifier=notifier, now_utc=now, queue=queue)
    assert result == {"sent": 1, "users": 1}
    # And a repeat tick through the queue sends nothing twice.
    result = run_once(db_session, notifier=notifier, now_utc=now, queue=queue)
    assert result["sent"] == 0
    assert len(notifier.subjects) == 1


def test_get_queue_factory():
    class FakeSettings:
        queue = "direct"
        redis_url = ""

    assert get_queue(FakeSettings()) is None

    FakeSettings.queue = "memory"
    assert isinstance(get_queue(FakeSettings()), InMemoryReminderQueue)

    FakeSettings.queue = "redis"  # missing URL fails fast, no fallback
    with pytest.raises(RuntimeError):
        get_queue(FakeSettings())

    FakeSettings.queue = "carrier-pigeon"
    with pytest.raises(RuntimeError):
        get_queue(FakeSettings())
