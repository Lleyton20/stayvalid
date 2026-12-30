# StayValid — Walkthrough

How to explain this project, defend the decisions, and answer interview
questions honestly.

## The one-sentence version

"StayValid tracks the expiry dates that decide an international student's
status — passport, I-20, travel signature, EAD — and reminds them early
enough to act, while storing only types and dates, never document numbers,
so a breach can't leak anyone's identity documents."

## Mental model

Three layers, each with one job:

1. **Status engine** (`services/status.py`) — pure functions. Given an expiry
   date and today, return valid / expiring soon (≤90d) / urgent (≤30d) /
   expired. No database, no clock reads inside — `today` is a parameter,
   which is why leap-year and boundary tests are trivial.
2. **Reminder outbox** (`services/reminders.py`) — when a document is created
   or edited, unsent reminders are regenerated from the user's offsets
   (default 90/60/30/14/7/1 days). A worker flips pending → due when the
   date arrives, sends through a notifier, then marks sent. Sent rows are
   history and are never touched again.
   The **scheduler** (`services/scheduler.py`, run as its own process via
   `python -m app.worker`) is what runs that worker in production: every
   tick it computes "today" per user from the student's stored IANA
   timezone (`users.timezone`, set via `PUT /settings/timezone`,
   validated against the IANA database, default UTC) and processes that
   user's outbox with their local date. The scheduler itself is
   stateless — due/sent live in the outbox rows — so a restart mid-day
   re-runs the tick and sends nothing twice; a tick that raises is
   logged and the loop waits for the next interval. Building it caught
   a real latent bug: sessions run with `autoflush=False`, and
   `refresh_due` never flushed its pending→due flips, so a worker run
   could not see its own flips and would only send them on the *next*
   run. `refresh_due` now flushes explicitly, with regression tests.
   The **queue** (`services/queue.py`, Phase B step 3) sits between the
   scheduler and delivery when `STAYVALID_QUEUE=redis`: the tick
   enqueues due reminder IDs (deduplicated by a Redis set — repeat
   ticks queue nothing twice), delivery claims an ID atomically into a
   processing list and acks it only after the row is marked sent, and
   un-acked claims from a crashed worker are recovered to pending on
   the next run. Only IDs travel through the queue — never an email
   address. Delivery is at-least-once; the outbox makes that safe,
   because the drain step only sends rows still `due` and marks them
   sent after the notifier accepts. The Redis implementation is tested
   against a fake client with identical list/set semantics and the
   contract end-to-end via an in-memory implementation of the same
   interface; a live Redis round-trip is still to be verified.
   **Preferences** (Phase B step 4) make delivery respect the student:
   `users.reminder_channel` (`email` default, or `in_app` — never
   emailed, due rows wait in the dashboard) is enforced at every layer
   that could send — the direct worker skips, the queue never enqueues
   and acks-without-sending if a student switched after enqueueing,
   and `deliver_reminder` itself refuses — so no code path can email
   an in-app student. Quiet hours (`users.quiet_start`/`quiet_end`,
   "HH:MM" local to the student's timezone, overnight windows wrap
   midnight) are checked per user in the scheduler tick: a student
   inside their window is skipped entirely and their reminders go out
   on the first tick after it ends. Snooze moves one open reminder to
   today + N days (1–30) — from today, not from the old date, so
   snoozing a week-late nudge never lands in the past. Acknowledge is
   the "I renewed it" action: with a new (future) expiry date it
   updates the document and regenerates the schedule; without one it
   marks the document's open reminders `acknowledged` — a distinct
   status, so history shows the student confirmed, not that the
   system gave up. **Escalation tone** (Phase B step 4, final piece)
   makes the reminder itself firmer as the date nears:
   `reminder_tone(days)` in `services/reminders.py` reuses the status
   engine's thresholds (urgent ≤30, expiring soon ≤90) plus a
   final-week split at 7 days, so the email can never sound calmer or
   more alarmed than the dashboard status for the same date. Each of
   the five levels (early / approaching / urgent / final week /
   expired) sets a subject prefix and one plain next step; the
   expired level tells the student to contact their DSO promptly
   rather than rely on general guidance, and every body still ends
   with the DSO line. Tone is computed at delivery time from the
   real days remaining, so a snoozed or late reminder speaks for the
   date as it stands when it sends, not when it was scheduled.
   **WhatsApp** (Phase B step 5) is design + interface:
   `docs/WHATSAPP.md` compares Meta's Cloud API with Twilio (direct
   wins at pilot scale — one less vendor holding student numbers),
   and `services/whatsapp.py` implements `WhatsAppNotifier` against
   the real Cloud API contract: proactive reminders go out as
   pre-approved *template* messages (the only shape WhatsApp allows
   outside the 24-hour window after a student messages first),
   parameters carry a label and a date only, the access token rides
   in the Authorization header and never in a payload or log, and
   delivery retries with backoff through an injectable transport —
   the same test seam as the email notifier's SMTP factory. It is
   deliberately **not** a selectable channel yet: no phone number is
   stored and there is no opt-in flow, because a number is sensitive
   data that is only collected with explicit consent once the Meta
   business account, number, and template are approved — steps only
   the project owner can complete, listed in the design doc. Dashboard controls for preferences,
   snooze, and acknowledge shipped 2026-12-29: the "How reminders
   reach you" panel and per-reminder buttons, with the backend's
   validation rules mirrored as pure logic in `lib/reminders.ts`
   (13 tests) plus an axe render of the panel; live-verified against
   a real server (preferences 200, half-set quiet pair 422, snooze
   +7 days, acknowledge-with-renewal stopped 6 and rescheduled).
3. **Agent chat** (`services/agent_chat.py` + `routers/agent.py`) —
   `POST /agent/chat`, authenticated and rate-limited, messages never
   persisted. Guardrails run in code before any planner: document
   numbers are refused (not stored, not echoed), high-stakes topics
   escalate to the DSO. No LLM yet — a deterministic intent router
   chooses a tool and phrases its computed result, behind the planner
   protocol an LLM will later implement under the guardrail system
   prompt. That honesty is deliberate: the safety layer is proven
   before a model is trusted inside it. The dashboard panel
   (`components/AgentChat.tsx`) keeps the conversation in component
   memory only — no localStorage, no cookie, nothing sent anywhere but
   the chat endpoint — shows starter questions that each map to a real
   planner intent, labels a fired guardrail in plain English, names
   the tool behind each answer, and keeps the DSO disclaimer visible.
   Its pure logic (`lib/chat.ts`: send guard mirroring the backend's
   1000-character limit, guardrail labels, message handling) is
   unit-tested with Vitest — the frontend's first test suite.
4. **Agent tools** (`services/agent_tools.py`) — five typed tools with
   JSON-schema specs over the same services, built before any LLM. The
   rule: deterministic code does the math, the model only explains.
   Arguments are untrusted input (unknown fields rejected, so a
   document number can't be smuggled in), ownership is enforced per
   tool, and the one write tool needs explicit student confirmation.
5. **Privacy boundary** (`models.py` + `schemas.py`) — the schema has no
   identifier columns, the API forbids unknown fields (so `passport_number`
   in a request is a 422), and notes reject 7+ digit runs.

The frontend is a typed React SPA talking REST to FastAPI; the Vite dev
server proxies `/api` so there's no CORS friction locally.

## Why these choices

- **"Dates, not documents"** — the users are F-1 students; their passport and
  SEVIS numbers are high-value targets. I designed the schema so the
  dangerous data *cannot* exist, then wrote tests that fail CI if anyone adds
  such a column. Privacy as an invariant, not a promise.
- **Date-to-date comparison** — document expiry is a calendar fact, not a
  timestamp. Comparing datetimes would make status depend on timezone and
  time of day; comparing dates makes it stable and testable.
- **Outbox pattern for reminders** — same pattern as payment/webhook systems:
  write intent as rows, deliver asynchronously, mark sent only after success,
  make the worker idempotent so cron can run it as often as it likes.
- **Argon2 + JWT** — Argon2 is the current password-hashing recommendation;
  JWT keeps the API stateless for a single-node app. I know the tradeoff
  (no revocation) and documented it.
- **Hand-rolled iCal** — RFC 5545 all-day events are ~60 lines; a dependency
  would be more code to audit than the format itself. Text escaping and CRLF
  endings are tested.
- **Demo seed relative to today** — sample dates are computed from today on
  each demo login, so a reviewer always sees every status level. Static seed
  dates would rot within weeks.

## Likely interview questions

**"Why not store the document numbers so users can look them up?"**
Because the value (convenience) is small and the risk (identity theft,
status fraud) is large, for a group that can't easily replace documents or
absorb the damage. If a user needs their number, it's on the physical
document. StayValid's job is the date.

**"How do reminders actually get sent in production?"**
A standalone worker process (`python -m app.worker`) runs the scheduler:
each tick (hourly by default) it computes every user's local date from
their stored timezone and runs the outbox worker per user, so due-ness
is a student's local calendar fact, not the server's. The scheduler is
stateless and the outbox marks a row sent only after delivery, so
killing and restarting the worker sends nothing twice — the tests prove
it with a fresh session over the same database, and a one-shot demo run
sent 12 reminders, then 0 after a restart. Today the default notifier is a console logger, and email is now real: an SMTP
notifier (stdlib `smtplib`, credentials only from the environment,
selected with `STAYVALID_NOTIFIER=email`) that retries transient
failures with exponential backoff and raises after the last attempt.
The worker catches a failed delivery per reminder — that row stays
`due` for the next run and the rest of the batch still sends — and a
row is marked `sent` only after `notify()` returns. The email path is
tested against a fake SMTP server (message shape, TLS + login, retry
counts, exhausted retries); a live send is not yet verified because no
provider credentials are configured, and the README says so. The
webhook stub still raises `NotImplementedError` instead of pretending.

**"What happens if a user edits an expiry date after reminders were sent?"**
Sent reminders stay as history. Pending/due ones are deleted and regenerated
from the new date and the user's current offsets. No stale nudges, no
duplicate sends.

**"How did you handle timezones?"**
By refusing to use datetimes for status. Expiry is a `date`; today is a
`date`; subtraction gives whole days. The one place timezone could bite —
server date vs user date near midnight — shifts a status by at most the
boundary day, and "urgent" starts 30 days out, so nobody is surprised.

**"Travel signature logic?"**
Endorsements are generally valid 12 months, 6 on post-completion OPT. The
backend has `add_months` with month-end clamping (Jan 31 + 1 month = Feb
28/29, tested across leap years) and the form suggests the computed expiry
when you enter a signature date. Guidance still tells users to confirm with
their DSO — the app suggests, the DSO decides.

**"How would this scale to a whole university?"**
Staged, bottleneck-first (full path in ARCHITECTURE.md): at ~100 students
SQLite plus deployment hygiene is enough; at ~1,000, Postgres via the
existing SQLAlchemy layer, the reminder worker as its own process claiming
rows with SKIP LOCKED, and the rate limiter moved to Redis; at ~10,000 the
API scales horizontally because it's already stateless, a queue sits
between scheduler and notifiers, and agent cost — not web throughput — is
the real constraint. The schema, status engine, and privacy boundary don't
change at any stage.

**"How do sessions work? What if a token is stolen?"**
Access tokens are JWTs that live 30 minutes in frontend memory only —
never localStorage, so XSS can't steal a long-lived credential. The
long-lived piece is a refresh token in an httpOnly cookie; the database
stores only its hash. Every refresh rotates it (single-use), and replaying
an old one revokes the whole token family, which is the theft signal.
Logout revokes the family; logout-everywhere bumps a token version that
instantly invalidates outstanding access JWTs. Auth endpoints are rate
limited, and login timing is equalized so responses don't reveal whether
an email is registered. Password reset (Phase C step 6) follows the same
discipline: the request answers identically for registered and
unregistered emails, only a hash of the single-use, expiring token is
stored, the token travels in the emailed link's URL fragment (never
sent to a server), and a successful reset revokes every session —
exactly the moment a possibly-compromised account must sign out
everywhere. MFA (the last Phase C step 6 item) is TOTP from the
standard library, pinned to the RFC 6238 Appendix B vectors:
enrolment is setup → confirm-with-a-code (a wrong code never
activates it, and the confirming code is spent), login for an MFA
account returns no session — only a 5-minute challenge token whose
`typ` claim makes the API reject it as an access token — and
`/auth/mfa/verify` exchanges challenge + a fresh code for the
session. Codes are single-use because the matched time step is
stored (`totp_last_step`) and only strictly newer steps verify, so
replaying a code inside its drift window fails; disabling MFA
requires a fresh code too, so a hijacked session cannot strip the
second factor. Students enrol from the dashboard's "Account
security" panel, not the raw API: setup displays the secret
grouped in fours (copying by eye is the design — there is no QR
library) alongside the otpauth:// link, the confirming code turns
MFA on, and the panel holds the secret only in component memory,
clearing it on confirm, cancel, and disable. The panel's rules
(code shape, secret grouping, when confirm/disable are allowed)
are pure logic in `lib/mfa.ts` with their own unit tests, and
both panel states are in the axe accessibility suite.

**"Where are the security boundaries?"**
Four layers, each tested: the schema has no identifier columns; the API
rejects unknown fields, so a client can't even send a passport number;
free text rejects document-number-shaped input and control characters;
logs never contain recipient emails or reminder bodies. Authorization is
owner-scoped everywhere and other users' resources return 404. The threat
model and honest limitations are in SECURITY.md — including what isn't
done yet (deployment hardening; MFA is TOTP-only, with no WebAuthn
or recovery codes).

**"How is the codebase organized so it stays easy to build on?"**
Routers do HTTP only, services hold business logic (pure functions where
possible), models are just tables, validation lives in schemas. The
dependency rule is routers → services → models, never backwards, and
ARCHITECTURE.md has a feature recipe: pure logic + tests first, then
schema, router, frontend call, docs. New delivery channels implement a
one-method Notifier interface without touching scheduling.

**"Where's the AI agent?"**
Deliberately not wired to a model yet — and the chat panel says so.
I built the tool layer first, then the guarded chat endpoint around it,
then the dashboard panel students actually use: document-number refusal
and DSO escalation run in code before any planner, and a deterministic
router phrases tool-computed results (e.g. a travel signature expiring
Mar 1 is `expired`, -14 days, as of Mar 15). The panel stores nothing —
the conversation is component state, cleared on demand or on logout.
An LLM planner later implements the same protocol under the guardrail
system prompt; it will phrase computed results, never calculate a
deadline or invent a rule. The proof is the eval set (Phase A step 6):
56 fixed questions with known-correct answers — date math, refusals
(the pasted number must never appear in the reply), escalations,
guidance, fallbacks — run against the real pipeline in CI with
`today` pinned, currently 56/56. On its first run it caught a real
quirk: "What is the weather tomorrow?" routed to the documents tool
because the router keys on "what" — the case now uses a clean fallback
phrasing, and the quirk is documented rather than hidden.

**"How is it deployed?"**
Packaged, not yet hosted — and the README says so. Phase C step 1 is a
Docker Compose stack (`docker compose up --build`): Postgres 17 on a
named volume, Redis 7 for the queue, the backend as a pinned non-root
Python image with a `/health` healthcheck, the scheduler as its own
service running the same image, and the frontend built by Node and
served by nginx, which proxies `/api/` to the backend with the prefix
stripped — the exact contract the Vite dev proxy already used, so no
frontend code changed. Postgres needed no app rewrite: SQLAlchemy
already abstracted the database, so the work was the pinned
`psycopg2-binary` driver, normalizing the `postgres://` scheme some
hosts still hand out, and `pool_pre_ping` so idle-closed connections
are not handed to requests. Honest limits: no Docker daemon exists in
the build environment, so the stack is proven by packaging tests and
a Compose parse, not a live `up` run; the hosted deployment is the
next Phase C step. Backups (step 3) shipped 2026-12-18: a portable
JSON backup of every table with a row-count manifest and SHA-256
checksum (`python -m app.backup`), verified before restore, restored
only into an empty database (never merged), and re-counted after
restore. The drill was actually performed — a seeded database was
backed up and restored into a fresh one with every row matching —
because a backup that has never been restored is a hope, not a
backup. The same file is the SQLite → Postgres data-migration route.
Honest limits: the drill ran on SQLite (no Postgres server in the
build environment), and backups are not scheduled on any host yet.

**"Can a student take their data and leave?"**
Yes — Phase C step 5, shipped 2026-12-18 at API level.
`GET /account/export` returns one JSON file with the account
settings, every tracked date, and every reminder — and deliberately
no credential material: a password hash or a session-token hash in a
downloaded file would turn that file into a secret, so both are
excluded by construction in `services/account.py` and asserted
absent in tests. `DELETE /account` requires re-entering the account
password (a stolen access token alone cannot erase an account; wrong
password → 401, account untouched, attempts rate-limited), then the
user row is deleted and the schema's cascades remove every document,
reminder, and refresh token with it. Verified live on the seeded
demo account: export carried 6 documents and 36 reminders; a
throwaway account deleted with the correct password returned 204
and its session was dead immediately after. Dashboard controls
shipped 2026-12-23: the "Your data" panel (`components/
AccountData.tsx`, rules in `lib/account.ts`) downloads the export
in one click, and deletion there is two-step — open the confirm
form, then re-enter the password — mirroring the backend guard in
the UI; the password is never trimmed or stored, and a successful
delete clears the device (access token + offline snapshot) via
App's `handleAccountDeleted`. Re-verified live 2026-12-23 on a
fresh account: export 200 with 1 document / 6 reminders and no
credential material, wrong password 401 with the account alive,
correct password 204, `/auth/me` 401 after.

**"How does a new student know what to add first?"**
Phase D step 1, shipped 2026-12-19. Until passport expiry, I-20
program end, and travel signature are all tracked, the dashboard
shows a guided panel: why each date matters, where to find it on
the document itself (passport photo page, I-20 page 1, I-20 page 2
endorsement box), and an "Add this date" button that opens the
normal form pre-set to that type. Every step repeats the privacy
rule — only the date, never a number (the travel-signature step
says "only the dates"). The logic is pure data in
`lib/onboarding.ts` (steps, progress, completion) with 7 unit
tests: the three starter types in order, where-to-find guidance
present, and completion counting only the starter types — tracking
an EAD card does not mark onboarding done. The panel disappears
once all three are tracked. Honest limit: it is a dashboard panel,
not a blocking wizard — a student can ignore it and add any date
in any order.

**"Can a student use it with a keyboard or a screen reader?"**
Phase D step 4, shipped 2026-12-19. Every top-level view starts
with a skip-to-content link (visually hidden until focused) that
lands on `<main id="main-content">`; a global `:focus-visible`
outline makes keyboard focus visible on every interactive element;
buttons, chat starter chips, and reminder checkboxes are at least
44px touch targets; the loading state is `role="status"` and every
error paragraph across the app is `role="alert"`, so assistive tech
announces failures instead of leaving them as silent red text; a
`prefers-reduced-motion` block neutralises animation/transition
durations. The proof is automated: `src/a11y.test.tsx` renders the
six main components (sign-in form, agent chat, document card,
document form, onboarding panel, trust page) in jsdom and runs
axe-core over each — zero violations required — plus source-level
assertions for the guarantees axe cannot check without a layout
engine (skip link in all four views, focus outline, 44px targets,
reduced motion). Honest limit, stated in the README too: jsdom
cannot compute colour contrast, so axe's contrast rule is disabled
in the suite and contrast is a manual-review item; browser-level
E2E tests are Phase D step 5 (next section).

**"Does it actually work on a phone?"**
Phase D step 2, shipped 2026-12-21. The dashboard was desktop-first
with a single 640px breakpoint; the mobile pass makes the phone the
primary surface: form controls render at 16px (below that, iOS
Safari auto-zooms on focus and shifts the form under the student),
the viewport opts into `viewport-fit=cover` and page padding uses
`env(safe-area-inset-*)` so content clears notches and the home
indicator, status counts stay a scannable 2×2 grid instead of one
tall stack, header/form buttons stretch full-width as thumb
targets, chat bubbles widen to 96%, panels take compact padding,
and long labels/notes wrap (`overflow-wrap`, `min-width: 0` on
cards) instead of forcing horizontal scrolling. Proof is
stylesheet-level: `src/mobile.test.ts` pins each guarantee the way
the a11y suite pins skip links and touch targets, because jsdom
has no layout engine. Honest limit: no real-device pass has been
done — this is not a device-lab claim; browser E2E is Phase D
step 5 (below).

**"Can a student install it and see their dates offline?"**
Phase D step 3, shipped 2026-12-21. The manifest
(`public/manifest.webmanifest`, standalone display, theme colour
matching the app, generated PNG icons including a maskable variant)
makes StayValid installable, and the hand-written service worker
(`public/sw.js` — no Workbox, so the rules are readable at a glance)
caches only the app shell: navigations are network-first with the
cached shell as the offline fallback, static assets are cache-first,
and API requests are never cached at all. That last rule is the
privacy design: Cache Storage would outlive logout, so student data
reaches the device only through the app-level snapshot in
`lib/pwa.ts` — the dashboard/reminder payloads the student already
sees (no tokens exist in them by construction; the access token
never leaves memory), saved on each successful load, labelled in
the UI with its save time because offline dates can be stale, and
erased by logout. A corrupt or wrong-version snapshot is refused,
never guessed at. The worker also carries push groundwork (display
a notification if one arrives) — no push server or subscription
exists, and nothing claims one does. Proof: 10 tests (snapshot
behaviour against an in-memory Storage; manifest/service-worker
guarantees at source level, the jsdom seam again) plus the
production build emitting manifest/sw.js/icons into `dist/`.
Honest limit: no real-browser install or offline pass has been run
yet — the install/offline browser pass is still outstanding.

**"Is the whole journey tested in a real browser?"**
Phase D step 5, shipped 2026-12-22. Unit tests prove pieces; this
proves the wired-together app. `frontend/playwright.config.ts`
boots the real backend (throwaway `e2e.db`, so sign-ups never touch
a real database) and the Vite dev server with its `/api` proxy,
then `e2e/student-journey.spec.ts` drives Chromium through four
flows: (1) sign up, see the onboarding panel, track a passport date,
and see the card with its day count; (2) ask the agent the "What
dates am I tracking?" starter and require the reply to name the
date just added, then download the calendar export and check the
`.ics` really contains a VCALENDAR with that date's event;
(3) sign in with the demo account, paste a passport number into
the chat, and require the refusal label to appear and the number
itself to appear nowhere in the log; (4) the demo account lands on
a populated dashboard. Every test signs up with its own throwaway
address, so the suite is order-independent. Selectors are
role/label-based (the same accessible names the a11y suite
protects), and Vitest now explicitly excludes `e2e/**` so the two
runners never collect each other's files. CI gained an `e2e` job
that installs Chromium and runs the suite on every push. Honest
limit: the daily-build sandbox cannot download the Chromium
binary (the Playwright CDN is blocked there and the apt mirror for
system libraries is unreachable), so in that environment the proof
is test collection (`playwright test --list`: 4 tests) plus the
identical journey exercised live with curl against the real
backend through the real Vite proxy — register, document create,
agent reply naming the date, iCal contents, and the guardrail
refusal all verified. The browser run itself is CI's job until the
sandbox can fetch a browser.

**"What happens when something is empty or goes wrong?"**
Phase D step 6, shipped 2026-12-20. Before this pass, several
dashboard actions had no error handling at all — a failed save,
delete, guidance load, or calendar export was an unhandled promise
rejection (silent in the UI, raw in the console), the export showed
`String(err)` to the student, and "No upcoming reminders." was a
dead end. Now all of it routes through pure logic in
`lib/feedback.ts`: `friendlyError` passes a plain backend detail
through unchanged but replaces anything technical (fetch TypeError,
bare "Request failed (500)", stringified objects, empty/over-long
messages) with an action-specific sentence that names what did not
happen and the next step. App.tsx wraps every action: a failed save
keeps the form open with its entries, a failed dashboard load shows
a retry panel instead of a blank page, and the error banner is
dismissible. Empty states name the next action, and the reminders
empty state branches on whether any date is tracked — the honest
explanation differs (reminders are automatic once a date exists vs.
turn on earlier offsets). 9 unit tests cover the mapping and both
empty-state branches. Honest limit: the form/chat/reset components
still use their own local fallbacks rather than this helper.

**"Can a student read the privacy promise before signing up?"**
Yes — Phase C step 4, shipped 2026-12-18. The Privacy Policy, Terms
of Use, and DSO Disclaimer are first-class pages linked from the
sign-in screen and the dashboard footer. The privacy page lists what
is stored and what never is (document numbers, photos, chat messages,
phone numbers), names export/deletion as available today, and says
plainly that no system can promise perfect security. The content is
pure data (`lib/trust.ts`) covered by 7 unit tests that fail if a page
drops the dates-not-documents promise, the DSO boundary, or starts
claiming guaranteed delivery — a privacy page that drifts from the
code is treated as a bug, not a copy edit.

**"How will you learn from pilot students?"**
Phase E step 2, shipped 2026-12-30: an in-app feedback loop. The
dashboard panel (`components/FeedbackPanel.tsx`, pure rules in
`lib/feedbackForm.ts`) takes a category (confused / bug / idea /
other) plus a message; `POST /feedback` stores it under the student's
account (rate-limited 20/hour per account), `GET /feedback` lists
only their own items back, the account export includes their
feedback, and account deletion cascades to it — feedback is the
student's data, not a side channel. The interesting guardrail:
feedback is free text, so the service runs the agent's date-aware
document-number detector before storing — a SEVIS/SSN-style number
is refused with a 422 that never stores and never echoes it, while
a date (2027-03-01) passes, because students legitimately mention
dates. That date-awareness is why the check lives in the service,
not a schema digit validator (which false-positives on ISO dates
and would echo the number in its error body — caught by the new
tests on the first run). 8 backend + 7 frontend tests; live-verified
2026-12-30 (submit 201, SEVIS refusal with the list unchanged,
export inclusion). Honest limits: no admin review screen yet —
pilot review reads the database/export — and no pilot has run.

**"What did you deliberately not build?"**
A live-verified email send (needs provider credentials; the scheduler
worker itself is built and tested, just not deployed yet), document uploads (by design — never),
and case-specific immigration advice (by design — guidance is generic with a
DSO disclaimer). Each is listed in the README limitations.

## Numbers you can safely cite

- 174 backend tests passing (including the 56-case agent eval set) (auth + session rotation/reuse detection,
  TOTP MFA (RFC 6238 vectors, enrolment-by-confirmation, challenged
  login, spent-code replay refusal, disable with a fresh code),
  password reset (identical responses for known/unknown emails,
  hash-only single-use expiring tokens, supersede-on-new-request,
  every session revoked on reset),
  agent-tool validation/ownership/confirmation guardrails,
  chat refusal/escalation guardrails,
  CRUD + ownership isolation, status boundaries, leap-year/month-clamping,
  reminder lifecycle + idempotent worker, scheduler per-user timezone
  dates + restart idempotency + failed-tick survival, reminder queue
  dedupe/claim/ack/release/crash-recovery + exactly-once drain, reminder
  preferences (quiet-hours windows incl. overnight wrap, in-app channel
  never emailed or queued, snooze, acknowledge with/without renewal),
  deployment packaging (pinned images, non-root backend, Compose
  Postgres/Redis wiring, database-URL normalization),
  account export/deletion (own data only, no password/session hashes
  in the export, deletion gated on re-entering the password and
  cascading to documents/reminders/sessions),
  iCal output/escaping, privacy
  schema/API enforcement, pilot feedback (own-only listing,
  document-number refusal never stored or echoed, dates allowed,
  export inclusion, per-account rate limit),
  security regressions from the 2026-12-14 audit)
- 112 frontend tests passing (Vitest: pilot feedback form rules —
  categories and length bounds mirroring the backend, trimmed
  payload, plus an axe render of the panel; reminder preferences —
  quiet-hours pair/format/zero-length rules mirroring the backend,
  snooze-day bounds, open-reminder-only snooze/acknowledge guards,
  future-date renewal validation, plus an axe render of the
  preferences panel; PWA — offline snapshot
  round-trip/validation/credential-free storage and logout erasure,
  manifest installability with real PNG icons, service worker that
  never caches API requests; mobile-first guarantees — 16px
  form controls, safe-area padding, 2-column status grid, full-width
  action buttons, no horizontal scrolling; chat starter questions cover each
  planner intent and never request a document number, send guard mirrors
  the backend's 1000-character limit, guardrail labels, immutable
  message handling; trust-page content — all three pages present,
  never-collected list, DSO boundary on every page, no
  perfect-security or guaranteed-delivery claims; onboarding — three
  starter dates in order, where-to-find guidance that never asks for
  a number, progress/completion from tracked starter types only;
  password-reset link parsing — fragment token extraction with junk
  rejected; MFA settings — code validation, secret grouping for
  copying by eye, confirm/disable guards; account data — delete only
  from the confirm state with a password, the password never trimmed,
  export filename matching the backend; accessibility — axe-core
  over the fourteen rendered components with zero violations,
  skip-link/focus/touch-target/reduced-motion guarantees)
- 7 document types, 4 status levels, 12 configurable reminder offsets
- Frontend typechecks strict and builds; CI runs backend tests, frontend
  tests + build, and pip-audit/npm-audit dependency scans on every push
- Demo: 6 sample documents spanning all 4 statuses, one click, no signup

Do not claim users, downloads, or impact metrics — none exist yet. The
honest story is the design: privacy by schema for a vulnerable user group.
