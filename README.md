# StayValid

[![CI](https://github.com/Lleyton20/stayvalid/actions/workflows/ci.yml/badge.svg)](https://github.com/Lleyton20/stayvalid/actions/workflows/ci.yml)

**Never lose status over a missed date.**

StayValid is a document-expiry tracker for international students. It tracks
the dates that quietly decide an F-1 student's life — passport expiry, I-20
program end date, travel signature, EAD card, visa, state ID — and reminds
you at 90 / 60 / 30 / 14 / 7 / 1 days out, while there is still time to act.
Full-stack: FastAPI + SQLite backend, React + Vite + TypeScript frontend.

## Demo

The demo account ships with six tracked dates spanning every status level,
refreshed relative to today so it never goes stale. Dashboard, sorted by
urgency:

![StayValid dashboard — status summary and urgency-sorted document dates](docs/dashboard.png)

Sign-in makes the privacy promise up front, and the demo is one click —
no account creation needed to look around:

![StayValid sign-in — "Dates, not documents" with one-click demo account](docs/login.png)

Try it yourself in about two minutes: follow the [Quickstart](#quickstart)
below, open http://localhost:5173, and click **"Try the demo account"**
(or log in as `demo@stayvalid.app` / `demo-password-123`).

## Dates, not documents

This is the product's defining design decision:

> **StayValid stores document types and dates. Nothing else.**
> No passport numbers. No SEVIS IDs. No visa or EAD numbers. No photos
> or scans. Those fields do not exist in the database schema, the API
> rejects them with `422` if a client tries to send them, and free-text
> notes reject long digit runs so numbers can't be smuggled in.

International students are a vulnerable group: a leaked passport or SEVIS
number can do real damage. A breach of StayValid's database leaks *dates* —
annoying, not identity-threatening. The safest data to protect is data you
never collected. Tests enforce this (`backend/tests/test_privacy.py`), so a
future contributor can't quietly add an identifier column without CI failing.

## Why this exists

Ask any international student: status rarely ends with a dramatic event. It
ends with a travel signature that expired last month, a program end date
nobody circled, an EAD renewal window that closed. The information exists —
scattered across PDFs, portals, and a DSO's inbox. StayValid puts every date
on one timeline, sorted by urgency, with reminders that arrive early enough
to matter and plain-language guidance on where renewal actually happens.

## Features

- **Accounts** — register/login, Argon2-hashed passwords, 30-minute
  access tokens in memory + rotating httpOnly refresh cookies,
  auth rate limiting, logout-everywhere revocation, and a password
  reset flow whose request never reveals whether an email is
  registered (single-use, expiring, hash-only tokens; a successful
  reset signs out every device)
- **Document tracking** — passport, F-1 visa, I-20 program end, EAD card,
  driver's license/state ID, travel signature, custom; expiry date, optional
  issue date and notes
- **Status engine** — `valid` / `expiring soon` (≤90d) / `urgent` (≤30d) /
  `expired`, computed date-to-date so timezone and time-of-day never flip a
  status early; travel-signature expiry helper (12 months, 6 on OPT)
- **Reminders** — configurable offsets per user, stored in an outbox with
  pending/due/sent/acknowledged states and an idempotent worker. Delivery is pluggable:
  console for local/demo, or real email over SMTP (`STAYVALID_NOTIFIER=email`,
  credentials only from the environment) with retry-and-backoff — a reminder
  is marked sent only after the provider accepts it, and a failed delivery
  stays due for the next run instead of being lost or blocking the batch.
  Honest note: the email path is covered by tests with a fake SMTP server;
  a live send has not been verified yet because no provider credentials
  are configured. Webhook delivery remains an interface stub
- **Reminder scheduler** — a standalone worker process (`python -m
  app.worker`) wakes on an interval (default hourly) and runs the
  outbox for every user, computing "today" in each student's own
  timezone (`PUT /settings/timezone`, IANA names, default UTC) so a
  reminder flips due on their local date, not the server's. The
  scheduler keeps no state of its own — due/sent live in the outbox
  rows — so restarting it mid-day sends nothing twice, and a failed
  tick is logged and retried on the next interval instead of killing
  the worker. Real one-shot run against the seeded demo account:

  ```text
  INFO:stayvalid.worker:reminder worker starting (interval 3600s, max_ticks 1)
  INFO:stayvalid.scheduler:scheduler tick 1: sent 12 reminder(s) across 1 user(s)
  # same command again after a restart:
  INFO:stayvalid.scheduler:scheduler tick 1: sent 0 reminder(s) across 1 user(s)
  ```
- **Redis-backed reminder queue** — with `STAYVALID_QUEUE=redis` (and
  `STAYVALID_REDIS_URL` set), the scheduler stops delivering inline and
  instead enqueues due reminder *IDs* — never an email address or any
  student data — onto a Redis list. Delivery claims IDs atomically
  (pending → processing), acks them only after the row is marked sent,
  and recovers a crashed worker's un-acked claims back to pending on
  the next run. Enqueue is deduplicated, so repeat ticks never queue
  the same reminder twice; delivery is at-least-once, made safe by the
  outbox — a redelivered ID for an already-sent row is acked and
  skipped, never re-sent. `STAYVALID_QUEUE=memory` runs the same
  contract in-process (used for the demo below); the default `direct`
  mode is unchanged. Real queue-mode one-shot run against the seeded
  demo account:

  ```text
  STAYVALID_QUEUE=memory STAYVALID_SCHEDULER_MAX_TICKS=1 python -m app.worker
  INFO:stayvalid.scheduler:scheduler tick 1: sent 12 reminder(s) across 1 user(s)
  # same command again after a restart:
  INFO:stayvalid.scheduler:scheduler tick 1: sent 0 reminder(s) across 1 user(s)
  ```

  Honest note: the Redis implementation is tested against a fake
  client with the same list/set semantics, and the queue contract is
  verified end-to-end through the in-memory implementation; a live
  Redis server round-trip has not been run yet (no Redis server in
  the build environment).
- **Reminder preferences** — reminders respect the student (Phase B
  step 4, `PUT /settings/preferences`). Channel choice: `email`
  (default) or `in_app` — in-app-only students are never emailed; due
  reminders wait in the dashboard instead, enforced in the direct
  worker, the queue's enqueue and drain, and the delivery function
  itself. Quiet hours: an optional local window (e.g. 22:00–07:00 in
  the student's own timezone, overnight windows wrap midnight) defers
  delivery to the first scheduler tick after the window ends. Snooze
  (`POST /reminders/{id}/snooze`, 1–30 days from today) pushes one
  nudge out; acknowledge (`POST /reminders/{id}/acknowledge`) is the
  "I renewed it" button — with a new expiry date it updates the
  document and rebuilds its schedule, without one it marks the
  document's open reminders `acknowledged` and stops the nagging
  (rows stay as history, never deleted). Real run against the seeded
  demo account:

  ```text
  PUT /settings/preferences {"channel":"in_app","quiet_start":"22:00","quiet_end":"07:00"}
  → reminder_channel=in_app, quiet 22:00–07:00
  POST /reminders/19/snooze {"days":7}
  → remind_on 2026-12-24, status pending        (was due)
  POST /reminders/20/acknowledge {"new_expiry_date":"2027-12-13"}
  → {"document_id":4,"expiry_date":"2027-12-13","reminders_stopped":6,"rescheduled":true}
  POST /reminders/process   (channel still in_app)  → {"sent":0}
  PUT /settings/preferences {"channel":"email", ...} → POST /reminders/process → {"sent":6}
  ```

  Dashboard controls shipped 2026-12-29: the "How reminders reach
  you" panel (`components/ReminderSettings.tsx`, pure rules in
  `lib/reminders.ts`) sets the channel and quiet hours with the
  backend's own rules mirrored in the form (both-or-neither,
  HH:MM, no zero-length window), and every open reminder in the
  list now carries "Snooze 7 days" and "I renewed it" buttons —
  acknowledge without a new date stops that document's open
  reminders (the confirm dialog points students with a new expiry
  date to edit the date instead, so a fresh schedule is built).
  Live-verified 2026-12-29 against a real server: preferences set
  to in_app + 22:00–07:00 → 200, a half-set quiet pair → 422,
  snooze moved a due reminder to +7 days pending, and acknowledge
  with a new expiry date stopped 6 reminders and rescheduled.
- **Escalation tone** — a reminder's firmness now matches the
  dashboard's own status for the same date (Phase B step 4, final
  piece). `reminder_tone()` in `services/reminders.py` picks the
  level from the same deterministic thresholds the status engine
  uses — early (>90 days, "Heads up"), approaching (31–90, "Coming
  up"), urgent (8–30, "Urgent"), final week (0–7, "Final week"),
  expired (<0, "Expired") — and each level carries one plain next
  step; an expired date's reminder tells the student to contact
  their DSO promptly instead of relying on general guidance. Every
  body still ends with the DSO line. Real delivery run (five
  passports at different distances from 2027-01-15):

  ```text
  StayValid: Heads up: Passport expires in 120 day(s) on 2027-05-15
  StayValid: Coming up: Passport expires in 45 day(s) on 2027-03-01
  StayValid: Urgent: Passport expires in 12 day(s) on 2027-01-27
  StayValid: Final week: Passport expires in 3 day(s) on 2027-01-18
  StayValid: Expired: Passport expired on 2027-01-13
  sent: 5
  ```
- **WhatsApp channel (design + interface)** — Phase B step 5.
  `docs/WHATSAPP.md` is the design doc: Meta WhatsApp Cloud API vs
  Twilio (direct Cloud API chosen — at pilot scale Twilio's markup
  buys little and adds a vendor holding student numbers), the
  opt-in/consent flow, the 24-hour-window and pre-approved-template
  rules that shape proactive messaging, per-conversation cost
  structure at pilot scale, and the account steps only the project
  owner can complete. The code interface is real and tested:
  `WhatsAppNotifier` builds genuine Cloud API template payloads
  (label + expiry date parameters only — dates, not documents),
  sends through an injectable transport (default: HTTPS POST to the
  Graph API, token in the Authorization header only), retries with
  exponential backoff, and validates phone/template before any send;
  the config factory fails fast when credentials are missing.

  Honest note: WhatsApp is **not** a selectable reminder channel
  yet and no phone number is stored anywhere — that waits for the
  opt-in flow and Meta's account/template approvals (see
  `docs/WHATSAPP.md`). Tests drive a fake transport; no live
  WhatsApp message has been sent.
- **Docker Compose full stack** (Phase C step 1) — the whole app runs
  with one command (`docker compose up --build`, then
  http://localhost:5173): Postgres 17 for data (named volume), Redis 7
  for the reminder queue, the FastAPI backend (pinned
  `python:3.12-slim`, non-root, `/health` healthcheck), the scheduler
  worker as its own service, and the React frontend built and served
  by nginx, which proxies `/api/` to the backend exactly like the
  Vite dev proxy. Postgres works through the existing SQLAlchemy
  layer — `psycopg2-binary` is pinned, `postgres://` URLs from hosts
  are normalized, and connections are pool-pre-pinged; the SQLite →
  Postgres migration path is documented in `docs/DEPLOYMENT.md`.
  Honest note: no Docker daemon exists in the build environment, so
  the stack is validated statically (packaging tests assert the
  pinned images, non-root user, healthchecks, and service wiring;
  the Compose file parses with all five services) — the first
  `docker compose up` on a machine with Docker is the live proof,
  and StayValid is not hosted anywhere yet.
- **Backups + verified restore** (Phase C step 3) — `python -m app.backup
  create|verify|restore` writes one portable JSON backup of every table
  (through SQLAlchemy, so a SQLite backup restores into Postgres — this
  is also the data-migration route), with a per-table row-count manifest
  and a SHA-256 checksum. `verify` recomputes both, so a truncated or
  edited file fails loudly; `restore` requires an explicit target URL,
  refuses a non-empty database (a restore is recovery, never a merge),
  and re-counts every table before it reports success. Restore drill
  actually performed 2026-12-18 on a seeded database — real output:

  ```text
  create  → tables: users 1, documents 1, reminders 1, refresh_tokens 0
            checksum 156b32d848f1c0bb… (verify recomputed the same value)
  restore → restored: users 1, documents 1, reminders 1, refresh_tokens 0
  ```

  Honest note: the drill ran on SQLite (the sandbox has no Postgres
  server); the format is dialect-neutral, but a live Postgres restore
  is still unproven. Backup files hold email addresses and password
  hashes — store them like secrets. Scheduling/automation of backups
  on a host waits for the hosted deployment (step 2).
- **Account export + deletion** (Phase C step 5) — `GET /account/export`
  downloads everything StayValid holds about you as one JSON file:
  account settings, every tracked date, and every reminder. It
  deliberately excludes credential material — no password hash, no
  session-token hashes — and StayValid stores no document numbers to
  export in the first place. `DELETE /account` erases the account
  completely (documents, reminders, and sessions go with it), and
  because a stolen access token must not be able to erase an account,
  deletion requires re-entering the account password. Real run:

  ```text
  GET /account/export (demo account) → 200, 6 documents, 36 reminders
  DELETE /account {"password": "wrong"} → 401, account untouched
  DELETE /account {"password": "correct"} → 204; /auth/me after → 401
  ```

  Dashboard controls shipped 2026-12-23: the "Your data" panel
  downloads the export in one click, and deletion is a two-step
  action there — open the confirm form, then re-enter the account
  password — so neither a stray click nor a stolen session can
  erase an account. A successful delete also clears this device
  (in-memory token + offline snapshot). Panel rules are pure logic
  in `lib/account.ts`; re-verified live 2026-12-23 against a real
  server: export → 200 (1 document, 6 reminders, no credential
  material), wrong password → 401 with the account untouched,
  correct password → 204 and the session dead immediately after.
- **Pilot feedback loop** (Phase E step 2) — the dashboard's "Tell us
  how StayValid is doing" panel lets a student send categorized
  feedback (confused / bug / idea / other) without leaving the app,
  and lists their own past feedback back to them. Feedback is the
  student's data: it is stored under their account, included in the
  account export, and deleted with the account. Because feedback is
  free text, the agent's date-aware document-number detector runs
  before anything is stored — a message containing a SEVIS/SSN-style
  number is refused, never stored, and never echoed back, while a
  date like 2027-03-01 is fine to mention. Submissions are
  rate-limited per account (20/hour). Verified live 2026-12-30
  against a real server:

  ```text
  POST /feedback {"category":"confused","message":"The travel signature page confused me at first."} → 201
  POST /feedback {"message":"My SEVIS ID is N0001234567 please help."} → 422 (refused, not stored, not echoed)
  GET /feedback → only the first item; GET /account/export → feedback included
  ```

  Honest note: there is no admin/pilot-review screen yet — during
  the pilot, feedback is reviewed from the database/export, and a
  weekly review cadence is a process, not code. No pilot has run yet.
- **Password reset** (Phase C step 6) — "Forgot password?" on the
  sign-in screen emails a reset link (`POST /auth/password-reset/
  request` → `POST /auth/password-reset/confirm`). The request
  answers identically whether or not the email is registered (with
  timing equalized), so it cannot enumerate students. Only a SHA-256
  hash of the token is stored; the token rides in the link's URL
  fragment, which browsers never send to a server; it works once,
  expires in an hour by default, and a newer request supersedes it.
  A successful reset signs out every device (all refresh tokens
  revoked, access tokens invalidated). Verified live against a real
  server process (console mailer, 2026-12-20):

  ```text
  request (registered email)   → 202 "If an account exists for that email…"
  request (unregistered email) → 202 "If an account exists for that email…"
  confirm with the link's token → 204; login with old password → 401
  login with new password → 200; confirming the same token again → 400
  ```

  Honest note: with the default console mailer the link is printed
  locally (development/demo); a live reset email needs SMTP
  configured, and the console mailer refuses in production rather
  than print a link to logs.
- **Authenticator MFA (TOTP)** (Phase C step 6, completed) —
  students can add a second factor from any authenticator app.
  TOTP (RFC 6238) is implemented from the Python standard library
  and pinned to the RFC Appendix B test vectors. Enrolment is a
  proof, not a toggle: `POST /auth/mfa/setup` issues a secret and
  MFA activates only when `/auth/mfa/confirm` receives a valid
  code — and that code is then spent. Login for an MFA account
  returns no session, only a 5-minute single-purpose challenge
  token (rejected everywhere as an access token), exchanged at
  `POST /auth/mfa/verify` for the session; codes are single-use
  (the spent time step is recorded), verify attempts are
  rate-limited per account, and disabling MFA requires a fresh
  code. The sign-in screen has the code step built in. Verified
  end to end (2026-12-22):

  ```text
  setup → otpauth://totp/StayValid:… ; confirm with a valid code → 204
  /auth/me → mfa_enabled: true
  login → mfa_required: true, access_token: null
  verify with the spent confirming code → 401 (replay refused)
  verify with a fresh code → 200, session issued
  ```

  The dashboard now carries the enrolment control (an
  "Account security" panel): setup shows the secret grouped in
  fours for copying into an authenticator app — plus the
  otpauth:// link as text, no QR library — and MFA turns on only
  when the confirming code is entered there; turning it off from
  the same panel requires a fresh code. The secret lives only in
  the panel's memory during setup and is cleared on confirm,
  cancel, and disable; it is never stored on the device. The
  panel's rules live in pure, unit-tested logic (`lib/mfa.ts`),
  and both panel states render clean in the axe suite. Verified
  live against a real server process (2026-12-22): register →
  setup issued a secret → confirm with a valid code → 204 and
  `/auth/me` reported `mfa_enabled: true` → disable with a fresh
  code → 204 and `mfa_enabled: false`.

  Honest note: TOTP is real-time phishable (WebAuthn is
  stronger), secrets are not encrypted at rest, and there are no
  recovery codes yet.
- **Guided onboarding** (Phase D step 1) — a new student sees a
  "Start with your three most important dates" panel until passport
  expiry, I-20 program end, and travel signature are all tracked.
  Each step says why the date matters and where to find it on the
  document itself (passport photo page, I-20 page 1 program box,
  I-20 page 2 endorsement box), repeats "only the date — never a
  document number," and opens the normal document form pre-set to
  that type. Progress ("1 of 3 added") and per-step tracked state
  come from pure logic in `lib/onboarding.ts`, unit-tested like the
  chat and trust content. The panel disappears on its own once all
  three dates are tracked; students can still add any other date
  at any time.
- **Accessibility pass** (Phase D step 4) — every top-level view now
  opens with a skip-to-content link for keyboard users; focus is
  visible everywhere (`:focus-visible` outline); buttons, starter
  chips, and reminder checkboxes meet the 44px touch-target minimum;
  the loading state is a polite live region and every error message
  is announced as an alert (`role="alert"`); reduced-motion
  preferences are honoured. An automated axe-core suite renders the
  main components (sign-in, password reset, chat, document card +
  form, onboarding, trust page) and fails CI on any violation. Honest
  note: axe runs under jsdom, which has no layout engine, so its
  colour-contrast rule is excluded from the automated suite —
  contrast remains a manual-review item, not a claimed pass.
- **Mobile-first UI** (Phase D step 2) — the app is designed for the
  phone a stressed student actually has: form controls render at
  16px so iOS Safari never auto-zooms mid-form, page padding honours
  notch/home-indicator safe areas (`viewport-fit=cover` + `env()`),
  the status counts stay a scannable 2×2 grid on small screens,
  header/form action buttons stretch full-width as easy thumb
  targets, chat bubbles widen to 96%, panels use compact padding,
  and long labels/notes wrap instead of forcing horizontal scrolling.
  The guarantees are pinned by source-level tests in
  `src/mobile.test.ts` (jsdom has no layout engine — the same seam
  the accessibility suite uses). Honest note: no real-device pass has
  been done yet; this is stylesheet-level proof, not a device lab.
- **Installable PWA with offline dates** (Phase D step 3) — a web
  app manifest (standalone display, generated calendar icons incl. a
  maskable variant) plus a hand-written service worker make
  StayValid installable. The worker's caching rules are a privacy
  feature: it caches only the app shell, and API requests are never
  cached — student data reaches the device only through the app's
  own offline snapshot (`lib/pwa.ts`), which holds the dates and
  reminders the dashboard already shows, is labelled with when it
  was saved ("You are offline — showing your dates as saved on …"),
  and is erased on logout. Push handling is groundwork only: the
  worker can display a notification if one ever arrives, but no
  push server or subscription exists yet. Honest note: install and
  offline behaviour are proven by the production build output plus
  unit/source-level tests — no real-browser install pass has been
  done yet (the Phase D step 5 browser suite covers the journey in
  CI; an install/offline browser pass is still outstanding).
- **Empty & error states** (Phase D step 6) — every empty surface
  now says what to do next: no dates tracked points at the add
  button, and no reminders explains they are created automatically
  when a date is tracked (or, with dates tracked, that they appear
  as a date gets closer and earlier offsets can be turned on).
  Every dashboard action — loading, saving, deleting, guidance,
  reminder settings, calendar export, logout — is failure-safe:
  a failed save keeps the form open with its entries, a failed
  dashboard load shows a "Try again" panel instead of a blank
  page, and students only ever see a plain sentence with a next
  step (pure logic in `lib/feedback.ts`: plain backend messages
  pass through, technical text like a fetch TypeError is replaced),
  never raw error text. The error banner can be dismissed.
- **End-to-end browser tests** (Phase D step 5) — a Playwright
  suite (`frontend/e2e/student-journey.spec.ts`) boots the real
  stack — the FastAPI backend on a throwaway database plus the
  Vite dev server proxying to it — and drives Chromium through the
  student journey: sign up → track a date → see its urgency → ask
  the agent a starter question and get an answer naming the real
  date → download the calendar export and check the `.ics` contents
  → paste a document number and watch the agent refuse it without
  echoing it. A fourth test signs in with the demo account. Nothing
  is mocked. Run it with `npm run test:e2e` (first time:
  `npx playwright install chromium`); CI runs it on every push.
  Honest note: the build sandbox used for daily development cannot
  download the Chromium binary (its CDN is blocked there), so in
  that environment the suite is verified by test collection plus
  the same journey exercised live against the real servers through
  the Vite proxy — the browser run itself happens in CI.
- **Trust pages** (Phase C step 4) — the Privacy Policy, Terms of
  Use, and DSO Disclaimer are first-class pages in the app, linked
  from the sign-in screen (before you create an account, where the
  promise matters) and from the dashboard footer. The privacy page
  says in plain English what is stored (dates, settings, reminder
  history, hashed credentials) and what never is (document numbers,
  photos, chat messages, phone numbers), names export/deletion as
  available today, and refuses to promise perfect security. The
  content lives as pure data (`lib/trust.ts`) and is unit-tested, so
  a page that drifts from what the code actually does fails CI like
  any other regression.
- **Renewal guidance** — generic, factual next steps per document type, with
  a clear "not legal/immigration advice — confirm with your DSO" disclaimer
- **Dashboard** — urgency-sorted timeline + status summary counts
- **iCal export** — expiry and reminder dates as a `.ics` for your real
  calendar
- **Demo account** — one click, sample dates spanning every status level,
  refreshed relative to today so it never goes stale
- **Agent chat** (`POST /agent/chat`, Phase A steps 1–2 + 5) — ask "will my
  travel signature still be valid on 2027-03-15?" and get an answer
  computed by the tool layer, never guessed. Guardrails run in code
  before any planner: pasted document numbers are refused (never stored,
  never echoed), and high-stakes topics (reinstatement, status
  violations, denied entry, unauthorized employment) escalate to the
  student's DSO instead of being answered. Authenticated, rate-limited
  per user, messages not persisted. Honest note: no LLM is wired in yet
  — a deterministic intent router picks the tool and phrases its result
  behind the same planner interface an LLM will later implement under a
  guardrail system prompt. Real output:

  ```json
  {
    "reply": "Your travel signature expires 2027-03-01, so on 2027-03-15 it is no longer valid (-14 days remaining, status: expired).",
    "tools_used": ["days_until_expiry"],
    "guardrail": null
  }
  ```
- **Chat panel** (Phase A step 5) — the dashboard's "Ask about your
  dates" panel puts the guarded agent one click from the dates it
  answers about: suggested starter questions (travel-date check, expiry
  question, reminders, renewal guidance, tracked-dates overview — each
  maps to an intent the planner really handles), plain-English labels
  when a guardrail fires, the tool behind each answer shown under the
  reply, and the DSO disclaimer always visible. Privacy matches the
  backend contract: the conversation lives only in the panel's memory —
  never localStorage, never a cookie, never the server — and "Clear
  conversation" drops it immediately. Real exchange from the demo
  account (dates are relative to the day it was captured):

  > **Student:** Will my travel signature still be valid on March 15, 2027?
  > **StayValid:** Your travel signature expires 2026-12-11, so on 2027-03-15 it is no longer valid (-94 days remaining, status: expired).
  > *Checked with: days_until_expiry*
  >
  > **Student:** my passport number is A12345678
  > **StayValid:** I can't accept document numbers — please don't share your passport, SEVIS, or other document numbers here. StayValid stores dates, not documents, so that number was not saved. Ask me about expiry dates instead.
  > *Document number refused — not stored*
- **Agent eval set** (Phase A, step 6) — 56 fixed questions with
  known-correct answers (`backend/evals/cases.json`: 16 date-math,
  10 document-number refusals, 8 DSO escalations, 8 guidance,
  6 overview, 4 reminders, 4 safe fallbacks), run against the real
  chat pipeline with `today` pinned to 2027-01-15. The set runs in
  the normal test suite, so a regression blocks CI like any failing
  test; `python -m evals.run_eval` prints the report. Current result,
  measured 2026-12-15: **56/56 passed (100%)** — every category at
  100%. The dataset caught a real planner quirk on its first run
  (a weather question containing "what" routed to the documents tool),
  which is exactly what it is for.
- **Agent tool API** (Phase A, step 1) — five typed tools
  (`get_documents`, `days_until_expiry`, `get_reminder_schedule`,
  `get_renewal_guidance`, `add_document_date`) with JSON-schema specs,
  built before any LLM is wired in. Deterministic code computes every
  day count and status; a future chat layer only explains the results.
  Tool arguments are validated as untrusted input (unknown arguments —
  including anything document-number-shaped — are rejected), and the
  one write tool requires explicit student confirmation. Real output
  for "will my travel signature still be valid on 2027-03-15?":

  ```json
  {
    "as_of": "2027-03-15",
    "results": [{
      "document_type": "travel_signature",
      "expiry_date": "2027-03-01",
      "days_remaining": -14,
      "status": "expired",
      "valid_on_as_of": false
    }]
  }
  ```

## Architecture

```mermaid
flowchart LR
    subgraph Frontend["React + Vite + TypeScript"]
        UI[Dashboard / forms / guidance]
    end
    subgraph Backend["FastAPI"]
        AUTH[Auth router<br/>Argon2 + JWT]
        DOCS[Documents router]
        REM[Reminders router]
        EXP[iCal + guidance]
        STATUS[Status engine<br/>pure date math]
        OUTBOX[Reminder outbox<br/>pending → due → sent]
        NOTIFY[Notifier interface<br/>console / email / webhook]
    end
    DB[(SQLite<br/>types + dates only)]

    UI -->|REST + Bearer JWT| AUTH
    UI --> DOCS
    UI --> REM
    UI --> EXP
    DOCS --> STATUS
    DOCS -->|regenerate on write| OUTBOX
    REM --> OUTBOX
    OUTBOX --> NOTIFY
    AUTH --> DB
    DOCS --> DB
    OUTBOX --> DB
```

Backend layout: `routers/` (HTTP), `services/` (status engine, reminder
scheduling/worker, agent tools, sessions, iCal generation, guidance
content, notifiers, demo seed), `models.py` (schema), `schemas.py` (validation, including the
privacy rules). The status engine and reminder scheduling are pure
functions with no I/O, which is what makes the edge cases — leap years,
month-end clamping, status boundaries — cheap to test exhaustively.

**[ARCHITECTURE.md](ARCHITECTURE.md)** is the 10-minute tour: module map
and dependency rules, data model, auth and reminder flows, how to add a
feature, and the scaling path from 100 to 10,000 students.
**[SECURITY.md](SECURITY.md)** covers the threat model, practices, audit
history, and honest limitations.

## Quickstart

Full stack with Docker (backend, frontend, Postgres, Redis, worker):

```bash
docker compose up --build     # http://localhost:5173, API on :8000
```

Or run the pieces directly — Backend (Python 3.12):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m app.seed            # creates demo@stayvalid.app / demo-password-123
uvicorn app.main:app --reload # http://localhost:8000, docs at /docs
# Optional, in its own terminal: the reminder scheduler worker.
# One-shot demo run: STAYVALID_SCHEDULER_MAX_TICKS=1 python -m app.worker
python -m app.worker          # sends due reminders on an hourly tick
```

Frontend (Node 22), in a second terminal:

```bash
cd frontend
npm install
npm run dev                   # http://localhost:5173
```

Open the app and click **"Try the demo account"** — you'll see six tracked
dates across every status level, including an expired travel signature.
Configuration is via environment variables; see `.env.example`
(`STAYVALID_ENV`, `STAYVALID_SECRET_KEY`, `STAYVALID_DATABASE_URL`,
`STAYVALID_ENABLE_DEMO`, `STAYVALID_CORS_ORIGINS`). Production
(`STAYVALID_ENV=production`) refuses to start without a strong secret,
disables the demo account and API docs by default, and sets Secure
cookies + HSTS.

## API reference

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/register` | – | Create account, access JWT + refresh cookie |
| POST | `/auth/login` | – | Log in, access JWT + refresh cookie |
| POST | `/auth/refresh` | cookie | Rotate refresh token, new access JWT |
| POST | `/auth/logout` | cookie | Revoke session family |
| POST | `/auth/logout-all` | ✓ | Revoke all sessions + access tokens |
| POST | `/auth/demo` | – | Demo account with refreshed sample dates |
| POST | `/auth/password-reset/request` | – | Ask for a reset link (identical response whether or not the email is registered) |
| POST | `/auth/password-reset/confirm` | – | Spend a reset token once; sets the new password and revokes every session |
| POST | `/auth/mfa/setup` | ✓ | Start TOTP enrolment (issues a secret; MFA stays off until confirmed) |
| POST | `/auth/mfa/confirm` | ✓ | Confirm enrolment with a valid code (the code is spent) |
| POST | `/auth/mfa/verify` | – | Exchange a login challenge + fresh code for a session |
| POST | `/auth/mfa/disable` | ✓ | Disable MFA (requires a fresh code) |
| GET | `/auth/me` | ✓ | Current user + reminder offsets |
| GET | `/dashboard` | ✓ | Status summary + urgency-sorted documents |
| GET/POST | `/documents` | ✓ | List / create tracked dates |
| PUT/DELETE | `/documents/{id}` | ✓ | Update / delete (regenerates reminders) |
| GET | `/reminders` | ✓ | Reminder outbox for the user |
| PUT | `/settings/reminders` | ✓ | Set reminder offsets (days before expiry) |
| PUT | `/settings/timezone` | ✓ | Set your IANA timezone (scheduler computes your local date from it) |
| PUT | `/settings/preferences` | ✓ | Set reminder channel (`email`/`in_app`) + quiet hours |
| POST | `/reminders/{id}/snooze` | ✓ | Push one open reminder 1–30 days out |
| POST | `/reminders/{id}/acknowledge` | ✓ | "I renewed it" — optionally set the new expiry and re-schedule |
| POST | `/reminders/process` | ✓ | Run the outbox worker for your reminders (the scheduler worker runs it globally) |
| GET | `/export/ical` | ✓ | Download `.ics` of expiry + reminder dates |
| GET | `/account/export` | ✓ | Download everything StayValid holds about you (JSON, no credential material) |
| DELETE | `/account` | ✓ | Delete your account completely (requires your password in the body) |
| GET | `/guidance/{type}` | – | Generic renewal guidance + disclaimer |
| POST | `/agent/chat` | ✓ | Guarded agent chat (rate-limited, not persisted) |
| POST | `/feedback` | ✓ | Send pilot feedback (categorized; document numbers refused, never stored/echoed; rate-limited per account) |
| GET | `/feedback` | ✓ | List your own feedback, newest first |
| GET | `/health` | – | Health check |

## Design decisions & tradeoffs

- **Privacy by schema, not by policy.** Policies get violated; missing
  columns can't leak. The cost: StayValid can never pre-fill a renewal form
  for you. That's a trade worth making for this user group.
- **Date-only math.** Statuses compare `date` to `date`, never datetimes, so
  a student in any timezone sees the same status all day. The cost: no
  "expires at 5pm" precision — irrelevant for document dates.
- **Outbox reminders.** Reminders are rows with states, sent by a worker
  that marks `sent` only after the notifier returns, and never re-sends.
  The console notifier is the honest default; email is a real SMTP
  notifier selected by environment config that fails fast when its
  settings are missing rather than faking a send, retries transient
  failures with backoff, and only then is a reminder marked sent.
- **SQLite + single node.** Right-sized for a campus-scale tool and trivial
  to self-host; the SQLAlchemy layer means Postgres is a connection-string
  change when it outgrows that.
- **Guidance stays generic.** StayValid says where to go and what to ask; it
  never gives case-specific immigration advice, and every guidance response
  carries the DSO disclaimer.

## Limitations (honest list)

- No LLM planner yet — the dashboard chat panel (Phase A step 5) talks
  to `POST /agent/chat` with its deterministic planner, document-number
  refusal, and DSO escalation; the 56-case eval set (step 6) now runs
  in CI at 100% and will measure any future LLM planner unchanged.
  Nothing calls an LLM today, and the README says so wherever the agent
  is mentioned.
- Email delivery is implemented (SMTP + retries, tested against a fake
  SMTP server) but not yet live-verified — no provider credentials are
  configured. The scheduler worker (Phase B step 2) runs the outbox on
  an interval in each student's timezone; the Redis-backed queue
  (Phase B step 3) is implemented and contract-tested but not yet
  live-verified against a real Redis server, and nothing is hosted
  yet — the Docker Compose stack (Phase C step 1) is packaged and
  statically validated but has not run on a Docker host or been
  deployed. Push delivery does not exist. WhatsApp delivery is
  interface + design doc only (Phase B step 5): the notifier is
  tested against a fake transport, no live message has been sent,
  and the channel cannot be selected until the opt-in flow and
  Meta's account/template approvals are done — see
  `docs/WHATSAPP.md`.
- MFA is TOTP-only: no WebAuthn, no recovery codes, and TOTP
  secrets are not encrypted at rest. Enrolment and disable are in
  the dashboard; there is no QR code (the secret is copied as
  text, or the otpauth:// link opened on the authenticator
  device). Password reset is built end to end,
  but with the console mailer (the local/demo default) the link is
  printed locally rather than emailed; a live reset email needs the
  SMTP settings configured (`STAYVALID_NOTIFIER=email`), and in
  production the console mailer refuses rather than print a link to
  logs.
- Accessibility: the axe-core suite runs in jsdom, so colour contrast
  is not automatically verified (manual review only). Browser-level
  E2E tests exist (Phase D step 5) and run in CI, but they have not
  yet had a run in the daily-build sandbox, whose network blocks
  the Chromium download — see the feature note above.
- Guidance content is US F-1 focused; other visa types/countries would need
  their own reviewed content.
- Rate limiting is per-process; multi-instance deployment moves it to
  Redis (see ARCHITECTURE.md scaling path).
- Not yet deployed for real students — HTTPS lands with the hosted
  deployment (ROADMAP Phase C step 2, which needs a host/account
  decision). Trust pages are built (step 4), backups + a verified
  restore drill exist (step 3) and account export/deletion exists
  (step 5 — dashboard panel shipped 2026-12-23), but backups are
  not yet scheduled on a host, because there is no host yet. See
  SECURITY.md for the full honest list.

## Tests

```bash
cd backend && python -m pytest -q   # 174 tests (incl. the 56-case agent eval set): auth, TOTP MFA (RFC 6238 vectors, enrolment-by-confirmation, challenged login, spent-code replay refusal, disable with a fresh code), password reset (no-enumeration requests, hash-only single-use expiring tokens, supersede-on-new-request, session revocation on reset), CRUD, status edges, reminders, email delivery + worker failure handling, scheduler timezones + restart idempotency, reminder queue dedupe/claim/ack/recovery, reminder preferences (channel, quiet hours, snooze, acknowledge), reminder escalation tone (status-matched levels incl. expired), WhatsApp notifier payloads/validation/retries, deployment packaging (Docker/Compose/Postgres wiring), backup/restore drill (round-trip, tamper refusal, non-empty-target refusal), account export/deletion (own-data-only, no credential material, password-gated delete), pilot feedback (own-only listing, document-number refusal never stored/echoed, dates allowed, export inclusion, per-account rate limit), iCal, privacy, security regressions, agent tools + chat guardrails
cd frontend && npm test             # 112 tests: pilot feedback form rules (categories, length bounds mirroring the backend, trimmed payload) + reminder-preference rules (quiet-hours pair/format rules mirroring the backend, snooze bounds, open-reminder guards, renewal-date validation) + PWA guarantees (offline snapshot round-trip/validation/credential-free storage, logout erasure, manifest installability with real PNG icons, service worker never caches API requests and falls back to the shell offline) + mobile-first guarantees (16px controls so iOS never auto-zooms, safe-area padding, 2-column status grid, full-width action buttons, no horizontal scrolling) + empty/error-state feedback (plain backend messages pass through, technical errors replaced with a next step, empty states that name the next action) + chat panel logic (starter questions, send guard, guardrail labels, message handling) + trust-page content (privacy/terms/disclaimer pages present, dates-not-documents promise, DSO boundary on every page, no perfect-security or guaranteed-delivery claims) + onboarding logic (three starter dates in order, where-to-find guidance that never asks for a number, progress/completion from tracked types only) + password-reset link parsing (fragment token extraction, junk rejection) + MFA settings logic (code validation, secret grouping for copying by eye, confirm/disable guards) + account-data logic (delete only from the confirm state with a password, password never trimmed, export filename matching the backend) + accessibility (axe-core over fourteen rendered components with zero violations, skip-link/focus/touch-target/reduced-motion guarantees)
cd frontend && npm run build        # typecheck + production build
cd frontend && npm run test:e2e     # 4 Playwright tests: the full student journey in a real browser (sign-up → add date → urgency → agent answer → .ics export), the document-number refusal, and the demo account — against the real backend, nothing mocked
```

CI (GitHub Actions) runs all of these — including the agent eval set — on every push, plus `pip-audit` and
`npm audit` dependency scans.

## Disclaimer

StayValid provides general information and date reminders only. It is not
legal or immigration advice. Always confirm your situation with your
school's Designated School Official (DSO) or an immigration attorney.

## License

MIT
