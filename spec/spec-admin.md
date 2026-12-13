# Administration Specification — Savoure

## 1. Purpose and boundaries

This document defines the restricted Django Admin at `/backstage/`: who may enter it, which administrative records and actions it exposes, how privileged accounts are protected, and how administrative changes are confirmed and audited.

It does not replace the role matrix in [spec-roles-rbac.md](spec-roles-rbac.md), authentication and MFA requirements in [spec-authentication.md](spec-authentication.md), account workflows in [spec-user-accounts.md](spec-user-accounts.md), reservation lifecycle rules in [spec-reservations.md](spec-reservations.md), or data retention and security controls in [spec-models.md](spec-models.md) and [spec-security-infra.md](spec-security-infra.md). If a rule conflicts, security requirements and explicit role restrictions take precedence over a generic Django Admin permission.

`/backstage/` is for privileged configuration, oversight, and exceptional corrections. Daily staff workflows belong in the role-protected Staff Portal at `/staff/`.

## 2. Current implementation observed

The current project uses Django Admin at `/backstage/`. Its registered sections include users, blog posts and About-page content, menu categories/dishes/tags, reservations, contact messages, newsletter subscribers, system-error logs, and security-audit logs.

The current code already:

- limits `/backstage/` access through Django staff/superuser flags synchronized from `UserProfile.role`;
- gives `Superadmin` superuser access and currently grants `Tech-Admin` all Django permissions;
- prevents an administrator from deleting their own account; self-deactivation protection is incomplete because restoring `is_active` is not persisted when the role-derived access flags remain unchanged;
- makes `SecurityAuditLog` read-only and disallows adding records manually;
- disallows manually adding `SystemErrorLog` records, while allowing its status to be edited;
- provides reservation list actions for confirm, cancel, and complete, plus inline editing of status and table number.

These are observations of existing code, not proof that every requirement below is already enforced. In particular, the current user admin does not fully prevent self-demotion; reservation list actions update multiple records immediately; and the broad Tech-Admin permissions do not yet express the Superadmin exclusion defined here. The implementation must be brought into line with this specification.

## 3. Backstage access and privileged accounts

1. Only active accounts with the `Superadmin` or `Tech-Admin` role may access any `/backstage/` route. Enforce access server-side on every request. Staff Portal roles and guests must not receive Django `is_staff` or `is_superuser` access merely because they have Staff Portal permissions.
2. There is exactly one active `Superadmin` account. The application must enforce this invariant in the account-management workflow and data layer where feasible; concurrent or crafted requests must not create two active Superadmins.
3. `Tech-Admin` may administer every other account and all other Backstage-managed records, but must have no ability to affect the Superadmin account. This includes no editing, deleting, deactivating, blocking, changing its role or password, resetting its MFA, changing its permissions, or using bulk actions that include it. Its record may be visible read-only if operationally necessary.
4. The Superadmin cannot delete, deactivate, block, or downgrade their own account through ordinary forms, actions, APIs, or bulk actions. Do not allow the last Superadmin to be removed or lose access through any alternate path.
5. To hand over ownership, the current Superadmin must use a dedicated, auditable transfer flow: select an eligible recipient, require the recipient's explicit acceptance, re-authenticate the current Superadmin and require MFA, state the outgoing account's resulting role, show the consequences, and confirm the transfer. Apply the ownership change atomically so the system never has zero or two active Superadmins. A normal role-edit form must not substitute for this handover.
6. Only the current Superadmin may initiate or approve this transfer. A Tech-Admin cannot initiate, approve, or bypass it. Log the initiator, recipient, time, outcome, and resulting role without logging secrets.
7. Require TOTP MFA for every Backstage route and sensitive administrative action, as specified in `spec-authentication.md`. A successful Django login alone is insufficient.
8. Use explicit allow-lists for Tech-Admin permissions. Do not grant `Permission.objects.all()` or automatically grant newly introduced permissions; a future permission must not silently expand Tech-Admin access. The exclusion of Superadmin protections must be enforced in object-level checks and all bulk/custom actions, not only hidden in the interface.

## 4. User administration

1. The Users section must clearly display each account's assigned Savoure role, account-active state, block state, and Backstage/Staff Portal access state. Do not rely on Django Groups as the user-facing role model; Savoure roles come from `UserProfile.role` and are defined in `spec-roles-rbac.md`.
2. Provide role filters or dedicated role views, including at minimum: all users, guests, Superadmins, Tech-Admins, Manager-Admins, Chefs, Sous-Chefs, and Content Managers. Filters must be applied on the server and combine safely with search, active/block state, and pagination.
3. Creating or changing a role must update Django access flags and permissions consistently in one transaction. Reject any role/flag combination that would bypass Savoure RBAC. Record the actor, target, previous role/access state, new role/access state, timestamp, and reason where the action is privileged.
4. Apply the Superadmin protections in Section 3 to individual edits, password/MFA actions, deactivation, blocking, deletion, and bulk operations. Tech-Admin must receive an explicit denial for any action against the Superadmin, including crafted requests.
5. Do not give users a self-service path to grant themselves roles, permissions, `is_staff`, or `is_superuser`.
6. Staff appointment and day-to-day staff management follow `spec-roles-rbac.md`. The Backstage account list is not a substitute for the restricted Staff Portal workflows.

## 5. Reservation administration and staff duties

1. `Manager-Admin` is responsible for daily reservation operations in the Staff Portal: view and search reservations, create a reservation for a phone booking, edit permitted booking details, communicate with the guest, and perform allowed state transitions. Enforce these permissions server-side. Chefs receive only the minimum read-only kitchen information defined in `spec-roles-rbac.md`.
2. Guests' contact details and special requests are visible only to roles with an operational need. Do not expose full guest contact data to Chef or Sous-Chef merely because they can see kitchen counts or occasions.
3. In `/backstage/`, reservation access is for Superadmin and Tech-Admin oversight or exceptional correction. It does not grant ordinary staff access and does not replace the Manager-Admin workflow.
4. Every reservation state transition must be performed for one reservation at a time and require an explicit confirmation showing the reservation, current state, proposed state, and consequences. Do not offer a bulk status-change action. A user must not be able to change status through a list-editable field that bypasses this confirmation.
5. Validate every transition against `spec-reservations.md`; reject invalid or stale transitions server-side. Concurrent requests must not produce duplicate confirmation/cancellation effects. Send or queue associated messages only once and record the actor and state change.
6. Creating or editing a phone booking must capture the staff actor and indicate that the booking was entered on behalf of the guest. Do not represent an unverified email address as confirmed.

## 6. Content and other registered records

1. Keep day-to-day content work in the appropriate Content Manager workflow. Backstage access to content is privileged oversight/correction, subject to the same audit and deletion rules.
2. Preserve deleted or withdrawn content as an inactive/archived historical record where practical, with its author, creation/publication history, deletion or withdrawal actor, timestamp, and reason. Removing content from public display must not erase the audit history.
3. Reservation cancellation, completion, or removal from active lists must retain a history of the booking and its state changes. Do not hard-delete a reservation through ordinary Backstage operations.
4. Contact messages and newsletter subscriber records may contain personal data. Restrict access to the roles with a defined operational need. Unsubscribe must stop future mailings without erasing any separately required audit evidence.
5. `SecurityAuditLog` is append-only from the application perspective: never allow adding, editing, or deleting its records through Backstage. `SystemErrorLog` entries cannot be manually created or have their technical details edited; an authorized administrator may update only incident status and an incident note if the model supports one.
6. Do not add a generic “purge history” button. A separate retention process may permanently remove or anonymize records only under an approved retention policy, with legal/accounting/statistical retention requirements respected. Retention periods and which fields can be anonymized must be defined in the relevant data specification before purge is implemented. A Superadmin's confirmation alone does not override a mandatory retention period.

## 7. Destructive and high-impact actions

1. Before every delete, permanent purge, account removal, ownership handover, bulk operation, or other high-impact action, show a clear confirmation screen or modal. State the exact target, affected related records, whether the action is reversible, and what history will remain. Default to cancel; do not use browser `alert()`, `confirm()`, or `prompt()`.
2. Apply confirmation to each target individually for reservation state changes. For an explicitly supported bulk deletion of eligible non-reservation records, the confirmation must enumerate the selected records and all known cascade effects; do not silently include protected records.
3. Prefer archive/soft-delete for content and operational records. Permanent deletion is an exceptional retention operation, not the normal delete action. If a legal or accounting record must be retained, deletion/anonymization must preserve the required record and its audit trail.
4. Protect against forged or stale confirmations: use POST for mutations, CSRF protection, re-check permissions and current record state at submission, and make retries safe/idempotent.
5. Every high-impact action must create an immutable audit event with actor, role, timestamp, action, target, outcome, and safe before/after details. Never log passwords, tokens, MFA secrets/recovery codes, session identifiers, or reset/verification links.

## 8. Required verification scenarios

Before treating this specification as implemented, automated tests and a manual role-based review must verify at least:

- a guest and each Staff Portal role are denied every `/backstage/` route, including direct URLs;
- only the single active Superadmin and eligible Tech-Admins can enter Backstage, and MFA cannot be bypassed through alternate routes;
- Tech-Admin is denied all read/write/action paths that could change the Superadmin account, including forged object IDs and mixed bulk selections;
- Superadmin self-delete, self-deactivation, self-blocking, and self-demotion are denied through forms, actions, and direct POST requests;
- ownership handover requires recipient acceptance and MFA, is audited, is atomic, and cannot leave zero or two active Superadmins;
- role filters return the correct accounts and do not leak records across permissions;
- Manager-Admin can create/edit phone bookings and perform only allowed individual transitions; unauthorized roles cannot;
- every reservation transition displays a per-record confirmation, rejects invalid/stale transitions, and is audited exactly once;
- content withdrawal preserves history; routine deletion cannot hard-delete reservations or audit records;
- confirmation pages show targets and consequences; canceling leaves data unchanged; retrying a completed action does not duplicate its effects;
- administrator actions create audit events, while audit records remain immutable through the UI and endpoints.

## 9. Decisions still required before implementing purge

The product owner must define retention periods and the legally required fields for reservations, contact messages, account records, and financial/statistical history before permanent purge or anonymization rules are implemented. Until then, ordinary admin flows must archive or deactivate records and preserve their history; they must not invent a retention duration.
