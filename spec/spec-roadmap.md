# Savoure Project Roadmap — 11 Iterations

> The checkboxes below are historical progress notes from earlier work. They do **not** prove that the current code fully satisfies the requirements. After all module specifications are finalized, reassess/remove these marks and perform a fresh code-and-test audit. Each future implementation iteration ends at a **STOP** gate: run `uv run python manage.py test` and `uv run ruff check .`, report the results, and wait for the user's approval before committing, pushing, or continuing.

## Block 1: Foundation, PostgreSQL, and Data Preservation

- [x] **Iteration 1. Harden `settings.py`, PostgreSQL, and create a backup**
  - Remove the `SECRET_KEY` fallback, set `DEBUG=False` by default, prohibit silent SQLite fallback when `DEBUG=False`, add `psycopg[binary]`, configure `MEDIA_ROOT` through the environment, and configure logging.
  - Back up existing content (`Category`, `Tag`, `Dish`, `BlogPost`, and media) and verify preservation of the existing Superadmin.
- [x] **Iteration 2. Add role model (RBAC), `SystemErrorLog`, `SecurityAuditLog`, and restrict `/backstage/`**
  - Remove Chef and other operational roles from `/backstage/`; leave only `Superadmin` and `Tech-Admin` in Django Admin, with protection from self-deletion and with error/audit logs.
  - Add role profiles (`manager`, `chef`, `sous_chef`, `content_manager`, `guest`) with soft lock.

## Block 2: Data Models, Localization, and Reliable Reservations

- [x] **Iteration 3. Strengthen models** (`CheckConstraint`, `public_id`, `occasion`, `is_archived`, `EmailOutbox`, image validators)
  - Update `Dish`, `Reservation` (states `hold`, `awaiting_confirmation`, `confirmed`, `expired`; `expires_at`; `idempotency_key`; `occasion`; optional email/phone for manager bookings), `BlogPost`, and `AboutPageContent`.
- [x] **Iteration 4. Add bilingual interface (`EN` + `UK`) and popup notifications**
  - Configure `LocaleMiddleware`, `i18n_patterns`, `django-modeltranslation`, an `EN / UK` header toggle, and `gettext` in the Docker build.
  - Verify errors and warnings use custom popups/toasts without browser `alert()`.
- [x] **Iteration 5. Implement atomic reservations (five-minute hold + 12-hour email confirmation) and `EmailOutbox`**
  - Implement `select_for_update()`, the five-minute table hold/countdown, real confirmation email through `EmailOutbox` (`process_emails`), confirmation page by `public_id`, and `expire_reservations` command.

## Block 3: Staff Workspace, Staff Chat, and Guest Account

- [x] **Iteration 6. Staff sign-in, Manager-Admin workspace, and reservation search**
  - Secure `/staff/login/`, interactive room map and phone reservations, search/filter by name/email/phone/date/status, contact handling, and subordinate staff creation/appointment/blocking.
- [x] **Iteration 7. Kitchen workspace (`Chef` and `Sous-Chef`)**
  - Manage menu and images (EN/UK), Dish of the Day, and Chef-only stop-list/archive controls and Sous-Chef appointments.
  - Add a read-only kitchen view of reservation guest counts by date/time and occasion labels.
- [x] **Iteration 8. Content Manager workspace, blog, About page, and optional Guest account**
  - Manage news/blog posts with structured sections, add the Blog header item, manage the bilingual About page/photos and subscribers, and provide optional guest registration/sign-in for viewing one's own reservations.
- [x] **Iteration 9. Internal staff chat and notification bell (`🔔`)**
  - Add `StaffMessage` and `StaffMessageRead`, direct messages and staff-wide announcements, and an unread counter in the Staff workspace header.

## Block 4: Tests, Audit, and Railway Deployment

- [x] **Iteration 10. Automated security and business-logic tests**
  - Cover RBAC, `/backstage/` isolation, Sous-Chef restrictions, read-only kitchen view, race conditions, five-minute holds/12-hour expiry, `EmailOutbox`, manager search, staff chat, localization, and image validation.
- [x] **Iteration 11. Final audit and deployment** (Railway + PostgreSQL + Volume + Cron)
  - Run Ruff, `uv run python manage.py check --deploy`, migrate preserved content to Railway PostgreSQL, configure `/media/` from Volume and Cron jobs (`expire_reservations`, `process_emails`), and perform a smoke test on `savoure.up.railway.app`.

## Block 5: Post-Baseline Security Hardening & Adversarial Verification

> Every iteration in Block 5 (and any future change) must pass the **Mandatory Pre-PR Adversarial / Red-Team Checklist** in `AGENTS.md` §9 and `spec/spec-security-infra.md` §6 before opening a PR.

- [x] **Iteration 12. Superadmin Handover** (`spec-admin.md` §3.5)
  - Implement `SuperadminHandover` model + migration, 3-step atomic ownership transfer (`/staff/superadmin/handover/`), password re-authentication, explicit recipient acceptance, session revocation, clean BEM CSS, and audit logs.
- [x] **Iteration 13. Anonymous Reservation Management** (`spec-reservations.md` §4 & §7)
  - Implement signed management links (`/reservations/manage/<public_id>/<token>/`), accessible custom confirmation modal (clean BEM CSS, no native `confirm()`), atomic idempotent cancellation, and `EmailOutbox` cancellation notices.
- [x] **Iteration 14. Per-IP Rate-Limiting, Open-Redirect Guard & CSP** (`spec-security-infra.md`)
  - Implement cache-backed per-IP rate limiting (`429 Too Many Requests` + `Retry-After` + `SecurityAuditLog`, proxy-aware IP option) on `/staff/login/`, `/backstage/login/`, `/guest/register/`, `/reservations/`, `/reservations/contact/`, `/reservations/newsletter/`, and `/staff/api/translate/`.
  - Validate `HTTP_REFERER` with `url_has_allowed_host_and_scheme` on all redirect-back handlers (preventing Open Redirect) and emit `Content-Security-Policy` headers via `SecurityHardeningMiddleware`.
- [ ] **Iteration 15. TOTP MFA for `/backstage/` and Superadmin Handover** (`spec-authentication.md`, `spec-admin.md` §3.7)
  - Enforce TOTP MFA on every `/backstage/` route and sensitive administrative action (including Superadmin handover initiation and confirmation), with recovery codes stored hashed and full adversarial bypass tests.

> Do not treat the `[x]` entries as a current implementation report. Revisit them only after the modular specifications are complete, then verify the actual application and update the roadmap based on evidence.
