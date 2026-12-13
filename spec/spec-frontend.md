# Frontend Standards and Architecture — Savoure

> [!WARNING]
> **Do not invent a new visual style or approximate the existing design.**
> - Do not break Savoure's visual identity, replace the established design with a simplified improvised layout, or layer a third-party UI framework such as Bootstrap or Tailwind over the existing styles.
> - New interfaces—including staff workspaces, staff chat and its notification bell (`🔔`), the `EN/UK` language switch, reservation confirmation, and the optional guest account—must follow Savoure's design system.
> - Do not use browser `alert()`, `confirm()`, or `prompt()`. Show errors, warnings, action confirmations, and security statuses through Savoure's custom popups, modals, or toasts (`notifications.js`).
> - Do not hard-code database-managed content in HTML or Git. Dishes, dish photos, blog posts, and About-page content are managed through the database and the appropriate role's workspace; media files use the configured persistent media storage.
> - After model changes, create migrations and verify preservation of existing content using an isolated test dataset. Do not destroy the existing database or the existing Superadmin account.

## 1. Django templates

- Public pages and staff workspaces use native Django templates under `templates/` and static assets under `static/`.
- Use `{% static %}`, `{% url %}`, and `{% trans %}` for static assets, routes, and translatable interface text.

## 2. Semantic HTML and CSS (BEM / Clean CSS)

- Use semantic HTML5.
- Give elements purposeful classes and style components through their classes. Do not rely on long descendant-selector chains such as `a > h3 > span` to apply component styles.
- Do not use `!important` or inline `style="..."` attributes in templates, except for dynamic coordinates required by the dining-room map.
- Cards, buttons, and content blocks must not jump on hover; do not use hover effects such as `transform: translateY(...)` for that purpose.
- Hide the default visible side scrollbar while preserving accessible scrolling and keyboard navigation.
- When the page scrolls or a section is open, visually identify the corresponding navigation item where relevant (for example Contact, Blog, or News).

## 3. Media and SVG

- Dish and blog images are uploaded through the appropriate staff workspace, stored through the configured media storage, and rendered with semantic `<img>` elements, meaningful `alt` text, and `loading="lazy"` where appropriate.
- Links using `target="_blank"` must also use `rel="noopener noreferrer"`.

## 4. Dynamic behavior (Vanilla JavaScript ES6+)

- Use native JavaScript and `fetch()` for the dining-room map (12 tables), the five-minute table-hold timer, newsletter subscription, manager reservation search, and the staff-chat notification indicator.
- State-changing requests must include Django CSRF protection. Forms must continue to work through a normal server-rendered fallback when JavaScript is unavailable.
- Never insert untrusted external data with `innerHTML`. Use `textContent` or server-rendered templates.

## 5. Bilingual interface (`en` + `uk`)

- English is the default (`LANGUAGE_CODE = "en"`); provide a clear `EN / UK` language toggle using Django's `set_language` and `i18n_patterns` as appropriate.
- Mark static interface text for translation and keep Ukrainian translations in `locale/uk/LC_MESSAGES/django.po`.
- Database-managed content uses `django-modeltranslation` fields (`_en` / `_uk`).

## 6. Public-facing identity and reservation guidance

- Do not display the label **“Staff Portal”** in the public site header or on a guest-facing login/registration screen. Use Savoure branding and guest-oriented language there. The label may appear inside protected staff pages where it helps employees identify their workspace.
- Do not present an authenticated staff member or administrator as a guest account in the public header. Show guest account controls only for an authenticated `guest` profile. Staff and administrator navigation belongs inside their protected workspaces. This presentation rule does not replace server-side authorization or end an active session.
- Near the reservation email field, explain why email confirmation is required in a small, accessible, non-blocking hint or popover. Make the explanation available before submission in English and Ukrainian. Do not interrupt the form with a modal.
- Suggested English copy: “We’ll email you a one-time link to confirm this reservation. Please check the address: unconfirmed requests expire after 12 hours.”
- Suggested Ukrainian copy: “Ми надішлемо на цю адресу одноразове посилання, щоб підтвердити бронювання. Перевірте адресу: непідтверджені заявки автоматично спливають через 12 годин.”
- Use browser email-input validation for immediate feedback and server-side validation as the authoritative check. Syntax validation does not prove that the mailbox exists or belongs to the guest; the signed confirmation link proves control of the address for that reservation.

## 7. Profile and cancellation interface

- Provide a profile area for guests and staff with display name, contact email, phone, and avatar controls. Password changes follow `spec-authentication.md`; role, permissions, and block status are not self-editable.
- Show avatar upload/replacement/removal controls with accessible labels, upload progress/error states, and a neutral default when no avatar is set.
- In the guest reservation list, present a clear **Cancel reservation** action only for eligible reservations. Before submitting, show a Savoure confirmation popup that identifies the reservation, explains that cancellation releases the table, and offers **Keep reservation** and **Cancel reservation**.
- Do not use browser `confirm()`. Closing the popup, pressing Escape, or choosing **Keep reservation** must leave the booking unchanged. Use keyboard-accessible focus handling and localized EN/UK text.
- The same cancellation confirmation must be available from a secure email management link; do not require account registration to cancel an anonymous booking.
- Show a success notification after confirmed cancellation and an error notification if the server rejects it. A loading/double-click state must prevent duplicate submissions while the request is in progress.

## 8. Destructive-action warnings and confirmation

- Before any permanent delete or other destructive action in the public site, staff workspace, or Django Admin, show a Savoure confirmation popup/modal or a dedicated server-rendered confirmation page that explains the specific consequences.
- Identify the exact target by name/title and state what will happen: for example, removal from the public site, permanent loss of the record, deletion of translations/sections, release of a reservation table, or effect on linked records. Do not claim an action is reversible if it is not.
- If the action is a soft delete/archive that can be restored, clearly say that it is not permanent and explain how an authorized user can restore it.
- Provide clear **Cancel/Keep** and **Confirm delete/action** choices. Closing the popup, pressing Escape, or choosing Cancel must leave data unchanged. The safe option receives default focus.
- Do not use the browser's native `confirm()`. Require an explicit confirmation before sending the state-changing POST request. The server must still enforce authorization, CSRF, valid state transitions, and any required reauthentication.
- Apply this rule to single-item and bulk deletion, article/media/user deletion, account-closure actions, and reservation cancellation. For articles, name the article and explain what happens to its public page, translations, sections, and associated image according to the actual storage/deletion policy.
- Make the popup accessible by keyboard and screen reader, and localize its content in English and Ukrainian.

## 9. Article translation in create and edit forms

- Provide automatic translation tools on both the article-creation form and the article-edit form.
- Support both directions with explicit controls: **Translate EN → UK** and **Translate UK → EN**. The Content Manager may write the first draft in either language.
- Translate the article title, short description/excerpt, and each structured section's subtitle and body while preserving section order and structure (`H3` + paragraph pairs).
- By default, fill only empty target-language fields. If the target field already contains text, ask before replacing it and identify that the existing translation will be overwritten. Never silently discard manual edits.
- Translation is a draft operation: show the result in editable fields for human review; do not auto-save, publish, or change the publication state.
- Preserve source text and existing target text if the translation service fails or returns incomplete results. Show a clear error and allow the user to retry.
- Send translation requests through the server-side service. Keep provider credentials out of browser code and responses; follow the existing CSRF and rate-limit requirements.
- If only some sections are selected/filled, map each source field to the corresponding target field without reordering, duplicating, or dropping sections.
