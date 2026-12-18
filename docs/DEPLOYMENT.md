# StayValid — Deployment (Phase C step 1)

The full stack runs with one command:

```bash
docker compose up --build
# then open http://localhost:5173  (API on http://localhost:8000)
```

## What runs

| Service | Image / build | Job |
|---|---|---|
| `db` | `postgres:17-alpine` | The database. Data lives in the named volume `stayvalid-pgdata`, so `docker compose down` keeps it; `down -v` deletes it. |
| `redis` | `redis:7-alpine` (append-only) | The reminder queue (`STAYVALID_QUEUE=redis`). Only reminder IDs travel through it — never an email address or student data. |
| `backend` | `backend/Dockerfile` (`python:3.12-slim`, non-root) | FastAPI API on port 8000, health-checked at `/health`. |
| `worker` | same backend image | `python -m app.worker` — the reminder scheduler, ticking per student timezone and draining the Redis queue. |
| `frontend` | `frontend/Dockerfile` (Node build → nginx) | The built React SPA. nginx serves it and proxies `/api/` to the backend, stripping the prefix — the same contract as the Vite dev proxy, so the frontend code does not change between dev and Compose. |

Secrets and the database password come from the shell environment or
an uncommitted `.env` (see `.env.example`). The Compose defaults are
throwaway local values; the backend refuses to start in
`STAYVALID_ENV=production` without a real `STAYVALID_SECRET_KEY`
(≥32 characters) and explicit CORS origins.

## SQLite → Postgres migration path

StayValid's local/demo default is SQLite; Compose and production use
Postgres through the same SQLAlchemy models — no code branch changes,
only `STAYVALID_DATABASE_URL`.

1. **Schema:** on first start against an empty Postgres database,
   `init_db()` creates every table from the models
   (`Base.metadata.create_all`). The lightweight column migrations in
   `database.py` are dialect-neutral `ALTER TABLE` statements and run
   the same way on Postgres.
2. **Driver:** `psycopg2-binary` is pinned in `requirements.txt`;
   SQLAlchemy accepts both `postgresql://` and the `postgres://`
   spelling some hosts hand out (normalized in `database.py`).
3. **Existing SQLite data:** there is no production data yet (no live
   deployment), so no data migration has been performed or claimed.
   When one is needed, the honest route is a one-off script that
   reads rows through the SQLAlchemy models from the SQLite file and
   inserts them into Postgres in dependency order (users → documents
   → reminders → refresh tokens), then verifies row counts per table
   before the old file is retired. Until that script exists and is
   run against a real file, treat SQLite data as demo-only.

## Honest limits

- **Not yet hosted.** This step packages the stack; it does not put
  StayValid on a public URL. Phase C step 2 is the hosted deployment
  (HTTPS, env-managed secrets on the host, uptime checks).
- **Not executed in the build sandbox.** The environment these files
  were written in has no Docker daemon, so `docker compose up` was
  validated statically — packaging tests assert the pinned images,
  non-root user, healthchecks, service wiring, and secret handling,
  and the Compose file parses as YAML with all five services — plus
  the unchanged backend/frontend test suites. The first run on a
  machine with Docker is the live proof.
- **Backups exist (step 3, shipped 2026-12-18); scheduling them does
  not — yet.** `python -m app.backup create|verify|restore` (see
  `app/services/backup.py`) writes a portable JSON backup of every
  table with a row-count manifest + SHA-256 checksum, verifies it,
  and restores it into an empty database with per-table re-counts.
  A restore drill was actually performed on a seeded SQLite database
  on 2026-12-18 (1 user / 1 document / 1 reminder restored exactly;
  output in the README). Honest limits: the drill ran on SQLite —
  the format is dialect-neutral SQLAlchemy, but a live Postgres
  restore is unproven — and backups are not yet scheduled anywhere,
  because there is no host yet; automating them (cron on the host,
  retained copies off-box) lands with the hosted deployment.
