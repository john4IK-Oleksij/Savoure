# Reservation Lifecycle — Savoure

> **Goal:** prevent table exhaustion, fraudulent requests, and double bookings caused by concurrent requests.

## 1. Reservation stages and statuses

1. **Temporary table hold — five minutes (`hold`)**
   - When a guest selects one of the 12 tables on the website map, create a server-side hold expiring in five minutes (`expires_at = now + 5m`).
   - Show a countdown timer in the interface.
   - If the guest does not submit the form within five minutes, expire the hold and release the table.

2. **Self-service reservation awaiting email confirmation — 12 hours (`awaiting_confirmation`)**
   - A website guest (`source = website_guest`) must provide an email address. An account is not required.
   - Set the reservation to `awaiting_confirmation` with `expires_at = now + 12h` and enqueue an email through `EmailOutbox`. The email contains a signed, single-purpose confirmation link valid for 12 hours; see [spec-mail.md](spec-mail.md).
   - When the guest confirms within 12 hours, set the status to `confirmed` and record `confirmed_at`.
   - If the guest does not confirm by the deadline, set the status to `expired` and release the table. An unverified address must not hold a table indefinitely.

3. **Reservation entered by a manager after a phone call (`manager_phone`)**
   - A manager creates the reservation directly through the staff workspace and selects an available table.
   - Email and phone are optional; record only the contact details the guest provided.
   - After a successful save, the reservation is immediately `confirmed`. Do not use an undefined `pending` status.

4. **Automatic expiration (scheduled job and lazy check)**
   - Check expired five-minute holds and 12-hour unconfirmed reservations when serving the dining-room map or table-availability API.
   - Run `python manage.py expire_reservations` periodically through Railway Cron, every five minutes.

## 2. Race conditions and duplicate requests

- Create and confirm reservations inside `transaction.atomic()` and lock the relevant records with `select_for_update()` where supported.
- In PostgreSQL, enforce a partial `UniqueConstraint` on `(date, time, table_number)` for active statuses (`hold`, `awaiting_confirmation`, `confirmed`) when `table_number IS NOT NULL`.
- Submit an `idempotency_key` with the reservation form so retries caused by double-clicks or a dropped connection do not create duplicate reservations.
- Treat the database constraint as the final protection against concurrent conflicts; a prior availability check alone is not sufficient.

## 3. Reservation access by role

- **Manager-Admin:** manage reservations, use the room map, create phone reservations, confirm or cancel reservations, and search/filter by name, email, phone, date, and status.
- **Chef and Sous-Chef:** read-only access to the guest count by date/time and occasion labels. They cannot view or change unnecessary guest contact details.
- **Authenticated Guest:** can access only reservations linked to their own account. Filter records by the authenticated user on the server (`user=request.user`).
- **Anonymous Guest:** can manage a reservation only through its secure, reservation-specific management link; a public ID by itself is not authorization.

## 4. Email mistakes and guest self-service changes

### Before submission

- Guests can reserve without creating an account. Do not require registration to receive a reservation confirmation.
- Validate email syntax immediately in the browser and again on the server. Trim surrounding whitespace and reject malformed addresses. Syntax validation does not prove that a mailbox exists or belongs to the guest; confirmation by email is the ownership check.
- Show the short bilingual explanation defined in `spec-frontend.md` before the guest submits the form.

### Correcting details while awaiting confirmation

- After accepting the request, show the masked email address and a clear **“Wrong email? Correct it”** action on the response page.
- Allow correction from the same browser session using a high-entropy, short-lived, single-purpose capability tied to that pending reservation. A public UUID or sequential database ID alone must never authorize edits.
- While the status is `awaiting_confirmation`, allow correction of the email and reservation details. Revalidate every field and table availability on the server and apply the change atomically.
- When the email changes, invalidate prior confirmation tokens, enqueue a new confirmation email to the corrected address, and record the event without logging the token or sensitive message contents.
- Rate-limit correction and resend requests. They must not extend the original 12-hour expiration indefinitely; the reservation expires at its original deadline if still unconfirmed.
- If the guest no longer has the browser session/correction capability, direct them to contact the restaurant. An authorized manager may correct the address and resend confirmation through the staff workflow.

### Changing or cancelling a reservation

- Each confirmation email for an anonymous guest includes a secure, reservation-specific management link. It allows the guest to view, change, or cancel that reservation without registering an account.
- The management link must be signed or otherwise high-entropy, scoped to one reservation, revocable, and protected against replay for single-use actions. A `public_id` alone is not authorization.
- A guest may change or cancel only their own eligible reservation. Recheck status, allowed fields, capacity, and table availability on the server; apply updates atomically and reject stale or conflicting requests.
- Send an email notice after a successful change or cancellation. If the guest changes the address, verify control of the new address before replacing the contact address. Never replace it based only on a guessed reservation identifier.
- An authenticated guest may also manage only reservations linked to their account, as specified by `spec-roles-rbac.md` and the account specification.
- Online edits and cancellations are available until the reservation start time unless a stricter restaurant policy is explicitly documented. Do not invent cancellation fees or payment behavior.

## 5. Acceptance checks for the later implementation audit

- A malformed email is rejected server-side even if browser validation is bypassed.
- A valid-looking but inaccessible address cannot confirm a reservation; the pending reservation expires and releases its table at the defined deadline.
- A guest can correct a typo from the original response session and receive a replacement link. The old link no longer works, and the deadline is not extended without limit.
- A guest cannot edit or cancel another reservation by changing an identifier in the URL or request body.
- A valid guest management link can perform only the allowed actions and state transitions. Expired, revoked, replayed, or tampered links are rejected safely.
- Table conflicts are rejected atomically when a guest changes the date, time, party size, or table assignment.

## 7. Guest cancellation confirmation

- In the guest account area and the secure anonymous reservation-management flow, selecting **Cancel reservation** opens a Savoure confirmation popup before any state-changing request is sent.
- The popup identifies the reservation by date/time and party size and explains that confirming cancellation releases the table. Use clear actions: **Keep reservation** and **Cancel reservation**.
- Default focus and keyboard-safe dismissal must favor keeping the reservation. Closing the popup or pressing Escape must not cancel the booking.
- Do not use the browser's native `confirm()` dialog. Follow the accessible modal/popup requirements and EN/UK localization in `spec-frontend.md`.
- Submit cancellation only after explicit confirmation, using POST with CSRF protection. The server rechecks ownership, current status, and cancellation eligibility; repeated submissions are idempotent.
- On success, show a cancellation confirmation and enqueue the cancellation email. On failure, keep the reservation unchanged and explain the issue through Savoure's standard notification UI.
- Suggested English popup copy: “Cancel this reservation for [date/time] for [party size]? Cancelling releases your table.”
- Suggested Ukrainian popup copy: “Скасувати бронювання на [дата/час] для [кількість гостей]? Після скасування столик стане вільним.”
