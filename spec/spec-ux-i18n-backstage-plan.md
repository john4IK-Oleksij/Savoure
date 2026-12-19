# Savoure — UX, i18n, Map & Backstage Polish Plan

This document defines a focused set of iterations to address UI/UX, internationalization (EN/UK), map embed CSP, and `/backstage/` operational improvements requested by the owner.

> Note: News publishing is already implemented in the Content Manager workspace (`News` / `Did you know?..` with `H3 + P` sections and auto-translation), so it is excluded from this plan.

---

## Iteration 16 — Restore Map Embed (CSP `frame-src`) & Clean Menu Language

**Problem:**
- `SAVOURE_CSP_HEADER` in `core/middleware.py` sets `default-src 'self'` without `frame-src`, which blocks the embedded map `<iframe>` on `/location/`.
- On `/menu/` (and menu sections), category tabs and dish cards display mixed languages (e.g. `Закуски (Appetizers)` and `(вага 250 г)` when active language is `EN`).

**Implementation:**
1. Inspect the map embed origin in `templates/core/` (e.g. `https://www.google.com` / `https://maps.google.com` / `https://www.openstreetmap.org`) and add an explicit `frame-src` allowlist in `core/middleware.py` (never `*`).
2. Add a test verifying `Content-Security-Policy` allows the map origin while keeping `frame-ancestors 'none'`.
3. Update menu category display and dish weight formatting so only the active language (`EN` or `UK`) is shown:
   - Category tabs & badges: show `name_uk` when `CURRENT_LANG == 'uk'`, `name_en` when `CURRENT_LANG == 'en'` (strip/split bilingual `"Укр (Eng)"` legacy strings if needed or use dedicated localized fields).
   - Weight suffix: `(weight 250 g)` in `EN` vs `(вага 250 г)` in `UK`.
4. Verify `templates/core/about.html` renders from `AboutPage` DB records (`title_en`/`title_uk`, `body_en`/`body_uk`) and document how to edit it in `/backstage/` & Content Manager.

**Verification:**
- `GET /location/` renders the map iframe without CSP block.
- `GET /menu/` in `EN` contains zero Cyrillic category/weight strings; in `UK` contains localized Ukrainian labels.

---

## Iteration 17 — Backstage UX: Default Today Floorplan, Role Grouping, Occasion Badges & Unread Indicators

**Problem:**
- In `/backstage/reservations/reservation/`, the floorplan defaults to the latest/nearest reservation date (e.g. `09.01.2027`) instead of today's date.
- In `/backstage/auth/user/`, all users are shown in one flat list without quick grouping/filtering by role (`Managers`, `Chefs`, `Content Managers`, `Guests`).
- In `/backstage/reservations/reservation/`, occasion badges (`romantic`, `new year`, `Заручини`, `родинна зустріч`) mostly share the same blue color instead of distinct color-coded badges.
- `/backstage/` has no numeric badge indicator in the sidebar/top bar for unread/pending items (new contact messages, pending reservations, unresolved system errors).

**Implementation:**
1. **Floorplan default date:** Default the floorplan date selector to `timezone.localdate()` (today), showing `0` bookings if none exist today, while keeping the date picker/filter to jump to any future/past date.
2. **Users role grouping (confirmed):** Add separate left-sidebar items in `/backstage/` via proxy models (`Managers`, `Chefs`, `Content Managers`, `Guests`) in `core/models.py` + `core/admin.py` (with `list_filter` on `Users` as well), preserving all Superadmin/Tech-Admin RBAC protections.
3. **Color-coded occasion badges:** Add distinct CSS classes (no inline `style="..."`) in `static/css/` for occasions/keywords:
   - `romantic` / `Романтична вечеря` → red/rose
   - `anniversary` / `річниця` / `Заручини` → orange/amber
   - `birthday` / `День народження` → purple/violet
   - `business` / `Ділова зустріч` → slate/blue
   - `wedding` / `Весілля` → gold
   - `celebration` / `new year` / `родинна зустріч` → teal/emerald
4. **Backstage numeric notification badges (confirmed — all 3):** Add a lightweight context processor / custom admin sidebar template (`templates/admin/nav_sidebar.html`) displaying numeric badges for:
   - unprocessed `ContactMessage` (`is_processed=False`);
   - pending / awaiting confirmation `Reservation` (`status__in=['awaiting_confirmation', 'pending']`);
   - unresolved `SystemErrorLog` (`status='new'`).

**Verification:**
- Tests for floorplan default date = today, role filter queryset, occasion badge CSS classes, and admin sidebar/header unread counters.

---

## Iteration 18 — Full Bilingual i18n (EN / UK) Across Public Pages, Staff Workspaces, Chat & Backstage

**Problem:**
- Switching language (`EN` / `UK`) currently leaves many static UI labels, headings, contact info labels, forms, staff dashboards, chat UI, and `/backstage/` mixed between English and Ukrainian.
- Maintaining two separate copies of every HTML file would duplicate markup and double maintenance cost.

**Recommended Architecture (No duplicate HTML files):**
- Use **single HTML templates** with Django's built-in `{% load i18n %}` + `{% trans "..." %}` / `{% blocktrans %}` and compiled `.po`/`.mo` catalogs (`locale/uk/LC_MESSAGES/django.po`, `locale/en/LC_MESSAGES/django.po`).
- Keep **editable restaurant content** (About, News/Blog, Menu categories & dishes) in DB with `*_en` / `*_uk` fields; keep Contact details / Opening hours in templates translated via `{% trans %}` (confirmed — no `SiteSettings` model).
- Ensure `LocaleMiddleware` + session/cookie language applies consistently to:
  1. Public pages (`index`, `menu`, `location`, `about`, `blog/news`, `reservations`, `contact`, `footer`, `header`, page `<title>`).
  2. Staff workspaces (`manager`, `kitchen`, `content`, `guest`, `chat`).
  3. `/backstage/` Django admin (Django ships with built-in `uk` and `en` admin translations; custom labels/model `verbose_name` wrapped in `gettext_lazy`).

**Verification:**
- `uv run python manage.py compilemessages` succeeds cleanly.
- Automated HTTP tests switch language between `en` and `uk` and verify key pages render in the active language without mixed-language UI chrome.
