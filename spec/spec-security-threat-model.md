# Security Threat Model — Savoure

## 1. Purpose and relationship to other specifications

This document records what can be harmed, who may attempt it, where trust changes, concrete abuse scenarios, required mitigations, verification evidence, and residual risks. It complements [spec-security-infra.md](spec-security-infra.md), which defines the concrete controls, and the relevant feature specifications. It must not duplicate those controls: link to their acceptance criteria and record whether each threat is actually mitigated and verified.

This is a working threat model, not a penetration-test report, certification, or claim that Savoure is secure. The initial observations below come from a limited source review and must be confirmed during the later full-project security audit.

## 2. System assets

Protect at least:

- Superadmin and Tech-Admin credentials, MFA factors, sessions, and recovery paths;
- staff and guest accounts, role assignments, contact details, and profile images;
- reservation records, guest email/phone, special requests, confirmation and management links, and reservation history;
- contact messages and newsletter subscriber data;
- menu and published/unpublished content, translation/API credentials, and uploaded images;
- database contents, logs, audit records, backups, Railway secrets, persistent media, and production availability;
- integrity of role permissions, table allocation, reservation state, and privileged actions.

## 3. Actors and trust boundaries

### Actors

- Anonymous internet visitor, including automated abuse and opportunistic attackers.
- Registered guest controlling their own account and reservation links.
- Staff member using only the permissions of their assigned role.
- Tech-Admin with broad technical administration rights, explicitly unable to affect the Superadmin account.
- The single Superadmin/owner.
- External services: email provider, translation provider, hosting/platform, and any configured operational alert service.
- A person with access to a deployment account, database, backup, or source repository.

### Boundaries

1. Browser and public internet → Django routes and forms.
2. Guest/staff session or signed capability link → protected reservation/account operations.
3. Staff Portal → role-guarded application actions; `/backstage/` → privileged Django Admin actions.
4. Django application → PostgreSQL, persistent media, console/platform logs, scheduled jobs.
5. Django application → email, translation, and operational alert providers.
6. Production data → backups, exports, developer workstations, and support/audit access.

Validate data, authorization, and trust at each boundary; client-side controls and hidden UI elements do not enforce security.

## 4. Threat register

Initial priority is a triage aid, not a computed risk score. `Observed` describes a source-code review only. `Unknown` means deployment configuration or runtime evidence was not inspected. A control remains **Specified** until implemented and **Verified** only after suitable evidence is recorded, as defined in `spec-security-infra.md`.

| ID / priority | Threat scenario and affected assets | Current observation | Required treatment and verification |
|---|---|---|---|
| T-01 / Critical | Stolen or guessed privileged password, credential stuffing, session theft, or MFA recovery abuse leads to `/backstage/` takeover. Affects all data and administrative actions. | Password validators and secure production cookies are configured in code. No TOTP/MFA package or implementation was found in the inspected source; no application rate-limit implementation was found. Deployment state is unknown. | Enforce privileged TOTP on every administrative route, recovery safeguards, session invalidation, and shared rate limits. Test invalid/replayed codes, recovery, alternate URLs, direct POST, and multi-worker rate limiting. See `spec-authentication.md`, `spec-admin.md`, `spec-security-infra.md`. |
| T-02 / Critical | Tech-Admin or compromised staff account changes role/flags, reaches a forbidden workflow, or modifies/deletes the Superadmin. Affects ownership and privilege integrity. | Role guards exist for Staff Portal views and Backstage role flags are synchronized. Current UserAdmin grants Tech-Admin `Permission.objects.all()`; Superadmin object protections and self-demotion protection are incomplete relative to the target rules. | Use explicit permissions and server-side object checks; enforce single-Superadmin invariant and protected transfer; deny Tech-Admin all changes to that account, including mixed bulk actions. Test crafted requests and concurrent role changes. See `spec-admin.md` and `spec-roles-rbac.md`. |
| T-03 / High | Guest changes or reads another guest's booking by guessing an ID, reusing a link, or exploiting an ownership/filtering error. Affects booking privacy and restaurant operations. | Reservation confirmation uses a signed, time-limited token and booking creation uses a public UUID. Exact coverage of every guest-management route must be audited. | Public IDs must never authorize actions by themselves. Bind capabilities to one purpose and record, expire/revoke them as specified, verify account ownership server-side, and prevent token leakage in logs/referrers. Test other-account IDs, altered tokens, expired links, and replay. See `spec-reservations.md`, `spec-user-accounts.md`, `spec-authentication.md`. |
| T-04 / High | Concurrent requests or retries reserve the same table, duplicate a booking, or apply a state change/email more than once. Affects availability, guest trust, and operational records. | PostgreSQL is required in production; reservation creation uses `atomic()`, locking, a partial unique constraint for active slots, and supports an idempotency key. Idempotency behavior when the key is absent and every mutation path need verification. | Enforce database invariants and idempotency for all relevant entry points; use safe state transitions and one-time side effects. Test concurrent creates, retried requests, and simultaneous status changes on production-like PostgreSQL. See `spec-reservations.md` and `spec-models.md`. |
| T-05 / High | Malicious or malformed upload, path traversal, symlink, or unsafe file serving exposes private files or executes active content. Affects server files and visitors. | Image uploads are checked for a 5 MB limit, extension, and Pillow-detected format. The inspected media view serves paths without an explicit allowlist for public directories/formats or symlink policy; production storage/deployment behavior is unknown. | Enforce canonical path containment, approved directories and image formats at serving time, reject symlinks, prevent directory listing, and keep private files outside public media. Test traversal encodings, symlinks, misleading MIME/extensions, oversized files, and non-image payloads. See `spec-security-infra.md`. |
| T-06 / High | Stored/reflected XSS in content, user messages, errors, or translations executes in another user's browser. Affects staff/admin sessions and visitors. | Django templates generally autoescape and some HTML uses `format_html()`. `static/js/notifications.js` builds toast markup with `innerHTML`, including supplied text, which conflicts with the safe-rendering requirement. | Render untrusted content as text; sanitize only where rich HTML is intentionally supported; add a restrictive CSP after inline-script/style review. Test script/HTML payloads across article content, toast messages, forms, and API responses. See `spec-frontend.md` and `spec-error-handling.md`. |
| T-07 / High | CSRF or forged requests trigger account, content, or booking changes using a logged-in user's browser. Affects privileged and guest actions. | Django CSRF middleware and a CSRF failure view are configured. The failure view redirects based on the referrer and silently ignores log persistence errors; the full route/method coverage needs audit. | Require CSRF for browser-authenticated mutations, safe methods for reads, validated same-origin return paths, and no bypass on custom/AJAX/admin endpoints. Test cross-origin form submissions and missing/invalid tokens. See `spec-security-infra.md`, `spec-error-handling.md`. |
| T-08 / High | Exception text, traceback, provider response, URL, or request data exposes credentials, tokens, or personal data in logs, error pages, or admin UI. Affects account and guest privacy plus secret integrity. | Production 500 response is generic, but `SystemErrorLog` stores exception summary and formatted traceback without a visible redaction pass; email code logs/stores exception text. Debug 500 deliberately displays traceback and must remain unreachable in production. | Centralize redaction before DB, console, or external alerts; omit request bodies/query strings; restrict log access and retention; keep DEBUG false. Test with seeded secret/token strings and verify they appear nowhere in responses or logs. See `spec-error-handling.md`, `spec-mail.md`. |
| T-09 / High | Brute force or automated abuse overwhelms login, reservations, forms, translation API quota, or email provider. Affects availability, provider cost, and data integrity. | No shared application rate-limit package or explicit limiter was found in inspected Python dependencies/source. Railway edge/platform controls were not inspected. | Set per-IP/account/action limits with trusted-proxy handling, shared multi-worker storage or verified edge controls, safe responses, and alert thresholds. Test limits across workers and ensure legitimate users have a recovery path. See `spec-security-infra.md`. |
| T-10 / High | Broken object authorization or excessive staff visibility exposes guest contact data or lets a staff role perform unrelated operations. Affects personal data and bookings. | `role_required` checks role and blocked/active state for decorated views; the complete URL map, object filtering, and all mutation paths need review. | Default deny; enforce role and object permissions on every request; minimize kitchen/manager data by need; audit sensitive access. Test every role against direct URLs and another user's records. See `spec-roles-rbac.md`, `spec-user-accounts.md`, `spec-admin.md`. |
| T-11 / High | Database outage or reporting failure suppresses security/error events, or monitoring failure falsely tells guests that a human was notified. Affects incident detection and response. | 500 attempts a DB log and console log; failures to persist the incident are logged to console. No confirmed external alert-delivery integration or persistent Backstage 500 indicator was found in inspected code. | Deliver and verify the required notification/indicator for Tech-Admin and Superadmin, with sanitized fallback alerting when DB persistence fails. Do not prescribe the administrator's follow-up workflow here; define that separately. Test DB outage, alert outage, duplicate incidents, and confirmed delivery. See `spec-error-handling.md`, `spec-admin.md`. |
| T-12 / Medium | Email/translation provider manipulation, header injection, token leakage, or provider failure causes phishing, data leakage, quota abuse, or broken user workflows. | Email outbox exists and subject cleaning/validation are used in some paths; translation uses an API key in the provider request URL and returns provider errors through local handlers. Full redaction, limits, and end-to-end controls require review. | Keep credentials server-side, reject CR/LF, minimize provider data, avoid secret-bearing URLs/logs, apply provider timeouts/limits, and preserve queued work safely. Test malformed headers, provider timeouts, quota errors, and token-free logs. See `spec-mail.md`, `spec-error-handling.md`, `spec-security-infra.md`. |
| T-13 / Medium | Compromised deployment credentials, malicious dependency/build artifact, or unsafe migration/deploy exposes production secrets/data or breaks availability. | Docker image and Railway-oriented settings exist; actual platform secret permissions, build provenance, access review, and restore procedure were not inspected. | Restrict deploy/database/backup access, lock/review dependencies, keep secrets out of images/logs, use reviewed migrations, and test restore before sensitive migrations. Record platform evidence. See `spec-security-infra.md`. |

## 5. Risk treatment record

For every threat changed or newly discovered during an implementation iteration, record:

1. threat ID and affected asset/boundary;
2. attacker capability and concrete request/action sequence;
3. impact and initial priority, including why the priority changed;
4. linked control requirements and code/configuration locations;
5. tests or deployment checks that demonstrate the control;
6. result, environment, date, and evidence reference;
7. residual risk, dependencies, and owner decision if accepted.

Do not label a threat “mitigated” because a control is merely written in this file. Use the statuses **Specified**, **Implemented**, and **Verified** from `spec-security-infra.md`. A verified status requires evidence against the current code and, for deployment controls, the actual target environment. A test failure or unavailable environment must remain visible as an unresolved gap, not be converted into a completed checkbox.

## 6. Review cadence and boundaries

- Review this threat model whenever authentication, roles, reservations, uploads, logging, external providers, deployment, or personal-data flows change.
- During the future full-project audit, confirm each “current observation” and update status from repository and deployment evidence; do not assume the initial review is exhaustive.
- This file covers threats and verification. Incident notification delivery is a technical control; the response steps Tech-Admin follows after receiving an alert belong in a separate operations/admin workflow.
- Do not claim a standard or legal compliance certification from this model alone.
