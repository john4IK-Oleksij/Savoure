# Data Model Specification — Savoure

> All user-facing content text must support English and Ukrainian through `django-modeltranslation` (`_en`, `_uk`) where indicated. Every `ImageField` must validate actual image format (`JPG`, `PNG`, `WEBP`) with Pillow and enforce a maximum size of **5 MB**.

## 1. Users, roles, staff chat, and audit (`core`)

- **`User` / `UserProfile`:**
  - `role`: `superadmin`, `tech_admin`, `manager`, `chef`, `sous_chef`, `content_manager`, or `guest`.
  - `first_name` / `last_name` or an equivalent display name; `phone`; optional `avatar`; `is_blocked` (soft lock with prompt session invalidation); `blocked_reason`; and `appointed_by`.
  - Persist account email-verification state and timestamp as required by `spec-authentication.md`. Do not store raw verification tokens.
  - Store MFA device/recovery state through the selected maintained MFA integration; do not store raw recovery codes. Final model ownership must be reconciled with the package selected during implementation.
- **`StaffMessage` (internal staff chat):** `sender` (FK to `User`), `recipient` (nullable FK; `NULL` means a broadcast to all staff), optional `target_role`, `subject`, `body`, and `created_at`.
- **`StaffMessageRead`:** `message` (FK), `user` (FK), and `read_at`; use `UniqueConstraint(message, user)` for accurate unread counts on the notification bell (`🔔`).
- **`SystemErrorLog` and `SecurityAuditLog`:** see the field and access requirements in [spec-roles-rbac.md](spec-roles-rbac.md) and security controls in [spec-security-infra.md](spec-security-infra.md).

## 2. Restaurant menu (`menu`)

- **`Category`:** bilingual `name` (`_en`, `_uk`), `slug`, and `order`.
- **`Tag`:** bilingual `name` (`_en`, `_uk`) and validated HEX `badge_color` (`#RRGGBB`).
- **`Dish`:**
  - bilingual `title` and `description` (`_en`, `_uk`), `slug`, `category`, and `tags`;
  - `price` with `CheckConstraint: price > 0`, `weight_grams` with `CheckConstraint: weight_grams > 0`, and `spiciness`;
  - `is_available` (stop-list control for Chef and above), `is_archived` (removed from sale; Chef and above), and `is_dish_of_the_day` (Chef / Sous-Chef);
  - `image` stored under `dishes/%Y/%m/` and validated as JPG/PNG/WEBP, maximum 5 MB.

## 3. Reservations, communication, and email queue (`reservations`)

- **`Reservation`:**
  - `public_id` (`UUIDField`), `idempotency_key` (unique, nullable; prevents duplicate submissions after retry or connection loss), and an email-ownership verification timestamp/event distinct from `confirmed_at` (manager confirmation alone does not prove email ownership);
  - optional `user` FK (`null=True`, `blank=True`) for a signed-in guest; a reservation does not require an account;
  - `source`: `website_guest` or `manager_phone`;
  - `name`, `email` (required for `website_guest`, optional for `manager_phone`), and optional manager-booking `phone`;
  - `date`, `time`, `guests` (`CheckConstraint: 1..8`), and `table_number` (`CheckConstraint: 1..12`);
  - `occasion`: `none`, `wedding`, `celebration`, `birthday`, `romance`, or `business`; Chef and Sous-Chef see the occasion read-only;
  - `special_request`;
  - `status`: `hold`, `awaiting_confirmation`, `confirmed`, `cancelled`, `expired`, or `completed`;
  - nullable `expires_at` for temporary holds and unconfirmed reservations, plus `confirmed_at` and `created_by`;
  - partial `UniqueConstraint` on `(date, time, table_number)` for active statuses (`hold`, `awaiting_confirmation`, `confirmed`) when `table_number IS NOT NULL`.
  - Do not rely on `public_id` alone to authorize management. Any anonymous edit/cancel capability must be represented by a separate secure signed token/link as described in `spec-reservations.md`.
- **`EmailOutbox`:** see [spec-mail.md](spec-mail.md). Fields include `recipient_email`, `subject`, `body_text`, optional `body_html`, `status` (`pending`, `sending`, `accepted`, `failed`), `attempts`, sanitized `last_error`, `created_at`, and `sent_at`.
- **`ContactMessage`:** a message submitted through the contact page.
- **`NewsletterSubscriber`:** subscriber email, non-reversible/secure `unsubscribe_token`, and `is_active`.

## 4. Blog and site content (`blog`)

- **`BlogPost`:** bilingual `title`, `description`, and `content` (`_en`, `_uk`), `slug`, `category` (`news`, `did_you_know`), validated image (JPG/PNG/WEBP, maximum 5 MB), `author`, `is_published`, and `published_at`.
- **`BlogSection`:** structured post sections consisting of a heading and repeatable `<h3>` subtitle plus `<p>` text blocks.
- **`AboutPageContent`:** bilingual `title`, `subtitle`, and `body` (`_en`, `_uk`), validated image, `updated_at`, and `updated_by`.
