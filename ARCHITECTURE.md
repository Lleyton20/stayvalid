# StayValid Architecture

StayValid helps international students never miss a document expiry date
that could put their visa status at risk. It stores **dates, not
documents** — document types and expiry dates only, never passport
numbers, SEVIS IDs, or photos.

This document is the 10-minute tour: how the system is shaped, why, how
to add a feature without breaking the shape, and exactly what changes as
it grows from one student to a whole university. Security specifics and
the threat model live in [SECURITY.md](SECURITY.md); product phases live
in [ROADMAP.md](ROADMAP.md).

## System at a glance

```mermaid
flowchart LR
    subgraph Browser["Browser — React + Vite + TypeScript"]
        UI["Dashboard / forms / guidance"]
        MEM["Access token<br/>(memory only, 30 min)"]
        UI --- MEM
    end

    subgraph API["FastAPI backend (stateless)"]
        MW["Security headers + CORS"]
        ROUTERS["routers/<br/>HTTP only: parse, authorize, respond"]
        SERVICES["services/<br/>business logic, pure where possible"]
        MW --> ROUTERS --> SERVICES
    end

    DB[("Database<br/>SQLite today, Postgres at scale<br/>types + dates only")]
    WORKER["Reminder worker<br/>(scheduled job, outbox pattern)"]
    NOTIFY["Notifier interface<br/>console today, email/WhatsApp later"]

    UI -->|"REST + Bearer access token"| MW
    UI -.->|"httpOnly refresh cookie<br/>(rotating, /auth only)"| ROUTERS
    SERVICES --> DB
    WORKER -->|"claim due rows"| DB
    WORKER --> NOTIFY
```

Three ideas explain almost everything:

1. **The privacy boundary is the schema.** Identifier columns do not
   exist, the API rejects unknown fields, and free text rejects
   document-number-shaped input. Tests fail CI if that ever changes.
2. **Date math is deterministic code.** Statuses, reminder schedules,
   and (later) agent answers about dates are computed by pure functions.
   An LLM may explain a result; it never computes a deadline.
3. **Side effects go through an outbox.** Reminders are database rows
   with states (`pending → due → sent`), delivered by a worker that
   marks `sent` only after the notifier returns. Nothing fakes a send.

## Module map

Backend (`backend/app/`):

| Module | Responsibility | May depend on |
|---|---|---|
| `main.py` | App wiring: middleware, routers, health | config, routers |
| `config.py` | Environment settings; fails fast on unsafe production config | — |
| `database.py` | Engine/session, table creation, lightweight migrations | config |
| `models.py` | Tables: `users`, `documents`, `reminders`, `refresh_tokens` | database |
| `schemas.py` | Request/response validation, incl. privacy rules | models (enums), services.reminders (offsets) |
| `security.py` | Argon2 password hashing, access-JWT mint/verify, refresh-token hashing | config |
| `ratelimit.py` | In-process sliding-window limiter for auth endpoints | — |
| `deps.py` | `current_user` dependency (Bearer token → user) | database, models, security |
| `routers/` | HTTP layer only: parse, authorize ownership, call services, shape responses | deps, schemas, services, models |
| `services/status.py` | Pure date math: status, days remaining, month clamping | — |
| `services/reminders.py` | Schedule generation, outbox regeneration, worker | models, notifier |
| `services/sessions.py` | Refresh-token issue/rotate/revoke, logout-everywhere | config, models, security |
| `services/ical.py` | RFC 5545 export with escaping/injection defenses | models, reminders |
| `services/guidance.py` | Generic renewal guidance content + disclaimer | — |
| `services/agent_tools.py` | Typed agent tools + specs; deterministic math, untrusted-argument validation, confirmation-gated writes | models, status, reminders, guidance |
| `services/notifier.py` | One-method delivery interface + implementations | — |
| `services/demo.py` | Demo account seed (sample dates, refreshed daily) | models, security, reminders |

Frontend (`frontend/src/`): `lib/api.ts` is the only module that talks
to the backend (session handling lives there too); `components/` render
and collect input; `App.tsx` composes. No component fetches directly.

### Dependency rules (the part that keeps it buildable)

- **Routers → services → models.** Routers never contain business logic
  beyond ownership checks; services never import routers or FastAPI
  request objects; pure services (`status.py`) import nothing from the
  app at all.
- **Ownership is checked in one place per resource** (`_owned()` in
  `routers/documents.py`, `user_id` filters everywhere else). A resource
  that isn't yours returns 404, not 403 — existence isn't leaked.
- **Validation lives in `schemas.py`.** If a field shouldn't exist, it
  isn't in the schema, and `extra="forbid"` makes clients unable to
  smuggle it in.
- **New delivery channels implement `Notifier`.** Scheduling logic
  never learns what email or WhatsApp is.

## Data model

```mermaid
erDiagram
    USERS ||--o{ DOCUMENTS : tracks
    USERS ||--o{ REMINDERS : receives
    USERS ||--o{ REFRESH_TOKENS : sessions
    DOCUMENTS ||--o{ REMINDERS : generates
    USERS {
        int id PK
        string email UK
        string display_name
        string hashed_password "Argon2"
        string reminder_offsets "e.g. 90,60,30,14,7,1"
        int token_version "revokes access JWTs"
    }
    DOCUMENTS {
        int id PK
        int user_id FK
        string type "passport, f1_visa, i20_program_end, ..."
        string label
        date expiry_date
        date issue_date "nullable"
        text notes "digit-run checked"
    }
    REMINDERS {
        int id PK
        int user_id FK
        int document_id FK
        int offset_days
        date remind_on
        string status "pending|due|sent|cancelled"
        datetime sent_at
    }
    REFRESH_TOKENS {
        int id PK
        int user_id FK
        string token_hash UK "SHA-256 only"
        string family_id "rotation lineage"
        datetime expires_at
        datetime revoked_at
    }
```

Note what is absent: no document numbers, no SEVIS IDs, no images, no
free-form "metadata" blob. That absence is the security design.

## Request lifecycle

`POST /documents` as the representative write:

1. CORS + security-headers middleware run.
2. `current_user` verifies the Bearer JWT (pinned algorithm, expiry,
   `typ=access`, `token_version` match) and loads the user.
3. Pydantic validates the body: known fields only, sane years, issue
   before expiry, no document numbers in label/notes, no control chars.
4. Router checks the per-user document cap, inserts the document, and
   regenerates its reminder outbox rows from the owner's offsets —
   one transaction, so a document never exists without its reminders.
5. Response is shaped by `DocumentOut` (status computed by the pure
   status engine at read time, never stored — it can't go stale).

## Auth flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant D as Database
    B->>A: POST /auth/login (rate-limited)
    A->>D: verify Argon2 hash (dummy verify if no such user)
    A-->>B: access JWT (30 min, memory only)<br/>+ httpOnly refresh cookie (14 days, /auth path)
    Note over B,A: API calls carry the Bearer access token
    B->>A: POST /auth/refresh (cookie + X-StayValid-Client header)
    A->>D: hash lookup; revoke presented token; issue successor (same family)
    A-->>B: new access JWT + rotated refresh cookie
    B->>A: POST /auth/logout
    A->>D: revoke token family
```

Why this shape: a stolen access token is useful for at most 30 minutes
and never touches `localStorage`; the refresh token is invisible to
JavaScript, single-use, and its reuse (theft signal) revokes the whole
family. `POST /auth/logout-all` bumps `token_version`, instantly
invalidating every outstanding access token. Cookie-authenticated
endpoints require a custom header (forces CORS preflight, blocking
cross-site CSRF) on top of `SameSite=Lax`; cookies are `Secure` in
production. Passwords are Argon2-hashed; login timing is equalized so
responses don't reveal whether an email is registered.

## Reminder flow

Document write → `regenerate_reminders` replaces pending/due rows from
the owner's offsets (sent rows are history, kept). A scheduled worker
calls `process_due_reminders`: flip due rows, notify, mark `sent` with
a timestamp — idempotent, so restarts and double-runs never double-send.
The HTTP `POST /reminders/process` endpoint is scoped to the caller's
own reminders only; the global worker runs as a job, never via a user
request.

## The privacy boundary

Enforced at four layers, each independently tested
(`backend/tests/test_privacy.py`, `test_security.py`):

1. **Schema** — identifier columns don't exist.
2. **API** — unknown fields rejected with 422; a client cannot send
   `passport_number` even by accident.
3. **Free text** — label/notes/display-name reject 7+ digit runs after
   separator stripping (`123-456-789`, `123.456.789`, `(123) 456-7890`
   all caught) and control characters.
4. **Logs** — reminder logs never contain recipient email or body.

## How to add a feature (the recipe)

1. **Pure logic first** in `services/` with unit tests (like
   `status.py`). If it needs the database, it takes a `Session` and
   plain values — never a `Request`.
2. **Schema** in `schemas.py`: strict model, validate at the boundary,
   ask "could this field ever hold a document number?" If yes, redesign.
3. **Router** in `routers/`: authenticate, check ownership, call the
   service, return a response model. Ten lines is typical.
4. **Tests**: happy path + ownership isolation (another user's token
   gets 404) + the privacy angle if it touches user data.
5. **Frontend**: add the call to `lib/api.ts`, then the component.
6. **Docs**: README feature list + this file if the shape changed;
   WALKTHROUGH if it's something an interviewer would ask about.

## Scaling path

Honest staging — each step is triggered by a measured bottleneck, not
speculation. The schema, status engine, and API contract survive every
step unchanged.

### ~100 students (one campus pilot) — today, plus deployment

SQLite on one small host is genuinely fine: writes are tiny and rare
(a document edit regenerates ≤12 reminder rows). What's needed is
operational, not architectural: HTTPS, env-managed secrets
(`STAYVALID_ENV=production` enforces the basics), backups with a
performed restore drill, structured logs, uptime check on `/health`,
and the reminder worker on a scheduler. **First thing that breaks:**
nothing technical — trust/process (privacy policy, account deletion).

### ~1,000 students (a university)

- **SQLite → Postgres.** The SQLAlchemy layer makes this a connection
  string plus Alembic migrations (replacing the lightweight
  column-adder in `database.py`). Trigger: concurrent writes from the
  worker + API, or wanting managed backups/point-in-time recovery.
- **Worker as its own process** claiming due reminders with
  `SELECT ... FOR UPDATE SKIP LOCKED`, so multiple workers never
  double-send. Email delivery behind `Notifier` with retry/backoff.
- **Rate limiter → Redis** (same `check()` interface) once the API
  runs more than one instance; per-process counters undercount.
- **Indexes already in place** for the hot queries (`user_id`,
  `expiry_date`, `remind_on`, `status`, `token_hash`).

### ~10,000 students (many universities)

- **Stateless API horizontally scaled** behind a load balancer — it
  already is stateless (JWT + DB-backed refresh tokens); the only
  in-process state left is the rate limiter, moved to Redis above.
- **Queue (Redis) between scheduler and notifiers** so a slow email/
  WhatsApp provider never delays the app; dead-letter handling for
  poison reminders.
- **Read scaling**: dashboard/reminder reads are per-user and indexed;
  add a read replica only when metrics say reads contend with writes.
  Cache guidance content (static) at the CDN; never cache user data.
- **Agent costs** become the real scaling constraint: per-user chat
  rate limits, cached guidance retrieval, and eval-gated model changes
  (ROADMAP Phase A/F) matter more than web-tier throughput.
- **Multi-tenancy** (per-school guidance/DSO info) is a `school_id`
  column and content review process, not a rewrite — deliberately not
  built until a second school exists.

What never changes at any scale: dates-not-documents, deterministic
date math, ownership checks returning 404, and the outbox contract.

## Decision records (short ADRs)

**SQLite first.** Zero-ops, file-level backups, right-sized for campus
scale. Cost: single-writer. Exit: Postgres via SQLAlchemy + Alembic
when concurrency or managed backups demand it.

**JWT access + rotating refresh cookie** (over server sessions or a
long-lived JWT in localStorage). Stateless API, 30-minute blast radius,
revocable sessions, XSS can't read the long-lived credential. Cost:
more moving parts than one token — justified by the user group's risk.

**Outbox reminders** (over computing reminders on the fly). Rows make
delivery auditable, idempotent, and channel-agnostic; a reminder is a
fact in the database before it's a message in an inbox.

**Deterministic date math, LLM explains.** Deadlines are computed by
tested pure functions. The agent layer (ROADMAP Phase A) calls tools
for facts and is evaluated in CI; it never invents a date or a rule.

**Generic guidance + DSO disclaimer** (over personalized advice).
StayValid says where to go and what to ask; case-specific immigration
advice belongs to the student's DSO or an attorney. This is a safety
boundary, not a missing feature.
