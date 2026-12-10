# 🗺️ Поетапний план переробки та дороблення (11 ітерацій)

> Кожна ітерація завершується станом **STOP** (`uv run python manage.py test` + `uv run ruff check .`). Коміт і перехід далі — **лише після підтвердження користувача**.

---

## Блок 1: Фундамент, PostgreSQL та Збереження Даних
- [x] **Ітерація 1. Харденінг `settings.py`, PostgreSQL та Резервний дамп**
  * Прибрати fallback `SECRET_KEY`, встановити `DEBUG=False`, заборонити тихий fallback на SQLite при `DEBUG=False`, додати `psycopg[binary]`, `MEDIA_ROOT` через env, налаштувати `LOGGING`.
  * Зробити резервний дамп наявного контенту (`Category`, `Tag`, `Dish`, `BlogPost`, медіа) і перевірити збереження наявного `Superadmin`.
- [x] **Ітерація 2. Нова модель ролей (RBAC), `SystemErrorLog`, `SecurityAuditLog` та Очищення `/backstage/`**
  * Винести `Chef` та інші операційні ролі з `/backstage/`. Залишити в адмінці **лише `Superadmin` і `Tech-Admin`** (із захистом від самовидалення та журналами помилок/аудиту).
  * Додати модель профілю/ролей (`manager`, `chef`, `sous_chef`, `content_manager`, `guest`) із Soft Lock.

## Блок 2: Моделі, Двомовність та Надійне Бронювання
- [x] **Ітерація 3. Посилення моделей (`CheckConstraint`, `public_id`, `occasion`, `is_archived`, `EmailOutbox`, валідатори фото)**
  * Оновити `Dish`, `Reservation` (стани `hold`/`awaiting_confirmation`/`confirmed`/`expired`, `expires_at`, `idempotency_key`, `occasion`, необов'язкові `email`/`phone` для менеджера), `BlogPost`, `AboutPageContent`.
- [x] **Ітерація 4. Двомовність (`EN` + toggle `UK`) та Popup-сповіщення**
  * Підключити `LocaleMiddleware`, `i18n_patterns`, `django-modeltranslation`, toggle `EN / UK` у хедері, `gettext` у `Dockerfile`.
  * Перевірити, що всі помилки/попередження виводяться через кастомні popup/toast без жодних браузерних `alert()`.
- [x] **Ітерація 5. Атомарне бронювання (5 хв hold + 12 год email-підтвердження) та `EmailOutbox`**
  * Реалізувати `select_for_update()`, 5-хвилинне утримання столика з таймером, реальну відправку листа підтвердження через `EmailOutbox` (`process_emails`), сторінку підтвердження за `public_id` і команду `expire_reservations`.

## Блок 3: Staff Portal (`/staff/`), Чат персоналу та Кабінет Гостя
- [x] **Ітерація 6. Вхід у Staff Portal, Кабінет `Manager-Admin` та Пошук бронювань**
  * Безпечний вхід `/staff/login/`, інтерактивна схема зали (ручне бронювання по телефону), **пошук і фільтрація бронювань** (за ім'ям, email, телефоном, датою, статусом), обробка контактів, реєстрація/призначення/блокування підлеглого персоналу.
- [x] **Ітерація 7. Кабінет кухні (`Chef` та `Sous-Chef`)**
  * Керування меню та фото (EN/UK), «Страва дня»; для `Chef` — стоп-лист, архів «Знято з продажу», призначення `Sous-Chef`.
  * **Read-Only вкладка бронювань для кухні:** кількість гостей на дату/час та мітки приводів (*Весілля*, *Урочистість* тощо).
- [x] **Ітерація 8. Кабінет `Content Manager`, сторінка `blog.html` («А чи ви знали?..») та Опціональний кабінет Гостя**
  * Керування новинами, блогом (*«Did you know?.. / А чи ви знали?..»*) зі структурованими секціями (`BlogSection`: заголовок + повторювані блоки `<h3>` підзаголовок + `<p>` текст), новий пункт меню **Blog** у хедері, сторінка «Про нас» (EN/UK + фото), підписники (`Subscribe`).
  * Опціональна реєстрація/вхід для гостя (перегляд власних бронювань).
- [x] **Ітерація 9. Внутрішній чат персоналу + Дзвіночок сповіщень (`🔔`)**
  * Моделі `StaffMessage` та `StaffMessageRead`, особисті повідомлення та загальні оголошення для персоналу, іконка дзвіночка `🔔` з лічильником непрочитаних у шапці Staff Portal.

## Блок 4: Тестування, Аудит та Деплой на Railway
- [x] **Ітерація 10. Комплексні автотести безпеки та бізнес-логіки**
  * Тести на RBAC, ізоляцію `/backstage/`, обмеження `Sous-Chef`, Read-Only кухні, Race Condition, 5 хв `hold` / 12 год `expired`, `EmailOutbox`, пошук менеджера, чат персоналу, двомовність, валідацію фото.
- [x] **Ітерація 11. Фінальний аудит та деплой (Railway + PostgreSQL + Volume + Cron)**
  * `uv run ruff check .`, `uv run python manage.py check --deploy`, перенесення збереженого контенту в PostgreSQL на Railway, налаштування роздачі `/media/` з Volume, Railway Cron (`expire_reservations`, `process_emails`) та smoke-test на `savoure.up.railway.app`.
