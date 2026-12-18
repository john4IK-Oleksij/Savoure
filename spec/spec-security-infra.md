# Security and Infrastructure Requirements — Savoure

> This file defines security controls and deployment requirements. It is a target specification, not a security certification or proof that controls are implemented. Do not claim OWASP or GDPR compliance without evidence and a formal assessment.

## 1. Scope and related specifications

This document covers environment configuration, hosting, storage, network-facing controls, and security controls that span the application. Concrete role policy is defined in [spec-roles-rbac.md](spec-roles-rbac.md) and [spec-admin.md](spec-admin.md); authentication and privileged MFA in [spec-authentication.md](spec-authentication.md); user data in [spec-user-accounts.md](spec-user-accounts.md); error reporting in [spec-error-handling.md](spec-error-handling.md); data constraints in [spec-models.md](spec-models.md); email behavior in [spec-mail.md](spec-mail.md); and abuse scenarios in [spec-security-threat-model.md](spec-security-threat-model.md).

## 2. Infrastructure and deployment

1. **Production database:** with `DEBUG=False`, fail startup with a clear configuration error if `DATABASE_URL` is missing or is not PostgreSQL. SQLite is local-development-only (`DEBUG=True`). There must be no silent production fallback.
2. **Secrets:** load `SECRET_KEY`, database credentials, SMTP/API credentials, MFA encryption material, and external alert credentials from the deployment secret store/environment. Never commit secrets, print them, put them in URLs, or include them in logs. `.env` must remain ignored by Git and must not be copied into an image or deployment artifact.
3. **Production debug setting:** default `DEBUG=False`; deployment checks must fail if debug mode is enabled in production. Keep development error pages and traceback output inaccessible to public production traffic.
4. **Hosts and HTTPS:** explicitly configure `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`; enforce HTTPS behind the trusted Railway proxy. Set secure, HttpOnly, SameSite cookies, `X_FRAME_OPTIONS = "DENY"`, `nosniff`, and HSTS. Enable HSTS preload/include-subdomains only while every affected hostname is HTTPS-ready.
5. **Static and uploaded media:** serve static assets through the configured static-file layer. Configure `MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(BASE_DIR / "media")))` and keep user uploads on persistent storage in production. Serve only public image formats `JPG`, `JPEG`, `PNG`, and `WEBP` from approved directories (`dishes/`, `blog/`, `site/`); reject path traversal and symlinks, prevent directory listing, and never expose private files through the public media route. Do not use Django's development file-serving view as the production media security boundary.
   The media route opens each root and requested path component through no-follow directory descriptors; platforms without the necessary primitives, including Windows, return 404 rather than use a check-then-open fallback. Only absent media may use the built-in dish image fallback; unsafe paths, non-regular files and access errors are rejected. Keep media and static roots and their parent directories protected from untrusted changes, hard links and mount manipulation; descriptor walking does not establish trust in those filesystem objects. Verify missing images, symlink swaps, access failures and unsupported-platform rejection through the public route.
6. **Upload checks:** enforce the 5 MB limit, validate the actual image format with Pillow, and do not trust filename extension or supplied MIME type alone. Apply checks at every upload entry point and retain safe storage names/paths.
7. **PostgreSQL integrity and concurrency:** use transactions, appropriate `select_for_update()`, database constraints, and idempotency protections for reservation creation and state changes. A check performed only in application code is not sufficient for uniqueness/race-sensitive invariants.
8. **Scheduled operations:** run `python manage.py expire_reservations` every five minutes and `python manage.py process_emails` every one to five minutes, as configured in `spec-reservations.md` and `spec-mail.md`. Monitor job failures without logging secrets or message bodies.
9. **Backups and recovery:** define and verify database and uploaded-media backup/restore procedures before production migrations or data-retention operations. Restrict backup access and protect backups with the same or stronger controls as production data. Define recovery objectives as an operations decision; do not invent them in code.
10. **Logging/alert infrastructure:** follow `spec-error-handling.md` for sanitized logs and confirmed 500 alert delivery to Tech-Admin and Superadmin. This requirement covers delivery/visibility only; the administrator's investigation and response procedure is a separate operational workflow.

## 3. Application security controls

1. **Authorization, least privilege, and IDOR:** enforce permissions server-side on every route, mutation, object lookup, and background action. Follow the authoritative role matrix in `spec-roles-rbac.md`. Guests may access only their own linked reservations; anonymous reservation management requires a purpose-bound secure capability, never a public ID alone. Prevent Superadmin and Tech-Admin self-deletion or lockout. Tech-Admin must not affect the Superadmin account; follow `spec-admin.md`.
2. **Privileged MFA:** require TOTP MFA for Superadmin and Tech-Admin on every `/backstage/` route and any alternate administrative route. Enrollment, recovery, session behavior, and bypass tests are defined in `spec-authentication.md`.
3. **Brute force and request abuse:** apply rate limits to staff/admin login, guest login/registration/recovery, reservation creation and management, contact submissions, newsletter signup, translation requests, and sensitive account/admin actions. Use shared limits suitable for multiple Railway workers; document keying, windows, thresholds, user response, and trusted-proxy IP extraction. Do not treat local-memory cache limits as cluster-wide protection.
4. **CSRF and request methods:** retain Django CSRF middleware for browser-authenticated mutations. Require safe HTTP methods for reads and POST/CSRF protection for state changes. JSON endpoints must validate content type, payload size, authentication, and authorization; follow the common error envelope in `spec-error-handling.md`.
5. **XSS and output encoding:** retain template autoescaping; use `format_html()` for deliberate HTML; render JavaScript data with `textContent` or DOM APIs. Never interpolate untrusted content into `innerHTML`, inline scripts, HTML attributes, or unsafe URLs. Do not use browser `alert()`, `confirm()`, or `prompt()`.
6. **Mass assignment and role integrity:** use explicit form/API fields. Never bind `role`, `is_staff`, `is_superuser`, permissions, blocked status, or ownership from untrusted input. Keep role-to-Django-flag synchronization atomic and validate role transitions server-side.
7. **Email headers and provider errors:** reject CR/LF in subjects and headers, validate recipient addresses, and sanitize provider errors. Follow `spec-mail.md`; do not log message bodies, raw tokens, recipient secrets, provider credentials, or token-bearing URLs.
8. **Session lifecycle:** invalidate relevant sessions after blocking/deactivation, role/privilege changes, password reset, and account recovery. Apply session expiry and cookie policy from `spec-authentication.md`.
9. **Audit trail:** record privileged account changes, authentication and MFA events, denied access attempts, reservation state changes, and security-sensitive configuration changes in the designated append-only audit log. Never store secrets or raw credentials. Logging failure must not silently grant access or bypass authorization.
10. **Dependency and configuration review:** keep dependencies locked and review security-relevant updates. Run Django's deployment checks and configuration review before production release; capture findings and their resolution as verification evidence.

### Automatic pull request merging

The proposed auto-merge workflow has a write-capable GitHub token. A malicious
PR must not supply code for this workflow to execute: it checks out `main` and
only considers non-draft PRs authored by the owner from this repository. It
requires Copilot approval of the current head and submits that exact SHA to
GitHub; branch protection must independently require checks, approval, and
resolved conversations. Test these decisions with mocked GitHub responses and
verify the deployed rules and workflow separately before relying on them.

The owner's agent shares the owner's identity and may modify CI or resolve
comments; neither the workflow nor Copilot guarantees task compliance or human
review. Changes to branch protection can weaken these controls. Merge events
created with `GITHUB_TOKEN` do not start ordinary `push` workflows, and external
deployment effects remain unverified. Scheduled runs can be delayed or disabled
after repository inactivity.

## 4. Verification and status vocabulary

Writing a requirement in a specification does not mean the control exists in the code. A control may be called:

- **Specified** — the desired behavior and acceptance criteria are documented.
- **Implemented** — code, configuration, and deployment settings that enforce it are present.
- **Verified** — an appropriate automated check or documented manual/deployment review passed against the current code and environment; the evidence and date are recorded.

Do not mark a control complete based only on prose, a roadmap checkbox, a code fragment, or a test that does not exercise the relevant route/configuration. For every security-sensitive implementation iteration, add or update targeted tests, run the project-required test and Ruff checks, and record the verification evidence. Deployment-only controls require inspection of the deployed settings/platform configuration; local tests alone cannot prove them. Follow the user's STOP/approval rule before committing, pushing, or beginning the next iteration.

For each control, maintain a review record in the implementation task or security audit with: control/reference, status, code/configuration location, check performed, result, environment, date, and unresolved limitations. Keep requirements in this file and attack scenarios/evidence gaps in `spec-security-threat-model.md`; cross-reference rather than duplicating long policy text.

## 5. Security release gate

Before a security-sensitive release, verify at minimum:

- production settings fail closed for missing secrets/database configuration and do not enable `DEBUG`;
- TLS, trusted proxy, host, cookie, HSTS, and CSRF-origin settings match the deployed domain;
- privileged MFA and role/object-level authorization cannot be bypassed through direct URLs, forged requests, or bulk actions;
- rate limits work across the deployed worker topology;
- uploaded files cannot escape approved storage paths or be served as active content;
- reservation integrity survives concurrent requests and retries;
- error logs/alerts contain no secrets and reach the intended privileged recipients;
- backup restoration and retention procedures have been reviewed for the affected data.

The later full-project security audit must compare the running code, tests, and deployment settings against this file and `spec-security-threat-model.md`. This checklist is not itself proof of a pass.

## 6. Mandatory Pre-PR Adversarial / Red-Team Checklist (Django / Python)

Before opening or merging any security-sensitive PR, the author or agent must perform an adversarial pass across the diff and interacting modules:

1. **Cross-file RBAC & flag consistency:** verify `UserProfile.role`, `is_staff`, `is_superuser`, `is_active`, `is_blocked`, and Django `Group` membership cannot disagree or bypass `/backstage/` or `/staff/` gates (including `/staff/login/` and API endpoints).
2. **Session lifecycle:** verify password changes, role changes, account blocking, deactivation, and Superadmin handover immediately revoke affected sessions.
3. **Concurrency & DB invariants:** verify `transaction.atomic()`, `select_for_update()`, partial `UniqueConstraint`s, `CheckConstraint`s, and idempotency keys hold under concurrent/retried requests (and test on PostgreSQL in CI).
4. **Input, upload, and template safety:** verify server-side validation for all IDs/dates/emails/ranges, Pillow format+pixel+size validation on uploads, zero raw `|safe` or `innerHTML` with untrusted data, zero inline `style="..."` (except floor-plan coordinates), zero native `alert()`/`confirm()`/`prompt()`, and `rel="noopener noreferrer"` on every `target="_blank"`.
5. **Abuse, redirects, CSP & privileged flows:** verify per-IP rate limiting (`429` + `Retry-After` + audit) on auth/public POST routes (including `/backstage/login/` and `/staff/api/translate/`), proxy-aware IP extraction when behind a trusted proxy, `url_has_allowed_host_and_scheme` validation on every `HTTP_REFERER`/redirect target (no Open Redirect), `Content-Security-Policy` headers on responses, signed single-purpose tokens for anonymous management, and TOTP MFA enforcement on `/backstage/` and Superadmin handover once the MFA module is implemented.
6. **Deployment check:** verify `manage.py check --deploy` passes with `0` warnings/errors under simulated production env (`DEBUG=False`, PostgreSQL, real `SECRET_KEY`).
