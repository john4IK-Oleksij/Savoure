# 🗄️ Специфікація моделей даних

> Усі текстові поля контенту підтримують двомовність (`_en`, `_uk`) через `django-modeltranslation`.
> Усі `ImageField` проходять валідацію формату (`JPG`, `PNG`, `WEBP`) через `Pillow` та обмеження розміру (макс. **5 МБ**).

---

## 1. Користувачі, Ролі, Чат персоналу та Аудит (`core`)

* **`User` / `UserProfile`:**
  * `role`: `superadmin`, `tech_admin`, `manager`, `chef`, `sous_chef`, `content_manager`, `guest`.
  * `phone`, `is_blocked` (Soft Lock із миттєвою інвалідацією сесій), `blocked_reason`, `appointed_by`.
* **`StaffMessage` (Внутрішній чат персоналу):**
  * `sender` (FK `User`), `recipient` (FK `User`, `null=True` — якщо `NULL`, це загальне оголошення для всього персоналу), `target_role` (опціонально — повідомлення конкретній групі ролей), `subject`, `body`, `created_at`.
* **`StaffMessageRead`:**
  * `message` (FK), `user` (FK), `read_at` (`UniqueConstraint(message, user)` — точний лічильник непрочитаних на дзвіночку `🔔`).
* **`SystemErrorLog`** та **`SecurityAuditLog`** (деталі полів у [spec-roles-rbac.md](spec-roles-rbac.md)).

---

## 2. Меню ресторану (`menu`)

* **`Category`:**
  * `name` (`_en`, `_uk`), `slug`, `order`.
* **`Tag`:**
  * `name` (`_en`, `_uk`), `badge_color` (валідований HEX `#RRGGBB`).
* **`Dish`:**
  * `title`, `description` (`_en`, `_uk`), `slug`, `category`, `tags`.
  * `price` (`CheckConstraint: price > 0`), `weight_grams` (`CheckConstraint: weight_grams > 0`), `spiciness`.
  * `is_available` (стоп-лист — `Chef`+), `is_archived` («Знято з продажу» — `Chef`+), `is_dish_of_the_day` («Страва дня» — `Chef` / `Sous-Chef`).
  * `image` (`ImageField(upload_to="dishes/%Y/%m/")` із валідатором JPG/PNG/WEBP, макс. 5 МБ).

---

## 3. Бронювання, Комунікація та Поштова черга (`reservations`)

* **`Reservation`:**
  * `public_id` (`UUIDField`), `idempotency_key` (`CharField`, unique, nullable — захист від дублів при повторному кліку/обриві зв'язку).
  * `user` (`ForeignKey(User, null=True, blank=True)` — якщо гість зареєстрований).
  * `source`: `website_guest` або `manager_phone`.
  * `name`, `email` (обов'язкове для `website_guest`, опціональне для `manager_phone`), `phone` (опціональне для `manager_phone`).
  * `date`, `time`, `guests` (`CheckConstraint: 1..8`), `table_number` (`CheckConstraint: 1..12`).
  * `occasion`: `none`, `wedding` (Весілля), `celebration` (Урочистість), `birthday` (День народження), `romance` (Романтична вечеря), `business` — **видно Шефу та Су-шефу (Read-Only)**.
  * `special_request` (побажання).
  * `status`: `hold` (5 хв), `awaiting_confirmation` (12 год), `confirmed`, `cancelled`, `expired`, `completed`.
  * `expires_at` (`DateTimeField`, nullable — час автоматичного звільнення для `hold` / `awaiting_confirmation`).
  * `confirmed_at`, `created_by`.
  * **Частковий `UniqueConstraint`** на `(date, time, table_number)` для активних статусів (`hold`, `awaiting_confirmation`, `confirmed`), коли `table_number IS NOT NULL`.
* **`EmailOutbox`** (деталі в [spec-mail.md](spec-mail.md)):
  * `recipient_email`, `subject`, `body_text`, `body_html`, `status` (`pending`, `sending`, `accepted`, `failed`), `attempts`, `last_error`, `created_at`, `sent_at`.
* **`ContactMessage`:** звернення зі сторінки контактів.
* **`NewsletterSubscriber`:** підписники розсилки (`email`, `unsubscribe_token`, `is_active`).

---

## 4. Блог та Контент (`blog`)

* **`BlogPost`:**
  * `title`, `description`, `content` (`_en`, `_uk`), `slug`, `category` (`news`, `did_you_know`), `image` (валідатор JPG/PNG/WEBP, 5 МБ), `author`, `is_published`, `published_at`.
  * Структуровані секції (`BlogSection`): заголовок + повторювані блоки `<h3>` підзаголовок + `<p>` текст.
* **`AboutPageContent`:**
  * `title`, `subtitle`, `body` (`_en`, `_uk`), `image` (валідатор), `updated_at`, `updated_by`.
