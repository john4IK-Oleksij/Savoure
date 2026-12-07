# 📜 SPECS: Savoure — Haute Cuisine Restaurant, Interactive Reservations & Staff Portal

> **Технічна специфікація — цільовий стан проєкту.** Поточний код у репозиторії може ще не відповідати цим вимогам; перехід між етапами переробки потребує підтвердження користувача.
> **Призначення:** веб-платформа ресторану вишуканої кухні (*fine dining*) на [savoure.up.railway.app](https://savoure.up.railway.app/) (двомовна вітрина, інтерактивне бронювання столиків, Staff Portal для персоналу та закритий `/backstage/`).
> **Стек:** Python 3.11+, Django 5.2+, `psycopg[binary]`, `django-modeltranslation`, `dj-database-url`, `whitenoise`, `uv`, `Ruff`, **PostgreSQL** і **Railway Volume** у продакшні; SQLite допускається виключно для локальної розробки. Точні залежності — у `pyproject.toml` та `uv.lock`.
> **Мови інтерфейсу:** двомовний сайт — **англійська (`en`)** за замовчуванням + акуратний перемикач (toggle) на **українську (`uk`)** у шапці сайту.
> **Пошта:** реальна відправка листів підтвердження бронювання через налаштованого провайдера (SMTP/API) із відстеженням статусу (`pending / sending / accepted / failed`); прийняття листа провайдером не гарантує доставки у вхідні.
> **Безпека:** конкретні перевірювані заходи проти типових ризиків; твердження про сертифіковану відповідність OWASP або GDPR не робляться.

---

## 🎨 Стандарти верстки та Frontend-архітектура (Обов'язковий стандарт)

> [!WARNING]
> **Warning! Сувора заборона на верстку «з голови» та «на око»:**
> - **КАТЕГОРИЧНО ЗАБОРОНЕНО** ламати існуючий візуальний стиль Savoure, робити «власну спрощену верстку з голови» або підключати сторонні UI-фреймворки (Bootstrap/Tailwind) поверх авторських стилів.
> - Усі нові інтерфейси (Staff Portal, внутрішній чат персоналу з дзвіночком `🔔`, перемикач мови `EN/UK`, сторінка підтвердження бронювання, кабінет гостя) наслідують дизайн-систему Savoure.
> - **Жодних браузерних `alert()`, `confirm()`, `prompt()`:** усі помилки, попередження, підтвердження дій і статуси безпеки виводяться виключно через кастомні **popup-вікна / модалки та тости** (`notifications.js`).
> - **Жодної статичної контентної інформації в HTML та Git:** страви, фото страв, статті блогу, тексти «Про нас» завантажуються з БД / Railway Volume через відповідні кабінети ролей, а не хардкодяться в HTML.
> - Після зміни моделей створювати міграції та перевіряти збереження наявного контенту на ізольованому тестовому наборі, не знищуючи наявну базу та наявного `Superadmin`.

1. **Чистий Django Templates:**
   * Усі сторінки вітрини та Staff Portal працюють на нативних Django-шаблонах (`templates/` + `static/`) із `{% static %}`, `{% url %}` та `{% trans %}`.
2. **Семантика та стилі (BEM / Clean CSS):**
   * Чистий семантичний HTML5, заборонено `!important` та inline-стилі `style="..."` у шаблонах (крім динамічних координат схеми зали).
   * На картках, кнопках і блоках заборонено «стрибання» при наведенні (`transform: translateY(...)`).
3. **Медіа та SVG:**
   * Фото страв і блогу зберігаються в БД (`ImageField`) на Railway Volume, завантажуються через кабінети ролей (`Chef`, `Sous-Chef`, `Content Manager`) і виводяться через семантичний `<img>` (`alt`, `loading="lazy"`).
   * Посилання з `target="_blank"` обов'язково містять `rel="noopener noreferrer"`.
4. **Динамічні взаємодії (Vanilla JS ES6+):**
   * Схема зали (12 столиків), таймер утримання столика (5 хв), підписка на розсилку, пошук менеджера та індикатор дзвіночка чату (`🔔`) працюють через нативний `fetch()` із CSRF-токеном та серверним fallback.
   * Сувора заборона вставки зовнішніх даних через `innerHTML` — лише `textContent` або серверний рендеринг.
5. **Двомовність (`en` + `uk`):**
   * Основна мова — **англійська (`LANGUAGE_CODE = "en"`)**, у хедері — акуратний toggle `EN / UK` (`set_language` + `i18n_patterns`).
   * Статичні тексти — `{% trans %}` + `locale/uk/LC_MESSAGES/django.po`; контент із БД — `django-modeltranslation` (`_en` / `_uk`).

---

## ⚙️ Правила робочого процесу (Workflow)

1. **Робота в існуючому репозиторії без зайвих гілок:** розробка ведеться послідовно на поточній гілці проєкту `Savoure` (`savoure.up.railway.app`).
2. **Збереження наявного `Superadmin` та контенту:** наявний акаунт `Superadmin` не видаляється і не втрачається; інші користувачі коректно переводяться з `/backstage/` у кабінети на сайті (`/staff/`). Перед переходом на PostgreSQL робиться резервний дамп усіх наявних даних (`Category`, `Tag`, `Dish`, `BlogPost`, медіа).
3. **Суворий цикл ітерацій (STOP-gate):** кожна ітерація завершується станом **STOP** і перевіркою в терміналі (`uv run python manage.py test`, `uv run ruff check .`). Коміт і перехід до наступної ітерації — **лише після підтвердження користувача**.
4. **Дані та секрети:** нуль секретів, паролів і персональних даних у Git. Новий `Superadmin` (за потреби) створюється виключно через `python manage.py createsuperuser`.

---

## 1. Загальний опис проєкту та ключові механіки

**«Savoure»** поєднує:
- **двомовну вітрину для гостей** (`EN` + toggle `UK`): головна, меню зі стоп-листом і «Стравою дня», інтерактивне бронювання столиків (12 столиків), блог *«Did you know?.. / А ви знали?..»*, сторінка «Про нас», контакти, **підписка на розсилку (`Subscribe`)** та **опціональний кабінет гостя** (реєстрація за бажанням);
- **Staff Portal (`/staff/`) на сайті** (без доступу до Django Admin): кабінети для `Manager-Admin`, `Chef`, `Sous-Chef`, `Content Manager` + **внутрішній чат персоналу з дзвіночком сповіщень (`🔔`)**;
- **закритий Django Admin (`/backstage/`)**: виключно для **`Superadmin`** та **`Tech-Admin`**.

### Життєвий цикл бронювання (захист від вичерпання столиків та фейкових заявок):
1. **Тимчасове утримання столика — 5 хвилин (`hold`):**
   * Коли гість обирає столик на схемі сайту, створюється коротке серверне утримання на **5 хвилин** (у UI показується таймер).
   * Якщо гість не відправив форму протягом 5 хвилин — утримання автоматично анулюється, столик повертається у вільні.
2. **Самостійне бронювання з підтвердженням по пошті — 12 годин (`awaiting_confirmation`):**
   * Після відправки форми гість обов'язково вказує реальний `email`.
   * Бронь отримує статус `awaiting_confirmation`, а система надсилає реальний лист із **підписаним одноразовим посиланням підтвердження** (`TimestampSigner`, дія **12 годин**).
   * Якщо гість клікнув посилання (або менеджер підтвердив вручну) протягом 12 годин → статус **`confirmed`**.
   * Якщо **не підтверджено за 12 годин** → автоматичне скасування (**`expired`**), столик звільняється. Фейкова пошта не зможе заблокувати столик.
3. **Ручне бронювання Менеджером-адміністратором (`manager_phone`):**
   * Після дзвінка гостя менеджер заповнює схему столиків у Staff Portal напряму; `email` і `phone` **необов'язкові** — фіксується лише те, що надав гість. Статус одразу `confirmed` (або `pending`).
4. **Автоматичне очищення прострочень (Cron + Lazy Check):**
   * Прострочення (5 хв для `hold` та 12 год для `awaiting_confirmation`) перевіряється як при зверненні до схеми зали, так і періодичною management-командою `python manage.py expire_reservations` (Railway Cron кожні 5 хв).

---

## 2. Модель акторів та ієрархія ролей (RBAC)

```mermaid
flowchart TD
    subgraph Backstage["🔒 Django Admin (/backstage/) — Тільки 2 ролі"]
        Superadmin["1. Superadmin (Власник — вже існує, зберегти!)\n- Повний доступ до всього, крім самовидалення\n- Призначає Tech-Admin та Manager-Admin"]
        TechAdmin["2. Tech-Admin (Техадмін)\n- Повний доступ до /backstage/\n- Журнал системних помилок та Security Audit Log\n- Захист від самовидалення"]
    end

    subgraph StaffPortal["🍽️ Staff Portal (/staff/) — Вхід на сайті + Чат персоналу (🔔)"]
        Manager["3. Manager-Admin (Менеджер-адміністратор)\n- Персонал: реєструє/призначає/блокує підлеглих\n  (Chef, Sous-Chef, Content Manager), навіть якщо призначив не він\n- Бронювання: схема зали, ручне бронювання (без обов'язк. email/тел),\n  підтвердження/скасування, ПОШУК (ім'я, email, тел, дата)\n- Комунікація з гостями (контакти, пошта)"]
        Chef["4. Chef (Шеф-кухар)\n- Меню: додає/редагує страви, фото, 'Страва дня'\n- Стоп-лист (немає в наявності) + Архів ('Знято з продажу')\n- Призначає/знімає Sous-Chef\n- Бачить бронювання (Read-Only): кількість гостей та\n  приводи ('Весілля', 'Урочистість' тощо)"]
        SousChef["5. Sous-Chef (Су-шеф)\n- Меню: додає/редагує страви, фото, 'Страва дня'\n- Бачить бронювання (Read-Only): кількість гостей і приводи\n- НЕ може нічого блокувати (ні стоп-лист, ні архів, ні персонал)"]
        ContentMgr["6. Content Manager (Контент-менеджер)\n- Новини та Блог ('А ви знали?..')\n- Сторінка 'Про нас' (EN/UK + фото)\n- Підписники та розсилки (Subscribe)"]
    end

    subgraph PublicSite["🌐 Публічний сайт"]
        Guest["7. Guest (Гість)\n- Перегляд меню (EN/UK), блогу, 'Про нас'\n- Бронювання (5 хв hold + 12 год email-підтвердження)\n- Контакти, підписка Subscribe\n- Опціональна реєстрація (за бажанням: історія власних бронювань)"]
    end

    Superadmin --> TechAdmin
    Superadmin --> Manager
    Manager --> Chef
    Manager --> ContentMgr
    Chef --> SousChef
```

### Що саме бачить `Tech-Admin` у `/backstage/` (Журнал помилок та Аудит):
У `/backstage/` для `Tech-Admin` (і `Superadmin`) доступні два структуровані журнали (Read-Only з можливістю змінити статус інциденту):
1. **`SystemErrorLog` (Технічні помилки):**
   - `timestamp` (дата й точний час), `error_code` (HTTP `500`, `404`, `403`, `SMTP_ERROR`, `DB_ERROR`), `triggered_by` (користувач + роль або `Anonymous` + IP), `path` (URL і HTTP-метод), `summary` (короткий опис помилки), `traceback` (технічний стек без паролів/секретів), `status` (`new` / `investigating` / `resolved`).
2. **`SecurityAuditLog` (Події безпеки та бізнес-аудит):**
   - `timestamp`, `actor`, `action` (невдалий вхід, блокування працівника, зміна ролі, спроба несанкціонованого доступу, зміна статусу бронювання), `target`, `ip_address`, `details` (JSON без секретів).

---

## 3. Специфікація моделей даних

### 3.1. Користувачі, Ролі, Чат персоналу та Аудит (`core`)
* **`User` / `UserProfile`:**
  * `role`: `superadmin`, `tech_admin`, `manager`, `chef`, `sous_chef`, `content_manager`, `guest`.
  * `phone`, `is_blocked` (Soft Lock із миттєвою інвалідацією сесій), `blocked_reason`, `appointed_by`.
* **`StaffMessage` (Внутрішній чат персоналу):**
  * `sender` (FK `User`), `recipient` (FK `User`, `null=True` — якщо `NULL`, це загальне оголошення для всього персоналу), `target_role` (опціонально — повідомлення конкретній групі ролей), `subject`, `body`, `created_at`.
* **`StaffMessageRead`:** `message` (FK), `user` (FK), `read_at` (`UniqueConstraint(message, user)` — забезпечує точний лічильник непрочитаних на дзвіночку `🔔`).
* **`SystemErrorLog`** та **`SecurityAuditLog`** (описано вище).

### 3.2. Меню ресторану (`menu`)
* **`Category`**: `name` (`_en`, `_uk`), `slug`, `order`.
* **`Tag`**: `name` (`_en`, `_uk`), `badge_color` (валідований HEX `#RRGGBB`).
* **`Dish`**:
  * `title`, `description` (`_en`, `_uk`), `slug`, `category`, `tags`.
  * `price` (`CheckConstraint: price > 0`), `weight_grams` (`CheckConstraint: weight_grams > 0`), `spiciness`.
  * `is_available` (стоп-лист — `Chef`+), `is_archived` («Знято з продажу» — `Chef`+), `is_dish_of_the_day` («Страва дня» — `Chef` / `Sous-Chef`).
  * `image` (`ImageField(upload_to="dishes/%Y/%m/")` із валідатором JPG/PNG/WEBP, макс. 5 МБ).

### 3.3. Бронювання, Комунікація та Поштова черга (`reservations`)
* **`Reservation`**:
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
* **`EmailOutbox` (Надійна черга листів із `spec-correct.md`):**
  * `recipient_email`, `subject`, `body_text`, `body_html`, `status` (`pending`, `sending`, `accepted`, `failed`), `attempts`, `last_error`, `created_at`, `sent_at`.
* **`ContactMessage`**, **`NewsletterSubscriber`** (із `unsubscribe_token` та `is_active`).

### 3.4. Блог та Контент (`blog`)
* **`BlogPost`**: `title`, `description`, `content` (`_en`, `_uk`), `slug`, `category` (`news`, `did_you_know`), `image` (валідатор JPG/PNG/WEBP, 5 МБ), `author`, `is_published`, `published_at`.
* **`AboutPageContent`**: `title`, `subtitle`, `body` (`_en`, `_uk`), `image` (валідатор), `updated_at`, `updated_by`.

---

## 4. Інфраструктура, PostgreSQL, Volume та Пошта (уроки з `spec-correct.md`)

1. **PostgreSQL у продакшні (без тихого fallback):**
   * При `DEBUG=False` відсутній або не-PostgreSQL `DATABASE_URL` зупиняє запуск із явною помилкою. SQLite дозволено лише при `DEBUG=True`.
2. **Railway Volume та роздача `/media/` при `DEBUG=False`:**
   * `MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(BASE_DIR / "media")))`.
   * Налаштовується контрольована роздача публічних зображень (`dishes/`, `blog/`, `site/`) при `DEBUG=False` (тільки JPG/JPEG/PNG/WEBP, без лістингу директорій і symlink-ів).
3. **Поштова підсистема (`EmailOutbox`):**
   * Завдання на лист записується в `EmailOutbox` в одній транзакції зі створенням броні; сама відправка виконується **поза транзакцією** (тайм-аут 10 с, до 3 спроб, без блокування БД).
   * Локальні тести використовують ізольований email backend і не надсилають реальних листів.
4. **Планувальник (Railway Cron):**
   * `python manage.py expire_reservations` (кожні 5 хв) — звільняє прострочені 5-хвилинні `hold` та 12-годинні `awaiting_confirmation`.
   * `python manage.py process_emails` (кожні 1–5 хв) — досилає листи з `EmailOutbox` при тимчасових збоях SMTP.

---

## 5. 🔐 Основні заходи безпеки (10 перевірюваних вимог)

1. **Zero Hardcoded Credentials:** `SECRET_KEY` обов'язково з env (без fallback). `.env` у `.gitignore`.
2. **Production-Safe `DEBUG` та Заголовки:** `DEBUG = False` дефолт; `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, HTTPS, `Secure/HttpOnly/SameSite=Lax` cookies, `X_FRAME_OPTIONS = "DENY"`, `nosniff`, HSTS.
3. **Суворий RBAC, Anti-Escalation та IDOR:**
   * `/backstage/` закрито для всіх, крім `Superadmin` і `Tech-Admin` (`is_staff=False` для персоналу на сайті).
   * `Superadmin` і `Tech-Admin` захищені від самовидалення.
   * `Manager-Admin` керує лише підлеглими ролями; `Sous-Chef` не має доступу до блокувань/архіву; `Chef`/`Sous-Chef` бачать бронювання лише Read-Only.
   * Зареєстрований `Guest` бачить виключно власні бронювання (`get_queryset().filter(user=request.user)`).
4. **XSS & Popup-Only UI:** автоекранування шаблонів, `format_html()`, `textContent` у JS, жодного `innerHTML` на зовнішніх даних і жодних браузерних `alert()`.
5. **Race Condition & Idempotency:** `transaction.atomic()` + `select_for_update()` + частковий `UniqueConstraint` у PostgreSQL + `idempotency_key` на формі бронювання.
6. **Email Header Injection Prevention:** очищення `\r`, `\n` у темах листів і `validate_email()`.
7. **Brute-Force & Rate Limiting:** обмеження частоти запитів на вхід (`/staff/login/`, `/login/`), публічне бронювання, контакти та розсилку (з чесною документацією обмежень локального кешу для multi-worker Railway та рекомендацією Railway Edge Rules для `/backstage/`).
8. **Mass Assignment Protection:** явні `fields` у всіх формах.
9. **Файлова безпека:** перевірка розміру (5 МБ) та реального формату зображення через `Pillow` (не довіряти лише розширенню/MIME).
10. **Сесії та Аудит:** інвалідація сесій при блокуванні працівника (`is_blocked=True`) та зміні пароля; логування подій у `SystemErrorLog` та `SecurityAuditLog` без запису секретів і паролів.

---

## 6. 🗺️ Поетапний план переробки та дороблення (11 ітерацій)

> Кожна ітерація завершується станом **STOP** (`uv run python manage.py test` + `uv run ruff check .`). Коміт і перехід далі — **лише після підтвердження користувача**.

### Блок 1: Фундамент, PostgreSQL та Збереження Даних
- [x] **Ітерація 1. Харденінг `settings.py`, PostgreSQL та Резервний дамп**
  * Прибрати fallback `SECRET_KEY`, встановити `DEBUG=False`, заборонити тихий fallback на SQLite при `DEBUG=False`, додати `psycopg[binary]`, `MEDIA_ROOT` через env, налаштувати `LOGGING`.
  * Зробити резервний дамп наявного контенту (`Category`, `Tag`, `Dish`, `BlogPost`, медіа) і перевірити збереження наявного `Superadmin`.
- [x] **Ітерація 2. Нова модель ролей (RBAC), `SystemErrorLog`, `SecurityAuditLog` та Очищення `/backstage/`**
  * Винести `Chef` та інші операційні ролі з `/backstage/`. Залишити в адмінці **лише `Superadmin` і `Tech-Admin`** (із захистом від самовидалення та журналами помилок/аудиту).
  * Додати модель профілю/ролей (`manager`, `chef`, `sous_chef`, `content_manager`, `guest`) із Soft Lock.

### Блок 2: Моделі, Двомовність та Надійне Бронювання
- [x] **Ітерація 3. Посилення моделей (`CheckConstraint`, `public_id`, `occasion`, `is_archived`, `EmailOutbox`, валідатори фото)**
  * Оновити `Dish`, `Reservation` (стани `hold`/`awaiting_confirmation`/`confirmed`/`expired`, `expires_at`, `idempotency_key`, `occasion`, необов'язкові `email`/`phone` для менеджера), `BlogPost`, `AboutPageContent`.
- [x] **Ітерація 4. Двомовність (`EN` + toggle `UK`) та Popup-сповіщення**
  * Підключити `LocaleMiddleware`, `i18n_patterns`, `django-modeltranslation`, toggle `EN / UK` у хедері, `gettext` у `Dockerfile`.
  * Перевірити, що всі помилки/попередження виводяться через кастомні popup/toast без жодних браузерних `alert()`.
- [x] **Ітерація 5. Атомарне бронювання (5 хв hold + 12 год email-підтвердження) та `EmailOutbox`**
  * Реалізувати `select_for_update()`, 5-хвилинне утримання столика з таймером, реальну відправку листа підтвердження через `EmailOutbox` (`process_emails`), сторінку підтвердження за `public_id` і команду `expire_reservations`.

### Блок 3: Staff Portal (`/staff/`), Чат персоналу та Кабінет Гостя
- [x] **Ітерація 6. Вхід у Staff Portal, Кабінет `Manager-Admin` та Пошук бронювань**
  * Безпечний вхід `/staff/login/`, інтерактивна схема зали (ручне бронювання по телефону), **пошук і фільтрація бронювань** (за ім'ям, email, телефоном, датою, статусом), обробка контактів, реєстрація/призначення/блокування підлеглого персоналу.
- [ ] **Ітерація 7. Кабінет кухні (`Chef` та `Sous-Chef`)**
  * Керування меню та фото (EN/UK), «Страва дня»; для `Chef` — стоп-лист, архів «Знято з продажу», призначення `Sous-Chef`.
  * **Read-Only вкладка бронювань для кухні:** кількість гостей на дату/час та мітки приводів (*Весілля*, *Урочистість* тощо).
- [ ] **Ітерація 8. Кабінет `Content Manager`, сторінка `blog.html` («А чи ви знали?..») та Опціональний кабінет Гостя**
  * Керування новинами, блогом (*«Did you know?.. / А чи ви знали?..»*) зі структурованими секціями (`BlogSection`: заголовок + повторювані блоки `<h3>` підзаголовок + `<p>` текст), новий пункт меню **Blog** у хедері, сторінка «Про нас» (EN/UK + фото), підписники (`Subscribe`).
  * Опціональна реєстрація/вхід для гостя (перегляд власних бронювань).
- [ ] **Ітерація 9. Внутрішній чат персоналу + Дзвіночок сповіщень (`🔔`)**
  * Моделі `StaffMessage` та `StaffMessageRead`, особисті повідомлення та загальні оголошення для персоналу, іконка дзвіночка `🔔` з лічильником непрочитаних у шапці Staff Portal.

### Блок 4: Тестування, Аудит та Деплой на Railway
- [ ] **Ітерація 10. Комплексні автотести безпеки та бізнес-логіки**
  * Тести на RBAC, ізоляцію `/backstage/`, обмеження `Sous-Chef`, Read-Only кухні, Race Condition, 5 хв `hold` / 12 год `expired`, `EmailOutbox`, пошук менеджера, чат персоналу, двомовність, валідацію фото.
- [ ] **Ітерація 11. Фінальний аудит та деплой (Railway + PostgreSQL + Volume + Cron)**
  * `uv run ruff check .`, `uv run python manage.py check --deploy`, перенесення збереженого контенту в PostgreSQL на Railway, налаштування роздачі `/media/` з Volume, Railway Cron (`expire_reservations`, `process_emails`) та smoke-test на `savoure.up.railway.app`.
