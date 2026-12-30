# StayValid Roadmap — from tracker to trusted companion

**Owner:** Lleyton Magama · **Written:** 2026-12-14 · **Status:** Phase A complete (steps 1–6 shipped; eval set in CI 2026-12-15, 56/56)
**User direction (2026-12-14):** "I want the stay valid project to end up being a great app actually so I want it to be strong enough bullets and time."
**How this file is used:** the daily-build job executes from here, one small
feature per session (~5h drifting interval), logging each session in
`~/workspace/projects/BUILD-LOG.md`. Feature choices stay cross-checked
against `~/workspace/projects/JD-INTELLIGENCE.md` — meaningful, JD-backed,
real, tested, explainable in an interview. No keyword stuffing, no fake metrics.

## Vision

StayValid becomes the trusted companion that keeps an international student
in status: first a **tracker** (every important date on one timeline), then
an **agent** (ask "am I okay to travel in March?" and get a plain-English
answer grounded in your real dates), then an **awareness engine** (a weekly
digest, myth-vs-fact cards, and campus resources, delivered where students
already are — WhatsApp).

**Who it's for:** international students, starting with Grambling State's
African Students Association and the wider international community Lleyton
already serves as ASA Membership Coordinator.

**What "great" means here:** not downloads or hype — *real students protected
from missed dates.* A travel signature renewed in time. A program end date
circled a semester early. A student who asks the agent instead of panicking
alone at midnight. Every phase below is judged by that standard, and every
resume bullet it earns must be true before it is written.

**Non-negotiable design rules (hold in every phase):**
- **Dates, not documents.** No passport/SEVIS/visa/EAD numbers, no photos —
  enforced in schema, API, and tests today; the agent refuses them too.
- **Deterministic code does the math; the LLM only explains.** Deadlines,
  day counts, and statuses are computed, never generated.
- **Guidance is general information, never case-specific immigration
  advice.** Every guidance surface carries the DSO disclaimer; anything
  about violations, reinstatement, or work authorization escalates to a human.
- **Do no harm.** If a feature could risk a student's status, money, or
  safety when it fails, it ships with a guardrail or it doesn't ship.

## Where we are (2026-12-14)

Shipped and tested: Argon2 auth with 30-minute access tokens + rotating
httpOnly refresh cookies, auth rate limiting, 7 document types, status
engine (valid / expiring soon / urgent / expired, leap-year-tested date
math), reminder outbox with configurable 90→1-day offsets and an idempotent
worker (console notifier only — email/webhook are honest raising stubs),
renewal guidance with DSO disclaimer, urgency-sorted React dashboard, iCal
export, one-click demo account, README with real screenshots, CI with
dependency scanning. 36 backend tests. A 2026-12-14 security audit +
hardening pass and ARCHITECTURE.md/SECURITY.md (module boundaries, threat
model, scaling path 100 → 10,000 students) are done ahead of Phase C.
Agent tool API + guarded chat endpoint + dashboard chat panel shipped
2026-12-14 (51 backend tests, 11 frontend tests). Not yet: eval set,
real reminder delivery, deployment, real users.

---

## Phase A — Agent layer

*Goal: students can ask questions and get answers grounded in their own
dates, with proof the agent is safe. This is also the top JD gap
(NVIDIA/Bloomberg/Sierra ask for agentic workflows **and evaluation**).*

Features, in build order (each ≈ one daily session unless noted):
1. ✅ **Tool API** (shipped 2026-12-14) — typed tools over existing services: `get_documents`,
   `days_until_expiry`, `get_reminder_schedule`, `get_renewal_guidance`,
   `add_document_date`. Pure functions first, tested without any LLM.
2. ✅ **Chat endpoint** (shipped 2026-12-14) — `POST /agent/chat`,
   authenticated + rate-limited, messages not persisted. Deterministic
   planner behind a protocol an LLM planner later implements under the
   guardrail system prompt (no LLM wired in yet — stated plainly).
3. ✅ **Document-number refusal** (shipped 2026-12-14) — SEVIS/SSN/
   labelled-number/long-digit detector; refuses, never stores, never
   echoes. Dates are explicitly not flagged.
4. ✅ **DSO escalation path** (shipped 2026-12-14) — reinstatement,
   status violation, denied entry, unauthorized employment etc. return
   a safe completion pointing at the DSO instead of an answer.
5. ✅ **Chat UI** (shipped 2026-12-14) — "Ask about your dates" panel in
   the dashboard: starter questions mapped to real planner intents,
   guardrail labels + tool attribution on replies, disclaimer always
   visible, conversation in component memory only (never persisted),
   one-click clear. Pure panel logic unit-tested (Vitest, 11 tests) —
   the frontend's first test suite, now in CI.
6. ✅ **Eval set in CI** (shipped 2026-12-15) — 56 questions with
   known-correct answers (date math, refusal, escalation, guidance,
   overview, reminders, fallback) in `backend/evals/cases.json`, run
   through the real pipeline by the normal pytest suite (failures block
   merge), pass rate published in README: 56/56 (100%) at ship time.
   `python -m evals.run_eval` prints the per-category report.

**Definition of done:** a student can ask "am I okay to travel in March?"
and get an answer computed from their actual travel-signature date; the
agent refuses a pasted passport number; eval suite runs in CI with a real,
published pass rate; WALKTHROUGH explains every guardrail.

**Bullet it earns:**
> "Added an assistant students can ask 'am I okay to travel in March?' — it
> checks their real dates, explains the answer in plain English, and refuses
> document numbers; [measure] eval questions run in CI at [measure]% pass."

## Phase B — Reminders that actually reach students

*Goal: a reminder inside an app nobody opened protects nobody. Delivery is
the product.*

Features:
1. **Email delivery** — ◐ implemented 2026-12-15 (code + mocked tests):
   `EmailNotifier` over SMTP (stdlib, credentials via env, never in repo),
   retry with exponential backoff, worker marks `sent` only on provider
   acceptance and leaves a failed reminder due without blocking the batch;
   config fails fast when SMTP settings are missing. Remaining before
   "done": a live send verified manually to Lleyton's own inbox (needs
   provider credentials) and bounce handling.
2. **Scheduler** — ✅ implemented 2026-12-16: standalone worker process
   (`python -m app.worker`) running the outbox on an interval (default
   hourly, one-shot mode for cron-style hosting), timezone-aware per
   user (`users.timezone`, IANA-validated via `PUT /settings/timezone`,
   default UTC — each user's local date decides due-ness), stateless so
   a restart re-runs a tick and sends nothing twice (proven in tests
   with a fresh session and in a live one-shot demo run: 12 sent, then
   0 after restart). A failed tick is logged and retried next interval.
   Building it caught and fixed a latent bug: `refresh_due` never
   flushed its pending→due flips under `autoflush=False` sessions, so a
   worker run could not see its own flips until the next run. Remaining
   before "done": actually deploying the worker alongside the app
   (Phase C) — it is built and tested, not yet running anywhere.
3. **Redis-backed queue** — ✅ implemented 2026-12-16: with
   `STAYVALID_QUEUE=redis` the scheduler enqueues due reminder IDs
   (deduplicated; IDs only, never student data) and delivery claims
   them atomically (pending → processing), acking only after the row
   is marked sent; crashed workers' un-acked claims are recovered to
   pending on the next run, and at-least-once redelivery is made safe
   by the outbox (only still-`due` rows send). Same contract available
   in-process (`STAYVALID_QUEUE=memory`, used for the verified demo:
   12 sent, 0 after restart). Remaining before "done": a live Redis
   server round-trip (the implementation is contract-tested against
   a fake client; no Redis server exists in the build environment)
   and running it deployed (Phase C).
4. **Reminder preferences that respect students** — ✅ implemented
   2026-12-17 (API level): channel choice (`users.reminder_channel`:
   `email` default or `in_app` — in-app students are never emailed,
   enforced in the direct worker, the queue's enqueue + drain, and
   `deliver_reminder` itself), quiet hours (`quiet_start`/`quiet_end`
   "HH:MM" in the student's own timezone, overnight windows wrap
   midnight; the scheduler skips a student inside their window and
   delivers on the first tick after it ends), snooze
   (`POST /reminders/{id}/snooze`, 1–30 days from today), and
   acknowledge (`POST /reminders/{id}/acknowledge` — with a new
   future expiry date it updates the document and regenerates the
   schedule; without one it marks the document's open reminders
   `acknowledged`, a new status that keeps the history). Verified
   live against the seeded demo account (snooze → +7 days pending;
   acknowledge with renewal stopped 6 reminders and rescheduled;
   in-app process sent 0, switching back to email sent 6). Dashboard
   controls shipped 2026-12-29: the "How reminders reach you" panel
   (channel + quiet hours, backend rules mirrored in pure
   `lib/reminders.ts`) and per-reminder Snooze 7 days / "I renewed
   it" buttons in the reminders list; live-verified against a real
   server (preferences 200, half-set pair 422, snooze +7 days,
   acknowledge-with-renewal stopped 6 and rescheduled). Escalation
   tone shipped 2026-12-29: `reminder_tone()` picks one of five
   levels from the status engine's own thresholds (early >90,
   approaching 31–90, urgent 8–30, final week 0–7, expired <0),
   each with a subject prefix and one plain next step — the expired
   level directs the student to their DSO promptly — computed at
   delivery time from real days remaining; 14 new tests. Step 4 is
   complete.
5. **WhatsApp channel — design first, build when approved.** — ✅ design
   doc + code interface implemented 2026-12-17: `docs/WHATSAPP.md`
   (Twilio vs Meta WhatsApp Cloud API — direct Cloud API chosen;
   opt-in flow with explicit consent before any number is stored;
   template-message rules for proactive reminders — 24-hour window,
   approved templates; per-conversation cost structure at pilot
   scale, no quoted figures) and `services/whatsapp.py`
   (`WhatsAppNotifier`: real Cloud API template/text payloads,
   injectable transport, retry with backoff, phone/template
   validation, config factory failing fast without credentials;
   20 tests against a fake transport). *Honest blockers, unchanged:*
   a WhatsApp Business number, Meta business verification, and
   template approval are account/approval steps only Lleyton can
   complete (listed step-by-step in the design doc); until then
   WhatsApp is not a selectable reminder channel, no phone number
   is stored, and no live message has been sent.

**Definition of done:** a due reminder arrives in a real inbox on schedule,
exactly once, with a working acknowledge/renew flow; WhatsApp design doc
committed with costs and approval steps named.

**Bullet it earns:**
> "Reminders now reach students by email on schedule — with retries and a
> background queue so sending never slows the app — and students can confirm
> a renewal in one tap to stop further alerts."

## Phase C — Live deployment

*Goal: a real URL a student (or recruiter) can open. Until this ships,
StayValid is a demo; after it, it's a product.*

Features:
1. **Docker Compose full stack** — ✅ implemented 2026-12-17:
   `docker-compose.yml` runs Postgres 17 (named volume), Redis 7
   (append-only), the backend (pinned `python:3.12-slim`, non-root,
   `/health` healthcheck), the scheduler worker as its own service,
   and the frontend (Node build → nginx, which proxies `/api/` to the
   backend like the Vite dev proxy). Postgres runs through the
   existing SQLAlchemy layer: `psycopg2-binary` pinned, `postgres://`
   URLs normalized, `pool_pre_ping` on; the SQLite→Postgres migration
   path is documented in `docs/DEPLOYMENT.md`. Remaining before
   "done": a live `docker compose up` run (no Docker daemon exists in
   the build environment — validation was static: 7 packaging tests +
   Compose YAML parse, all five services present) and the hosted
   deployment itself (step 2).
2. **Hosted deployment** — a small cloud host (GCP or equivalent) with
   HTTPS, env-managed secrets, health endpoint wired to uptime checks,
   structured logs. Domain optional; a stable URL is not.
3. **Backups + restore drill** — ✅ implemented 2026-12-18:
   `app/services/backup.py` + `python -m app.backup create|verify|restore`
   — a portable JSON backup of every table (SQLAlchemy-level, so it is
   also the SQLite → Postgres data-migration route) with a row-count
   manifest and SHA-256 checksum; verify recomputes both, restore
   refuses a non-empty target and re-counts every table before
   reporting success. The drill was actually performed 2026-12-18 on
   a seeded database (1 user / 1 document / 1 reminder restored
   exactly; real output in README) and is covered by 6 tests
   (round-trip field-for-field, tamper refusal, non-empty refusal,
   empty-database case). Remaining before "done": a live Postgres
   restore (drill ran on SQLite — no Postgres server in the build
   environment) and scheduled backups on a host (waits for step 2).
4. **Trust pages** — ✅ implemented 2026-12-18: Privacy Policy (dates-not-
   documents in plain English: what is stored, what never is, export/
   deletion, honest security limits), Terms of Use, and the DSO
   Disclaimer as first-class pages in the app, linked from the sign-in
   screen (before signup) and the dashboard footer. Content lives as
   pure data (`frontend/src/lib/trust.ts`) with 7 unit tests asserting
   the promises stay accurate (never-collected list, DSO boundary on
   every page, no perfect-security/guaranteed-delivery claims).
5. **Account deletion + data export** — ✅ implemented 2026-12-18
   (API level): `GET /account/export` returns one JSON file with the
   account settings, every tracked date, and every reminder — and
   deliberately no credential material (no password hash, no session
   hashes). `DELETE /account` requires re-entering the account
   password, then removes the user row and, by cascade, every
   document, reminder, and refresh token; verified live (export of
   the demo account: 6 documents / 36 reminders; wrong password →
   401 with the account untouched; correct password → 204 and the
   session is dead). Dashboard buttons shipped 2026-12-23: the
   "Your data" panel downloads the export in one click and makes
   deletion a two-step, password-confirmed action; a successful
   delete clears the device (token + offline snapshot). Step 5 is
   complete.
6. **Production hardening** — ✅ MFA implemented 2026-12-22:
   TOTP (RFC 6238) from the standard library, pinned to the RFC
   Appendix B vectors; enrolment is setup → confirm-with-a-code
   (the confirming code is spent), login for an MFA account
   returns only a 5-minute single-purpose challenge token
   (rejected as an access token) exchanged at `/auth/mfa/verify`,
   codes are single-use via a spent-step marker, verify/disable
   are rate-limited per account, disabling requires a fresh code,
   and the sign-in screen carries the code step. Remaining before
   "done": recovery codes and WebAuthn. Dashboard enrolment
   controls shipped 2026-12-22: the "Account security" panel runs
   setup → confirm-with-a-code and disable-with-a-fresh-code,
   shows the secret grouped in fours as text (no QR library), and
   holds it only in component memory; verified live end to end
   (confirm → 204, mfa_enabled true; disable → 204, false).
   Password reset implemented
   2026-12-20: `POST /auth/password-reset/request` answers identically
   for registered and unregistered emails (timing equalized,
   rate-limited per IP and per email); the token is hash-only,
   single-use, expiring (1 hour default), superseded by a newer
   request, and carried in the emailed link's URL fragment; a
   successful reset revokes every session. Delivery uses the reminder
   SMTP settings when `STAYVALID_NOTIFIER=email`; the console mailer
   prints the link locally for development/demo and refuses in
   production. Verified live against a real server process (request →
   link → confirm → old password 401 / new password 200 / token reuse
   400). Session revocation, auth rate limiting, and
   dependency scanning in CI shipped early in the 2026-12-14
   audit/hardening pass (see SECURITY.md). Agent-endpoint rate limits
   land with Phase A.

**Definition of done:** public HTTPS URL, demo account works on it, backups
restore-tested, privacy/terms live, delete/export verified end to end,
README links the live demo.

**Bullet it earns:**
> "Deployed StayValid live with HTTPS, automated backups, and account
> export/deletion, so students can use it for real and leave with their data
> at any time."

## Phase D — Product polish

*Goal: it should feel calm and obvious to a stressed student on a phone.*

Features:
1. **Onboarding flow** — ✅ implemented 2026-12-19: guided panel
   ("Start with your three most important dates" — passport, I-20
   program end, travel signature) shown until all three are tracked,
   each step with why it matters and where to find the date on the
   document itself (passport photo page, I-20 p.1, I-20 p.2
   endorsement box), "only the date — never a number" on every step,
   and an add button opening the normal form pre-set to that type.
   Pure logic in `frontend/src/lib/onboarding.ts` + 7 unit tests
   (25 frontend total). Remaining: it is a panel, not a blocking
   wizard — students can add dates in any order.
2. **Mobile-first UI pass** — ◐ implemented 2026-12-21: form controls
   at 16px (no iOS focus auto-zoom), `viewport-fit=cover` + safe-area
   padding, status counts as a 2×2 grid on phones, full-width action
   buttons, 96%-wide chat bubbles, compact panel padding, and
   wrap/min-width guards against horizontal scrolling — pinned by
   7 source-level tests in `frontend/src/mobile.test.ts`. Remaining
   before "done": a real-device pass (stylesheet-level proof only;
   jsdom has no layout engine) and browser E2E (step 5).
3. **PWA** — ◐ implemented 2026-12-21: installable (web app
   manifest, standalone display, generated icons incl. maskable),
   offline view of your dates (hand-written service worker caches
   the app shell only and never caches API requests; the app keeps
   a labelled offline snapshot of the dashboard on the student's own
   device, erased on logout), and push-notification groundwork (the
   worker can display a pushed notification; no push server or
   subscription exists yet). Remaining before "done": a
   real-browser install/offline pass (no browser test rig yet —
   that is step 5) and an actual web-push server.
4. **Accessibility** — ◐ implemented 2026-12-19: skip-to-content link on
   every top-level view, global `:focus-visible` outlines, 44px minimum
   touch targets (buttons, starter chips, checkboxes), `role="status"`
   loading state and `role="alert"` on every error message,
   `prefers-reduced-motion` support, and an axe-core suite in CI
   (`src/a11y.test.tsx`) rendering the six main components with zero
   violations required, plus source-level assertions for the guarantees
   jsdom cannot check. Remaining before "done": colour contrast is not
   automatically verified (jsdom has no layout engine — axe's contrast
   rule is disabled in the suite and contrast stays a manual-review
   item), and a real-browser screen-reader pass has not been done.
   (JD evidence: frontend quality bar.)
5. **E2E tests** — ◐ implemented 2026-12-22: Playwright suite
   (`frontend/e2e/student-journey.spec.ts`, 4 tests) boots the real
   backend (throwaway DB) + Vite dev server and drives Chromium
   through sign up → add dates → see urgency → ask agent → export
   calendar, plus the document-number refusal and the demo account;
   wired into CI as its own job. Remaining before "done": a green
   browser run in CI (the daily-build sandbox cannot download the
   Chromium binary — its CDN is blocked there — so locally the
   suite is verified by test collection plus the identical journey
   exercised live against the real servers through the Vite proxy).
6. **Empty/error states** — ✅ implemented 2026-12-20: empty states
   name the next action (no dates → the add button; no reminders →
   automatic creation / earlier offsets, depending on whether dates
   are tracked), every dashboard action is failure-safe (a failed
   save keeps the form open, a failed load shows a retry panel, a
   failed delete leaves the date tracked), and `lib/feedback.ts`
   guarantees students see only plain sentences with a next step —
   plain backend details pass through, technical messages (fetch
   TypeErrors, bare status failures, stringified objects) are
   replaced. Error banner is dismissible. 9 new frontend tests.
   Remaining: the same treatment inside the individual form/chat
   components still uses their local fallbacks.

**Definition of done:** a new student on a phone goes from signup to three
tracked dates with reminders set, unassisted; axe clean; E2E suite green in CI.

**Bullet it earns:**
> "Polished the app phone-first with guided onboarding, offline access, and
> accessibility checks, covered by end-to-end tests that click through the
> real student journey."

## Phase E — Pilot readiness (ASA first)

*Goal: earn trust in public stages, with real students, before any wider
launch. This is the In The Know rollout discipline applied to StayValid.*

Features / work:
1. **Pilot plan** — ~20 ASA students, recruited in person; manual onboarding
   help from Lleyton; a named feedback channel; explicit consent and
   privacy explanation in plain English before anyone adds a date.
2. **Feedback loop** — ◐ in-app feedback shipped 2026-12-30:
   dashboard panel + `POST/GET /feedback` (categories confused /
   bug / idea / other, per-account rate limit, own-feedback listing
   only), with the agent's date-aware document-number detector
   refusing — never storing or echoing — any message containing a
   document number; feedback is included in the account export and
   deleted with the account, and the Privacy Policy now lists it as
   stored data. Remaining before "done": an actual pilot to collect
   feedback from, the weekly review of what confused people, fixes
   shipped through the daily builds, and a public changelog students
   can see. There is no admin review screen yet — pilot review
   reads the database/export.
3. **Honest metrics** — define before launch, report only what's measured:
   students onboarded [measure], dates tracked [measure], reminders
   delivered [measure], renewals confirmed before expiry [measure],
   agent questions answered / escalated [measure]. No vanity numbers, ever.
4. **Support + disclaimer review** — what happens when a student is scared
   or in trouble: response templates, DSO referral path, and a review of
   all guidance/disclaimer copy (ideally read by the campus international
   office — ask, don't assume endorsement).
5. **Safety review gate** — before pilot invites go out: privacy tests
   green, eval pass rate reviewed, backup restore re-verified, deletion
   flow re-tested. Written checklist, signed off in BUILD-LOG.

**Definition of done:** [measure] real students using it through at least
one full reminder cycle, feedback collected and acted on, metrics recorded
honestly in README/WALKTHROUGH.

**Bullet it earns:**
> "Piloted StayValid with [measure] international students at Grambling,
> delivering [measure] expiry reminders and confirming [measure] renewals
> before deadlines, with feedback shipped weekly."

## Phase F — Awareness engine (merge with In The Know)

*Goal: StayValid stops being only a tracker and becomes the information
companion Lleyton envisioned — proactive, plain-English, WhatsApp-first.*

Features:
1. **My Week digest** — a weekly message: your dates this week, one thing
   to do, one deadline on the horizon. Generated from deterministic date
   logic; the LLM only phrases it.
2. **Myth vs. Fact cards** — short, sourced corrections to common
   international-student misconceptions; each card cites a trusted source
   (Study in the States, USCIS, campus international office) and is
   reviewed before it ever sends.
3. **Policy translator** — paste a dense DSO/university email, get a
   plain-English summary with dates and actions extracted; original text
   never stored, summary clearly labeled as a summary.
4. **The Vault** — a curated directory of hidden campus resources (emergency
   funds, food pantry, legal aid clinics, textbook help), verified with the
   offices that run them, kept current on a review cadence.
5. **Grounded Q&A (RAG)** — agent answers policy questions only from an
   indexed set of trusted sources with citations; weak retrieval →
   "I don't know, ask your DSO." Eval set extended to cover it before launch.

**Definition of done:** digest sending weekly to pilot students, first
[measure] myth-vs-fact cards reviewed and shipped, translator and Vault
live, RAG answers cite sources and pass the extended eval set.

**Bullet it earns:**
> "Grew StayValid into a weekly awareness companion — plain-English digests,
> myth-vs-fact cards, and a policy translator — answering only from trusted,
> cited sources."

---

## Risks & guardrails

- **Immigration-advice boundary.** The line between general information and
  case-specific advice is where harm happens. Mitigations: generic guidance
  only, DSO disclaimer on every guidance surface, escalation triggers in
  the agent, eval cases that test the boundary, human review of all
  awareness content before it sends.
- **Privacy.** Dates-not-documents is the moat and the promise. Any feature
  that wants more personal data (chat history, WhatsApp numbers, analytics)
  must justify itself against that promise, minimize, and offer deletion.
  A WhatsApp number is itself sensitive — store only with explicit consent.
- **WhatsApp policy.** Proactive messages need approved templates and
  opt-in; account verification and template approval take real time and
  can be rejected. Design for it (Phase B), don't promise launch dates on it.
- **Cost.** LLM calls, email/WhatsApp messaging, and hosting are small at
  pilot scale but not zero. Track cost per student per month [measure];
  rate-limit the agent; cache guidance answers. No feature ships that
  Lleyton can't afford to keep running for the pilot.
- **F-1/CPT considerations.** Building and piloting StayValid as a student
  project is one thing; charging money, forming a business, or taking
  outside investment is another and can affect F-1 status. **Flag for a DSO
  check before any monetization or formalization** — this roadmap does not
  give legal advice, and neither does StayValid.
- **Trust.** One wrong date or one leaked detail ends the pilot. Hence:
  deterministic math, evals in CI, backups restore-tested, safety gate
  before invites, honest metrics only.

## Build weighting

StayValid is the flagship: **daily builds run ~2:1 StayValid : RelayPost**
until the Phase C live demo is up, then rebalance by JD value. Within
StayValid, phases run in order A → F; a phase's definition of done must be
met before the next phase's features start (small fixes/polish excepted).
Each session: one feature, tests green, README/demo/bank updated, commit,
BUILD-LOG entry naming the phase and session.

## First five build sessions (queued)

1. **A1 — Agent tool API:** typed tools over documents/status/guidance
   services + unit tests (no LLM yet).
2. **A2 — Chat endpoint:** tool-calling loop + guardrail system prompt +
   document-number refusal detector, with tests.
3. **A3 — DSO escalation + chat UI panel** with starter questions and
   visible disclaimer.
4. **A4 — Eval dataset:** 50+ questions with known answers (date math,
   refusal, escalation, guidance), runner script.
5. **A5 — Evals in CI:** pass-rate reporting, README publishes the honest
   number, failures block merge.

Then Phase B: email notifier → scheduler → Redis queue → preferences →
WhatsApp design doc.
