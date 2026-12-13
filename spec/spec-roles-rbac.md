# Roles and RBAC Specification — Savoure

Savoure has three access areas:

- **Public guest site** (`EN` with `UK` toggle): home, menu with availability and Dish of the Day, interactive reservations for 12 tables, blog, About page, contact form, newsletter subscription, and an optional guest account.
- **Staff workspace** (`/staff/`): staff dashboards and internal chat/notification bell. Staff users do not receive Django Admin access through `is_staff`.
- **Restricted Django Admin** (`/backstage/`): accessible only to `Superadmin` and `Tech-Admin`.

## Role hierarchy

```mermaid
flowchart TD
    subgraph Backstage["Restricted Django Admin (/backstage/) — two roles only"]
        Superadmin["1. Superadmin (Owner; existing account must be preserved)\nFull access except self-deletion\nAppoints Tech-Admin and Manager-Admin"]
        TechAdmin["2. Tech-Admin\nDjango Admin access except changes to Superadmin\nViews system-error and security-audit logs\nCannot delete self"]
    end

    subgraph StaffWorkspace["Staff workspace (/staff/) — staff sign-in and chat"]
        Manager["3. Manager-Admin\nCreates, appoints, and blocks subordinate staff (Chef, Sous-Chef, Content Manager), including staff appointed by another manager\nManages reservations, table map, phone bookings, confirmations/cancellations, search, guest contacts"]
        Chef["4. Chef\nCreates/edits dishes and photos, sets Dish of the Day, manages stop-list/archive, appoints or removes Sous-Chef\nReads reservation guest counts and occasions"]
        SousChef["5. Sous-Chef\nCreates/edits dishes and photos, sets Dish of the Day\nReads reservation guest counts and occasions\nCannot change stop-list/archive or manage staff"]
        ContentManager["6. Content Manager\nCreates, edits, publishes, and deletes news/blog posts in EN/UK; can translate in either direction when creating or editing\nManages About page EN/UK and photos, subscribers, and newsletters\nDeletes require a consequence-warning confirmation"]
    end

    subgraph PublicSite["Public site"]
        Guest["7. Guest\nBrowses menu/blog/About, may make a reservation without an account, contacts restaurant, subscribes\nOptional account provides access to own reservation history"]
    end

    Superadmin --> TechAdmin
    Superadmin --> Manager
    Manager --> Chef
    Manager --> ContentManager
    Chef --> SousChef
```

### Authorization rules

- Enforce every permission server-side on every request and object. Hiding a link or button is not authorization.
- `Superadmin` and `Tech-Admin` are the only roles admitted to `/backstage/`; protect them from self-deletion and privilege downgrades that would strand the owner account.
- Staff roles remain `is_staff=False` unless the Django Admin policy explicitly requires otherwise; ordinary staff permissions are provided by the role-protected Staff workspace.
- `Manager-Admin` may create/appoint/block only subordinate roles (`Chef`, `Sous-Chef`, `Content Manager`), including staff originally appointed by another manager. A manager cannot promote an account to Superadmin, Tech-Admin, or Manager-Admin.
- `Chef` and `Sous-Chef` have read-only access to the limited reservation information required for kitchen planning. Do not expose guest email, phone, or special requests unless specifically required and authorized.
- A guest may access only reservations linked to that authenticated guest account. Filter at the server (`user=request.user`) and test direct-object access attempts.
- Anonymous guests may manage a reservation only with its secure reservation-specific capability; `public_id` alone is not authorization.
- Account creation, activation, blocking, role changes, and recovery follow `spec-authentication.md`.

## Logs available to `Tech-Admin` in `/backstage/`

`Tech-Admin` and `Superadmin` may review two structured logs. Log records are read-only except for changing the incident status where permitted.

1. **`SystemErrorLog` (technical incidents):**
   - `timestamp`, `error_code` (for example HTTP `500`, `404`, `403`, `EMAIL_DELIVERY_ERROR`, `DB_ERROR`), `triggered_by` (user and role, or anonymous), IP address, `path` (URL and HTTP method), `summary`, sanitized technical `traceback`, and `status` (`new`, `investigating`, `resolved`).
   - Never store passwords, session IDs, reset/verification links, MFA secrets/recovery codes, API keys, or other credentials.
2. **`SecurityAuditLog` (security and business audit events):**
   - `timestamp`, `actor`, `action` (failed login, account block, role change, unauthorized-access attempt, reservation-state change, MFA enrollment/recovery), `target`, `ip_address`, and secret-free JSON `details`.

## Internal staff chat (`🔔`)

- Available only to active staff with an authorized Staff workspace role.
- Supports direct messages (`recipient`), messages to a role (`target_role`), and broadcasts (`recipient=NULL`).
- Calculate unread count using `StaffMessageRead` with `UniqueConstraint(message, user)`.
- Guests cannot view, send, or infer the existence/content of staff messages.
