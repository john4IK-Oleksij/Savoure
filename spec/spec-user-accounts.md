# User Accounts and Profiles Specification — Savoure

**Status:** Target behavior for a future implementation/review iteration. Current account pages do not yet provide the profile-management features defined below. Verify the implementation only after the full specifications are complete.

## 1. Scope and boundaries

This document defines the guest and staff account profile, personal data, account dashboard entry points, and the guest's account-linked reservation history.

- Sign-in, registration, password change/reset, email verification, sessions, and MFA are defined in `spec-authentication.md`.
- Staff roles, permissions, and work dashboards are defined in `spec-roles-rbac.md`.
- Reservation lifecycle, email correction, management links, and cancellation behavior are defined in `spec-reservations.md`.
- Persistent fields and media storage are defined in `spec-models.md`.
- The profile and cancellation interface must follow `spec-frontend.md`.

A restaurant guest may make a reservation without creating an account. A guest account is optional and is for managing profile details and viewing eligible reservations. It is not required to receive a booking confirmation.

## 2. Account types and access

### Guest account

- A guest may register voluntarily before or after a reservation.
- The guest account may access only the authenticated guest's own profile and reservations linked to that account.
- Profile controls and reservation-history content are private to the account owner. Enforce ownership in server-side queries and object checks for every request; a hidden button is not access control.
- Anonymous reservations remain anonymous until they are explicitly and safely linked to the account as described in Section 5.

### Staff account

- Staff members have a personal profile available from the protected Staff workspace.
- Staff profile data is separate from the role-specific work dashboard. This specification does not grant or change any role permission.
- A staff member may edit their own personal contact details and avatar, but cannot change their username, role, access rights, Django admin flags, appointment, or blocked state.
- Role, appointment, block/unblock, and account deletion actions remain restricted to authorized administrators under `spec-roles-rbac.md`.
- The public site must not display staff identity/profile details as though they belonged to a guest account.

## 3. Profile fields and self-service changes

Both guest and staff profiles provide:

- display name;
- contact email;
- optional phone number;
- optional profile avatar.

The account username is the sign-in identifier and is not self-editable in this version. Roles, permissions, account activation, and block status are read-only to the account owner.

### Email changes

- A user may request a new contact email from their profile.
- Keep the current verified email active until the new address has been verified. On successful verification, replace it atomically, invalidate outstanding verification links, and notify the old and new addresses where appropriate.
- Do not use an unverified new address for password recovery or account notifications.
- Changing the profile email does not silently rewrite email snapshots on existing reservations. A guest who needs to change the contact email for a specific reservation must use that reservation's management flow.
- Apply the detailed token, rate-limit, and recovery rules in `spec-authentication.md` and `spec-mail.md`.

### Password changes

- The profile may provide a link/form to change the password; the credential workflow belongs to `spec-authentication.md`.
- Require the current password for an authenticated change, apply Django password validators, and reauthenticate with MFA for privileged administrator accounts.
- Never show or email a password. Record the security event without logging the password or session token.

### Avatar

- Allow a user to upload, replace, or remove their own avatar.
- Accept only validated JPG, PNG, or WEBP images with a maximum size of 5 MB. Verify the actual image content with Pillow; do not trust filename extension or supplied MIME type alone.
- Store avatars under a dedicated profile-media path using the configured media storage. Do not expose filesystem paths or allow arbitrary file types.
- A guest avatar is visible only in that guest's account area. A staff avatar may appear in the protected staff header and internal staff chat. Neither is displayed on the public site by default.
- Provide a neutral default avatar/initials when no image is set.

## 4. Guest dashboard and reservation history

- Provide a guest account area with profile details and reservation history.
- Group reservations into clear states such as upcoming, completed/past, and cancelled/expired. Display the key details needed to identify each reservation without exposing other guests' information.
- Guests may access and manage only reservations linked to their account. The same allowed edit/cancel operations apply to authenticated cabinet access and secure anonymous management links; see `spec-reservations.md`.
- When a logged-in guest creates a new reservation, link it to that account. The reservation's name/contact fields remain a snapshot; changing profile details does not silently change a reservation already submitted.
- Offer the cancellation action with the accessible confirmation popup specified in `spec-frontend.md`. Cancellation is performed only after explicit confirmation and a successful server-side state check.

## 5. Linking previous anonymous reservations to a new account

A guest may register after making reservations and add eligible earlier reservations to the new account.

1. Verify ownership of the account email before offering reservation linking.
2. Show the guest only eligible reservations whose normalized email matches the verified account email and whose email-confirmation proof is recorded.
3. Require the guest to explicitly confirm the claim. Do not link records solely because an email string matches before verification or without the guest's action.
4. Link only reservations that are not already linked to another account. Never transfer a reservation from another account through this workflow.
5. Do not modify the reservation's name, contact snapshot, status, date, or other booking details during linking. Record the link event for audit.
6. If a reservation lacks reliable email-verification evidence, do not expose its details as claimable. Direct the guest to contact the restaurant for assistance.
7. Protect the flow from account enumeration and abuse: do not reveal eligible reservation details until email verification and the explicit claim step; rate-limit repeated lookup/claim attempts.

The reservation model must distinguish “reservation confirmed by a manager” from “guest proved control of the email address.” `confirmed_at` alone is not proof of mailbox ownership. Persist a verification marker/event for email-confirmed reservations and update `spec-models.md` accordingly.

## 6. Account closure and deletion requests

- Guests cannot permanently delete their account directly in this version. They may submit an account-closure/deletion request through the account area or contact the restaurant.
- An authorized administrator reviews the request and decides whether to deactivate the account, remove profile data, or retain/de-link reservation records needed for restaurant operations. Do not claim a legal retention period that has not been specified.
- Preserve reservation integrity and audit history. Remove or anonymize personal data only through an approved, documented action; do not cascade-delete reservations unintentionally.
- Staff cannot delete their own account. Authorized administrators handle staff deactivation or removal under the role and audit rules.
- Record request handling and administrative decisions without copying unnecessary sensitive details into logs.

## 7. Required verification criteria for the later implementation audit

- Guest account registration remains optional; anonymous visitors can reserve and confirm without registration.
- A guest cannot read, edit, cancel, or claim another account's reservations by changing an identifier.
- A guest can edit their own profile; email changes require verification before use; changing profile data does not alter existing reservation snapshots.
- A user can upload, replace, and remove only their own valid avatar; invalid/oversized files are rejected.
- Staff can edit permitted contact details/avatar but cannot change username, role, permissions, admin flags, appointment, or blocked state.
- A guest can link eligible previously email-confirmed, unlinked reservations after verifying the same email and explicitly claiming them; reservations linked to another user are never transferred.
- Reservation cancellation requires the confirmation popup and a server-side eligible-state check; replayed/stale requests do not create duplicate state changes or emails.
- Account deletion requests are handled by an authorized administrator without unintended deletion of reservation/audit records.

## 8. Related specifications

- `spec-authentication.md` — registration, sign-in, email verification, password changes/recovery, MFA, and sessions.
- `spec-roles-rbac.md` — role permissions and staff management.
- `spec-reservations.md` — booking ownership, previous-reservation claims, edits, and cancellation.
- `spec-models.md` — profile/avatar and reservation verification fields.
- `spec-mail.md` — verification and account-notification emails.
- `spec-frontend.md` — profile screens and confirmation popup.

## 9. Destructive account actions

- Submitting an account-deletion request is not the same as immediate deletion. Before submission, show a confirmation popup stating that the request will be reviewed by an administrator and that the account remains active until a decision is made.
- When an administrator approves deactivation, deletion, or anonymization, show a separate confirmation explaining the exact account data affected and which reservation/audit records will remain or be unlinked.
- The user must explicitly confirm; closing the dialog or choosing Cancel leaves the account unchanged. Follow the general destructive-action rules in `spec-frontend.md`.
