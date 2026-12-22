# StayValid Security

StayValid holds expiry dates for a vulnerable group — international
students whose status depends on those dates. The security design starts
from data minimization: **the most sensitive data (document numbers,
SEVIS IDs, photos) is never collected**, so it cannot leak. What remains
(emails, password hashes, dates) is protected as described here.

This document states what was audited, what was fixed, and what remains
planned. It does not claim the system is free of vulnerabilities — no
honest document can. It claims a defined scope, current mitigations,
and a process.

## Reporting a vulnerability

Email the maintainer (placeholder — set a real address before public
launch: `security@stayvalid.example`) with a description and steps to
reproduce. Please do not access other students' data while testing.
Reports are acknowledged within a few days; fixes for confirmed issues
ship before public disclosure.

## Practices in place

- **Passwords**: Argon2 hashing; 10+ characters; common-password
  denylist; login timing equalized against user enumeration.
- **Sessions**: 30-minute access JWTs in frontend memory only;
  rotating, single-use refresh tokens in an httpOnly cookie with
  hash-only storage, reuse detection (family revocation), logout and
  logout-everywhere revocation. See ARCHITECTURE.md "Auth flow".
- **Password reset**: request responses are identical for registered
  and unregistered emails (timing equalized, rate-limited per IP and
  per email); tokens are hash-only, single-use, expiring (1 hour by
  default), superseded by a newer request, and carried in the emailed
  link's URL fragment so they never reach server logs; a successful
  reset revokes every session.
- **MFA**: optional TOTP (RFC 6238, standard library only, pinned to
  the RFC test vectors). Enrolment activates only on confirmation
  with a valid code, and that code is spent; login returns a
  5-minute single-purpose challenge (never usable as an access
  token) exchanged with a fresh code; codes are single-use via a
  spent-step marker; verify/disable attempts are rate-limited per
  account, and disabling requires a fresh code.
- **Rate limiting**: login/register/demo/refresh throttled per IP (and
  per account for login) with `429 + Retry-After`.
- **Authorization**: every resource scoped by owner; other users'
  resources return 404. Ownership isolation is tested.
- **Input validation**: strict schemas (unknown fields rejected),
  document-number smuggling checks on free text, control-character
  rejection, per-user document cap, parameterized ORM queries only.
- **Browser protections**: explicit CORS origins, security headers
  (nosniff, frame denial, CSP `default-src 'none'` on the API,
  self-only CSP on the frontend), HSTS in production, OpenAPI docs
  disabled in production.
- **Secrets**: environment-managed; production refuses to start with
  the development secret or wildcard CORS; demo account off by default
  in production.
- **Dependencies**: pinned versions; CI runs `pip-audit` (blocking)
  and `npm audit --omit=dev` on every push.
- **Logs**: reminder logs never contain recipient emails or message
  bodies.
- **Tests**: security regression suite (`backend/tests/test_security.py`)
  pins audit findings; privacy suite fails CI if identifier fields appear.

## Threat model

**Assets**: account credentials (hashes), session tokens, student
emails, document expiry dates, reminder integrity (a suppressed or
wrong reminder can cost a student their status), service availability
near deadlines.

**Attackers**: credential stuffers; account enumerators; a malicious
authenticated user probing other students' data (IDOR); XSS/CSRF from
third-party pages; a thief with a stolen refresh cookie; scrapers
abusing the demo account; future prompt-injection against the agent
layer (ROADMAP Phase A).

| Abuse case | Mitigation now | Planned |
|---|---|---|
| Credential stuffing | Argon2, rate limits, common-password denylist, optional TOTP MFA | Breached-password check |
| User enumeration | Timing-equalized login, generic errors | — (register 409 accepted tradeoff) |
| IDOR / cross-user access | Owner scoping + 404, tested | — |
| Session theft (XSS) | Access token in memory, 30-min life; refresh httpOnly; CSP | — |
| Refresh-token theft/replay | Single-use rotation, family revocation on reuse | Anomaly alerts |
| CSRF on cookie endpoints | SameSite=Lax + required custom header (preflight) | — |
| Document-number smuggling | Schema absence, strict API, digit-run checks | Agent chat refusal detector (Phase A) |
| Reminder spam / worker abuse | Worker endpoint scoped to caller; idempotent outbox | Queue + per-user send caps (Phase B) |
| Demo abuse | Off by default in production, rate-limited | Read-only demo data (Phase C) |
| Prompt injection (agent) | n/a yet — deterministic tools, no stored chat by default | Refusal/escalation evals in CI (Phase A) |
| Dependency compromise | Pinned deps, pip-audit + npm audit in CI | Dependabot auto-updates |

## Audit history

- **2026-12-14 — full code audit + hardening pass.** Scope: auth/session
  handling, authorization on every endpoint, validation, injection
  (SQL/XSS/iCal), CORS/headers, rate limiting, secrets/config, error
  leakage, demo-account risk, dependency vulnerabilities
  (`pip-audit`: no known vulnerabilities in pinned backend deps;
  `npm audit` runs in CI). Critical/high findings fixed same pass:
  development-secret fallback in production, 7-day irrevocable JWTs in
  localStorage, missing auth rate limits, reminder worker triggerable
  across users. Regression tests added for each.

## Known limitations (honest list)

- Password reset exists (Phase C step 6) but inherits the email
  caveat: with the console mailer the link is printed locally
  (development/demo only — the console mailer refuses in
  production); a live reset email needs SMTP configured. Reset
  tokens are hash-only, single-use, expiring, and superseded by a
  newer request, and a successful reset revokes every session.
- Rate limiting is per-process; multi-instance deployments need the
  Redis move described in ARCHITECTURE.md.
- MFA is TOTP-only (RFC 6238, enrolment by confirmation, single-use
  codes, challenged login): no WebAuthn, no recovery codes, and
  TOTP secrets are not encrypted at rest. Email verification is not
  yet required at registration.
- Demo account is a shared, mutable account — development/demo only,
  disabled by default in production.
- Backups, HTTPS, and deployment hardening land with ROADMAP Phase C;
  until then StayValid is not a production service for real students.
