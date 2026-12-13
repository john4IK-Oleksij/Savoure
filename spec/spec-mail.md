# Email Subsystem Specification — Savoure

> **Principle:** deliver real email through a configured provider (SMTP or HTTP Email API) using a **Transactional Outbox (`EmailOutbox`)** and track `pending / sending / accepted / failed`. `accepted` means the provider accepted the message; it does not guarantee delivery to the recipient's inbox.

## 1. Architecture and transactional outbox

1. **Queue the email in the same transaction as the business action.** When creating a reservation that awaits confirmation, confirming a reservation, changing/cancelling a reservation, sending a newsletter, verifying an account, resetting a password, or inviting staff, create the corresponding `EmailOutbox` record in the same `transaction.atomic()` as the business change. If the business transaction rolls back, the email must not be sent.
2. **Perform network delivery outside the database transaction.** Never make SMTP/API calls inside `transaction.atomic()`; network delays must not hold database locks. Use `transaction.on_commit(...)` for a fast initial attempt and the `process_emails` scheduled worker for retries.
3. **Outbox statuses:**
   - `pending`: queued and waiting to send.
   - `sending`: claimed by a worker; protect against duplicate handling by parallel workers.
   - `accepted`: the provider accepted the email without an error; populate `sent_at`.
   - `failed`: the maximum attempts have been exhausted (`attempts >= 3`); retain a sanitized final error in `last_error`.

## 2. Provider configuration

Configure all provider credentials exclusively through environment variables; never commit secrets to Git.

- `EMAIL_BACKEND`: for example Django's SMTP backend in production, or an API backend such as Resend, SendGrid, or Brevo through a maintained integration or a project-owned client.
- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS` / `EMAIL_USE_SSL`.
- `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, or `EMAIL_API_KEY`.
- `DEFAULT_FROM_EMAIL`, for example `Savoure <no-reply@savoure.up.railway.app>`.
- `EMAIL_TIMEOUT = 10`: a hard connection timeout of ten seconds.

Use the provider and delivery method configured for the current deployment; do not silently fall back to a real provider when local settings are absent.

## 3. Retries and scheduled processing (`process_emails`)

- Management command: `python manage.py process_emails`.
- Railway Cron schedule: every one to five minutes.
- Processing requirements:
  1. Select `pending` rows and eligible retries, including stale `sending` or `failed` records only when `attempts < 3`.
  2. Atomically claim each row as `sending` and increment `attempts` so parallel workers do not send the same message concurrently.
  3. Send with a ten-second timeout.
  4. On success, set `status = "accepted"`, `sent_at = timezone.now()`, and clear `last_error`.
  5. On failure, save a sanitized error in `last_error`. At three failed attempts, set `status = "failed"` and add a `SystemErrorLog` entry with `error_code = "EMAIL_DELIVERY_ERROR"` (retain `SMTP_ERROR` only for SMTP-specific failures).
- Do not claim that `accepted` means delivered or read.

## 4. Message types and templates (`en` / `uk`)

All transactional emails must include plain-text (`body_text`) and branded HTML (`body_html`) alternatives and use the guest's selected language (`en` by default, or `uk`).

1. **Reservation awaiting confirmation:** include date, time, party size, table number, and a single-purpose signed confirmation link valid for 12 hours. Use Django `TimestampSigner` or an equivalently secure signer with `max_age = 43200`. The URL must use the reservation's public identifier and must not expose internal sequential database IDs.
2. **Confirmed reservation:** send after the reservation enters `confirmed`, if an email address is available. Include the confirmed details and a secure, reservation-specific management link for an anonymous guest, as specified in `spec-reservations.md`.
3. **Reservation changes and cancellation:** send a notice with the new/cancelled details after the business transaction succeeds. Do not send a change notice before the database commit.
4. **Account email verification:** send a one-use, purpose-bound verification link. Account verification is required once at signup and again after an email address changes; it is not repeated on every login. See `spec-authentication.md`.
5. **Password recovery and staff invitation:** send individual, expiring, single-use links. Never email a password or reusable credential.
6. **Newsletter (`Subscribe` / `NewsletterSubscriber`):** managed by `Content Manager` in the protected staff workspace. Every campaign email must include a unique unsubscribe link/token that sets `is_active = False` in one action.

## 5. Email security

1. **Header injection:** reject carriage return and newline characters (`\r`, `\n`) in subjects and headers before writing to `EmailOutbox`. Validate addresses with `django.core.validators.validate_email()`.
2. **Abuse prevention:** rate-limit reservation requests, contact submissions, subscriptions, resend requests, verification, invitation, and password-reset flows as specified by the authentication and security documents.
3. **Safe logging:** never write `EMAIL_HOST_PASSWORD`, API keys, raw verification/reset/management tokens, or full secret-bearing URLs into `last_error`, `SystemErrorLog`, application logs, or analytics.
4. **Privacy:** send only the information needed for the message purpose. Avoid exposing another guest's data in email previews or URLs.
5. **Token lifecycle:** invalidate confirmation tokens when reservation details or destination email change; invalidate verification/reset/invitation tokens after use, expiry, or the relevant account change.

## 6. Isolated verification

- Local and CI tests use `django.core.mail.backends.locmem.EmailBackend` or another isolated test backend. Tests must never send real email.
- Required later test cases include:
  - an `EmailOutbox` row is created atomically with the reservation/account action;
  - valid reservation tokens confirm only the matching reservation; expired, altered, or wrong-purpose tokens are rejected;
  - changing a reservation email invalidates the previous link and queues a message for the new address;
  - change/cancellation notices are queued only after a successful committed change;
  - an item reaches `failed` after three failed attempts and records a sanitized error;
  - parallel workers do not send a claimed message twice;
  - header-injection attempts containing `\r\n` are rejected;
  - account verification, password reset, and invitations are single-use, expire, and do not disclose whether an account exists;
  - newsletter unsubscribe works with the correct token and rejects invalid tokens.
