# Error Handling Specification — Savoure

## 1. Purpose and related specifications

Define consistent, safe, understandable behavior when a user action, application component, database, or external provider fails. This specification covers user-facing responses, HTTP/API behavior, logging, operational notifications, retries, and verification.

Related requirements remain authoritative in their own documents: authentication and account errors in [spec-authentication.md](spec-authentication.md) and [spec-user-accounts.md](spec-user-accounts.md); reservation state and retry rules in [spec-reservations.md](spec-reservations.md); email delivery and the outbox in [spec-mail.md](spec-mail.md); UI language and notifications in [spec-frontend.md](spec-frontend.md); administrator access and incident review in [spec-admin.md](spec-admin.md); log fields and infrastructure controls in [spec-roles-rbac.md](spec-roles-rbac.md) and [spec-security-infra.md](spec-security-infra.md).

## 2. Current implementation observed

- `config/urls.py` defines a custom HTTP 500 handler. In production it returns a generic inline HTML page and attempts to create a `SystemErrorLog` row. In debug mode it returns a page containing the full traceback.
- There is no custom HTTP 404 page/handler in the URL configuration or a matching 404 template in `templates/`. The current 404 therefore uses Django's default behavior; it is not the same page as the custom 500 response.
- `core.views.csrf_failure_view` handles CSRF failures, attempts to record them as `SystemErrorLog`, and redirects back with a warning. A logging failure is silently discarded.
- Other errors are handled locally in views/services with Django messages or JSON responses. Error response shapes and status codes are not fully consistent.
- `SystemErrorLog` has category/code, actor, role, IP, method, path, summary, traceback, and status fields. The Backstage list exposes incident status. `SecurityAuditLog` is separate and immutable through the admin interface.
- Logging currently writes to console. The 500 handler stores the exception text and formatted traceback without a visible redaction step. Email outbox failures also store exception text in `last_error` and log it. These paths need secret and personal-data filtering.
- The 500 page says that the technical team has been notified, but the inspected handler does not itself send an operational alert. A database log entry alone does not guarantee that an administrator sees the incident.
- `static/js/notifications.js` builds toast markup with `innerHTML`, including the supplied message. This conflicts with the safe-rendering rule in `spec-frontend.md` and must be fixed so untrusted text is rendered as text.

These are code observations, not claims that the current system satisfies the requirements below.

## 3. Error categories and user-facing behavior

Classify errors at the boundary where they can be handled meaningfully. At minimum support:

1. **Input/validation error:** show the relevant field and a plain-language correction. Preserve safe, non-secret form values. Do not log expected validation failures as server incidents.
2. **Authentication or authorization error:** follow `spec-authentication.md` and `spec-roles-rbac.md`; do not reveal whether a private account, resource, or credential exists. Use the specified generic public response where account enumeration is possible. Record security-relevant attempts without secrets.
3. **Not found (404):** show a bilingual page explaining that the address may be outdated or mistyped, with links to the home page and useful public sections. Preserve HTTP 404.
4. **Forbidden/CSRF (403):** show a bilingual explanation that access or the security check failed, offer a safe recovery path (sign in, return to a safe page, or reload and retry where appropriate), and preserve HTTP 403. Do not redirect to an untrusted referrer. Do not expose the internal CSRF failure reason publicly.
5. **Conflict/expired/stale action:** explain that the requested data changed, expired, or is no longer available; reload current state before retrying. Do not silently repeat destructive or state-changing actions.
6. **Temporary dependency failure:** state what could not be completed (for example, translation or email delivery), whether the user needs to retry, and whether the primary action was saved. Preserve queued work and avoid asking the user to repeat an action that already succeeded.
7. **Unexpected server error (500):** show a bilingual, calm message with a safe next step. Do not display traceback, SQL, file paths, internal service names, environment values, or raw exception messages. State that the team was notified only if an alert was successfully delivered; otherwise use neutral wording.

All public error pages and messages must be understandable in English and Ukrainian, follow the active site language, and use the UI rules in `spec-frontend.md`. A single reusable error-page template is preferred and is fully acceptable: it may use the same background image, layout, and two navigation buttons for 404, 403, and 500, while receiving the error type, localized explanation, and button labels/destinations as data. The visible explanation and recovery action must fit the actual error; do not show one generic paragraph for every status. Keep the correct HTTP status (404/403/500) independently of the shared visual template.

## 4. HTML forms and AJAX/JSON responses

1. Ordinary HTML form submissions must return the appropriate page/redirect and show localized field-level or page-level messages. Preserve input only when safe; never repopulate passwords, one-time codes, reset tokens, or other secrets.
2. Every endpoint called as AJAX or expected to return JSON must use one documented error envelope, regardless of which feature owns the endpoint. Do not return an HTML error page to a JSON client.
3. JSON errors must preserve meaningful HTTP status codes and use this shape:

   ```json
   {
     "error": {
       "code": "VALIDATION_ERROR",
       "message": "Please check the highlighted fields.",
       "field_errors": {"email": ["Enter a valid email address."]},
       "retryable": false,
       "request_id": "opaque-correlation-id"
     }
   }
   ```

   `field_errors` may be omitted when not applicable. `retryable` must reflect whether retrying the same request is safe. `request_id` must not contain personal data or secrets. Localize `message` and field messages; keep `code` stable and language-independent. Success-response schemas need not be changed solely by this specification.
4. Use appropriate statuses consistently: 400 for malformed/invalid client input, 401/403 for authentication/authorization as applicable, 404 for absent resources, 409 for stale/conflicting state, 429 for rate limits, 5xx for unexpected or dependency failures. Do not return 200 for a failed operation.
5. A frontend must safely render messages as text, associate field errors with their fields, and offer a retry only when `retryable` is true. Do not use `innerHTML` for server- or user-supplied strings.
6. Apply this envelope to existing and future JSON endpoints, including newsletter subscription and staff translation/unread-count endpoints. Do not expose raw provider exception text to the browser.

## 5. Logging, redaction, and incident records

1. Unexpected server errors must always trigger an attempt to create a `SystemErrorLog` incident with a stable category/code, timestamp, request method, normalized path (never query-string secrets), actor/role where known, request/correlation ID, and a concise sanitized summary. Include a traceback only in a restricted technical record after redaction.
2. Tech-Admin and Superadmin must be able to see error incidents and their categories in Backstage as required by `spec-admin.md`. Provide filters by category/code, severity, status, and time; an unresolved incident must remain visibly unresolved until reviewed.
3. Every HTTP 500 incident must notify Tech-Admin and create a persistent in-app indicator visible to both Tech-Admin and Superadmin. The indicator must link to the filtered incident list, distinguish new/unresolved incidents, and remain visible while the incident is unresolved. Deduplicate repeated notifications for one incident burst without dropping the underlying occurrence count. This requirement defines notification delivery and visibility only; the steps Tech-Admin takes after receiving an alert belong to a separate operations/admin workflow.
4. Configure an operational alert channel for 500 events and failures to persist the incident or deliver the in-app notification. If the database is unavailable, emit a structured, sanitized console/platform log and trigger the configured external operational alert where available. Do not claim a person was notified unless delivery is confirmed. The alert channel/provider and its credentials are configured outside source control.
5. Logging and alerting must not turn a handled error into a second uncaught failure. Catch failures in the reporting path, record a sanitized fallback, and preserve the original HTTP response/status.
6. Redact before storing or emitting: passwords; session/cookie values; CSRF, reset, verification, reservation-management, or MFA tokens; API keys and SMTP credentials; authorization headers; full secret-bearing URLs; payment/security credentials if introduced; and unnecessary personal data. Do not include request bodies by default. Sanitize exception messages and third-party responses, not only structured fields.
7. Expected user validation errors, normal 404s, expired links, and routine conflicts must not generate a high-severity 500 alert. Security-relevant repeated failures may create security audit events or rate-limit alerts according to `spec-authentication.md` and `spec-security-infra.md`.
8. Keep technical error logs separate from the immutable security/business audit trail. The application must not accept user-supplied log records. Define access, retention, and purge rules for technical logs; never delete audit history through the user interface.

## 6. Retries, idempotency, and recovery

1. Retry only transient failures and only where the operation is idempotent or protected by an idempotency key. Never blindly retry a reservation creation, state transition, newsletter action, or administrative mutation in a way that can duplicate effects.
2. Reuse the retry/outbox policy defined by `spec-mail.md` for email. A temporary email failure must not undo a successfully committed reservation or account change; show accurate status and preserve retryable work.
3. For an external translation failure, preserve all source and existing target text, do not partially overwrite content, and report a safe retry option. Never expose API keys or raw provider responses.
4. For a database or application failure during a transaction, roll back the incomplete change and report whether it was saved only when that outcome is known. If the outcome is uncertain, instruct the user to refresh/check the record before retrying.
5. Error responses and UI must not suggest retrying a non-idempotent request while its result is unknown. Use a request ID for support/correlation, not as authorization.

## 7. Required error pages and notifications

- Provide English and Ukrainian 404, 403, and 500 variants through one reusable page/template if desired. Reuse the same background, visual layout, and navigation buttons; vary the localized title/explanation and button labels/destinations for the error type. Return the matching HTTP status for each variant.
- 404 explains that the page was not found and provides safe navigation.
- 403 explains that the action is unavailable or the security check expired and provides a safe next step without revealing sensitive authorization details.
- 500 acknowledges a temporary unexpected problem, provides a safe return/retry path, and does not promise that staff were notified unless alert delivery succeeded.
- Backstage exposes persistent 500 incident indicators for Tech-Admin and Superadmin. The indicator and incident list must be access-controlled, keyboard-accessible, and must not expose incident details to guests or ordinary staff. The indicator remains until the incident is no longer unresolved; this document does not prescribe the administrator's follow-up procedure.
- Toasts and inline errors must remain available long enough to read, be announced accessibly, and be dismissible without being dismissed by an unrelated click before the user can read them.

## 8. Required verification scenarios

Automated tests and a manual UI review must verify:

- 404, 403/CSRF, and 500 return the correct status, active language, distinct explanation, and safe recovery links;
- a production 500 response never includes traceback, SQL, paths, raw exception text, or secrets;
- every 500 creates a sanitized incident and notifies Tech-Admin; both privileged roles see the persistent indicator and can open the incident list;
- database/logging/alert delivery failure does not replace the original error response and produces the configured sanitized fallback signal;
- public validation, authentication, authorization, stale-state, rate-limit, and dependency errors use appropriate statuses and understandable messages;
- every JSON endpoint returns the common error envelope on failures, with localized safe messages and correct status codes; HTML is not returned to JSON clients;
- retries do not duplicate bookings, account changes, state transitions, or emails; uncertain outcomes prompt a status refresh/check;
- logs and alerts contain no passwords, tokens, cookies, keys, secret-bearing URLs, or unnecessary personal data;
- a crafted message containing HTML/script is rendered as text in every toast and field error;
- ordinary expected errors do not create false 500 incidents, while repeated security failures follow the designated audit/rate-limit rules.

## 9. Implementation notes

The provider for external operational alerts, incident acknowledgement semantics, and technical-log retention period must be selected/configured in infrastructure and operations work. Until the alert channel is verified, the UI must not state that a human has been notified. Do not invent a retention duration in code; coordinate it with the approved data-retention policy.
