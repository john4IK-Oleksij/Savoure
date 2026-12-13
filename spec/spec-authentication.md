# Authentication Specification — Savoure

**Status:** Target requirements for a future implementation/review iteration. This document distinguishes observed behavior from required behavior. The current implementation is not presumed compliant until separately audited and tested.

## 1. Purpose and boundaries

Authentication establishes which account is making a request. Authorization decides what that account may do; role definitions and permissions remain in `spec-roles-rbac.md`.

This specification covers guest and staff sign-in, optional guest accounts, account email verification, password recovery, administrator MFA, session behavior, and credential-related security. It does not define the complete guest account interface, which belongs in the user-account specification, or reservation status/availability rules, which belong in `spec-reservations.md`.

## 2. Observed current behavior

The repository currently has:

- A shared username/password login at `/staff/login/` for guest and staff accounts. After login, the account is redirected according to its profile role.
- Optional guest registration using username, email, and password. Registration currently signs the new guest in immediately and does not verify ownership of the email address.
- A POST-only logout route at `/staff/logout/`.
- Staff accounts created by an authorized manager with an unusable password until an administrator or a future invitation flow sets one.
- `UserProfile.is_blocked` and Django `User.is_active` checks on protected staff views.
- No self-service password-reset or account email-verification routes found in the current URL configuration.
- Django's built-in user model and password validators, including password similarity, minimum length, common-password, and numeric-password checks.

These are observations, not proof that all routes are protected or that current behavior meets the requirements below. Verify every implementation path and direct request during the later project audit.

## 3. Guest booking must not require an account

- A visitor can submit a reservation with the required contact email without registering or signing in.
- The reservation email link confirms that specific reservation. A separate guest account is optional and exists for convenient access to the guest's own reservation history and self-service management.
- Never require a guest to create an account merely to receive or confirm a booking.
- Guest sign-in uses the existing username and password. Do not silently switch to email-as-username without a separate approved requirement.
- Public registration always creates a `guest` profile. Ignore or reject client-supplied role, `is_staff`, `is_superuser`, permissions, or account-status fields.

## 4. Guest registration and email verification

- Guest registration is optional and requires username, email, and a password that passes the configured Django password validators.
- Verify ownership of an account email once after registration. Do not ask the guest to verify again at every login.
- If a guest changes the account email, keep the old verified address as the contact address until the new address is confirmed; then switch atomically and invalidate any outstanding verification token.
- Account email verification and reservation confirmation are distinct purposes:
  - Account verification proves control of the address associated with the account.
  - Reservation confirmation proves control of the address for one particular reservation and is required for each new self-service reservation under `spec-reservations.md`.
- Where a guest explicitly links a reservation to their account, a valid reservation confirmation may also mark that same account email as verified, provided the signed token is bound to the account and reservation and cannot verify another account or address. Avoid sending a redundant second verification email for the same action.
- Verification tokens must be random or cryptographically signed, scoped to one purpose and account, expire, be single-use, and be invalidated after use or email change. Never log or expose the raw token.
- A syntactically valid email address is not proof that the mailbox exists or belongs to the user. Successful link verification is the proof.

## 5. Login and logout

- Staff and guests use username plus password at the established login entry point unless a later approved design separates the screens.
- Do not reveal whether a username exists, whether its password was wrong, or whether the account is blocked through different public login messages. Use a generic credential failure response; log the event safely.
- After successful authentication, route users to the correct area by the server-side profile role. Never accept a role or privileged redirect target from an untrusted request without validation.
- Validate any `next`/return URL against the current host and allowed destinations to prevent open redirects.
- Logout is a state-changing action and must use POST with CSRF protection. It must clear the authenticated session.
- Inactive users and soft-blocked profiles cannot establish or retain access to protected routes. Blocking a staff account must revoke or invalidate its active sessions; unblocking does not restore an old session, and the user must authenticate again.
- Role changes must take effect on the next request and invalidate sessions that could retain stale privileges.

## 6. Passwords and account recovery

- Store passwords only through Django's password APIs and configured password hashers. Never store, log, email, or display plaintext passwords.
- Enforce `validate_password()` whenever a password is set or changed, including guest registration, staff activation, and password reset.
- Provide self-service password recovery by email for accounts with a verified address. Do not make a user contact an administrator as the normal recovery path.
- Return the same public response whether or not an account exists for the submitted email. Rate-limit requests and do not reveal account status.
- Recovery links must be one-use, purpose-bound, short-lived (target: one hour), HTTPS-only in production, and invalidated by use or a subsequent password change. Do not put credentials or tokens in logs, analytics, referrer-bearing third-party pages, or confirmation messages.
- A successful password reset invalidates existing authenticated sessions and outstanding reset links. Require a fresh login; notify the account's verified address that the password changed.
- Staff without a usable password activate their account through an individual, expiring, one-use invitation/setup link sent to their verified address. Do not distribute shared or plaintext temporary passwords. Only an authorized role may issue or resend invitations; invitation rights are detailed in `spec-roles-rbac.md`.
- If an account has no access to its verified address, provide an administrator-assisted recovery process with identity checks and audit logging. Do not weaken the normal email recovery flow with security-question answers or publicly guessable personal data.

## 7. Mandatory MFA for privileged administrators

Multi-factor authentication (MFA) is required for `Superadmin` and `Tech-Admin` accounts before they can use `/backstage/` or any other privileged administration route. Staff and guest accounts do not require MFA in this version.

### Initial method

- Use a standards-based TOTP authenticator compatible with common authenticator applications. A user scans a setup QR code and enters a current code to prove enrollment.
- Do not use SMS as the required second factor. Do not implement TOTP cryptography or token validation from scratch; evaluate a maintained Django MFA package for compatibility with the locked Django version and all login routes before adding a dependency.
- Prefer phishing-resistant WebAuthn/passkeys as a possible future enhancement, but do not make them a prerequisite for the initial TOTP rollout.

### Enrollment, sign-in, and recovery

- A privileged account cannot access administration until MFA enrollment is complete and verified.
- Login requires the password and a valid second-factor challenge. There must be no password-only alternate path through Django Admin, Staff Portal redirects, direct URLs, or account recovery.
- Generate single-use recovery codes at enrollment and show them once. Store only protected representations; tell the administrator to keep them offline. Invalidate each code after use and allow regeneration only after reauthentication.
- Provide a documented recovery process for a lost authenticator. It must verify the owner's identity, revoke the lost factor and unused recovery codes, require MFA re-enrollment, and create an audit event. No permanent hidden bypass account or support override token.
- Log enrollment, disablement, recovery, failed challenges, and successful privileged sign-ins without logging passwords, TOTP seeds, recovery codes, or raw verification tokens.
- Review existing `Superadmin` and `Tech-Admin` accounts before rollout so MFA can be enabled without deleting or locking out the existing owner account. Do not weaken enforcement to preserve a password-only route.

### Package integration requirements

- Integrate MFA at the authentication boundary, not just by adding a code prompt to one page.
- Protect `/backstage/`, privileged Staff Portal actions, and every direct route after the MFA challenge. A logged-in Django session that has not completed MFA is not a fully authenticated administrator session.
- Remove or adapt any alternate login routes that bypass the second-factor challenge. Test Django Admin and custom role-based redirects explicitly.
- Keep TOTP enrollment and recovery UI within Savoure's design and localization rules; detailed presentation requirements are in `spec-frontend.md`.

## 8. Sessions and public-site identity

- Authentication state is shared by Django routes on the same host unless the architecture explicitly separates them. Logging into `/backstage/` can therefore make `request.user` authenticated on the public storefront too.
- The public header must not show the username, role, or staff/admin logout controls as if a privileged account were a guest. Guest account controls are shown only for a `guest` profile. This is a presentation safeguard, not an authorization boundary.
- Staff and administrator sessions must have an explicit, limited lifetime rather than silently relying on Django's persistent default. Set and test the policy for the custom Staff Portal and Django Admin together. Recommended starting maximum: one work shift (8 hours); reauthenticate after expiry and before sensitive account/security changes.
- Session cookies remain `Secure` in production, `HttpOnly`, and `SameSite=Lax`; authentication-changing requests require CSRF protection.
- Login must rotate the session key. Logout, password reset, account blocking/deactivation, and privileged role changes must invalidate relevant sessions.
- Do not treat closing a browser as the only expiry control; browser session-restore features can preserve browser sessions. Test actual expiry behavior on the supported deployment.

## 9. Abuse controls and audit

- Apply server-side rate limiting to login, registration, email verification, invitation, password reset, MFA challenge, and MFA recovery endpoints. Scope controls to both account identifier and network source where appropriate; avoid permanent lockouts that let an attacker deny service to a known user.
- Keep failure responses generic and avoid username/email enumeration.
- Record authentication successes, failures, blocks, password recovery, email changes, invitations, MFA events, and administrator recovery in `SecurityAuditLog` or the designated security event log.
- Logs must minimize personal data and must never contain passwords, session identifiers, TOTP secrets, recovery codes, reset tokens, or verification links.
- Detailed threat scenarios, exact rate-limit implementation, retention, alerting, and residual risks belong in `spec-security-infra.md` or the dedicated threat-model specification.

## 10. Required verification criteria

The later implementation and security audit must verify at least:

- Anonymous visitors can make a reservation without an account; account creation is optional.
- Guest login uses username/password and successful login reaches only the guest area.
- Public registration always creates a guest, even if a forged request includes privileged role or Django admin fields.
- Unverified account email cannot be used for recovery; verification is one-time, expires, is single-use, and is invalidated on address change.
- Each reservation requires its own reservation confirmation; one reservation's token cannot confirm another reservation or account.
- Incorrect credentials and unknown accounts produce non-enumerating responses.
- Password validators run during registration, invitation activation, and reset; reset tokens expire and cannot be reused.
- Blocked, inactive, or role-changed users cannot continue with stale sessions.
- Logout requires POST/CSRF and clears the session.
- MFA is enforced for both privileged roles across Django Admin and direct/custom routes; guests and non-privileged staff are not unexpectedly prompted.
- Password-only, alternate, direct-URL, or stale-session routes cannot bypass MFA.
- Lost-factor recovery revokes prior factors/codes and requires re-enrollment.
- Public pages do not expose administrator/staff identity, and admin sessions expire according to the explicitly configured limit.
- Login, reset, verification, invitation, and MFA endpoints are rate-limited and do not expose secrets in responses or logs.

## 11. Related specifications

- `spec-roles-rbac.md`: role hierarchy, authorization, staff creation and permissions.
- `spec-reservations.md`: reservation confirmation, correction, and guest management links.
- `spec-mail.md`: delivery and transactional email behavior.
- `spec-security-infra.md`: infrastructure and shared security controls.
- `spec-frontend.md`: login/registration presentation, localization, and public header behavior.
- `spec-models.md`: persistent verification/MFA/account fields if model changes are selected.

## Authenticated password changes

- Provide an authenticated change-password flow from the account profile.
- Require the current password and validate the new password with Django's configured validators. For `Superadmin` and `Tech-Admin`, require a recent password reauthentication and a valid MFA challenge.
- After success, invalidate other active sessions and outstanding reset tokens; rotate the current session securely or require a fresh sign-in according to the session policy.
- Send a security notice to the verified account email. Never include the password in the message or logs.
- Keep password-reset-by-email and authenticated password change as separate flows; neither may bypass MFA on a privileged account.
