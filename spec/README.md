# 📜 SPECS: Savoure — Навігація по специфікації

> **Технічна специфікація — цільовий стан проєкту.**
> **Призначення:** веб-платформа ресторану вишуканої кухні (*fine dining*) на [savoure.up.railway.app](https://savoure.up.railway.app/) (двомовна вітрина, інтерактивне бронювання столиків, Staff Portal для персоналу та закритий `/backstage/`).
> **Стек:** Python 3.11+, Django 5.2+, `psycopg[binary]`, `django-modeltranslation`, `dj-database-url`, `whitenoise`, `uv`, `Ruff`, **PostgreSQL** і **Railway Volume** у продакшні; SQLite допускається виключно для локальної розробки. Точні залежності — у `pyproject.toml` та `uv.lock`.
> **Мови інтерфейсу:** двомовний сайт — **англійська (`en`)** за замовчуванням + перемикач (toggle) на **українську (`uk`)** у шапці сайту.

---

## 🗂️ Карта специфікацій (`spec/`)

Перед роботою над задачею AI-агент читає **тільки релевантні файли** з цієї папки:

| Файл | Коли читати |
| :--- | :--- |
| [spec-frontend.md](spec-frontend.md) | Робота з шаблонами, CSS, JS, модалками (`notifications.js`), медіа, двомовністю (`EN/UK`) |
| [spec-authentication.md](spec-authentication.md) | Вхід, реєстрація, підтвердження email, пароль, MFA та сесії |
| [spec-user-accounts.md](spec-user-accounts.md) | Профілі гостей і персоналу, дані акаунта, бронювання в кабінеті та запити на видалення |
| [spec-roles-rbac.md](spec-roles-rbac.md) | Ролі, права доступу, `/backstage/`, `/staff/`, чат персоналу (`🔔`), аудит |
| [spec-admin.md](spec-admin.md) | Суворі правила `/backstage/`, Superadmin handover, фільтри користувачів, адміністративні дії та історія |
| [spec-error-handling.md](spec-error-handling.md) | Зрозумілі помилки, HTTP/JSON-відповіді, безпечні журнали, сповіщення Tech-Admin і повтори |
| [spec-models.md](spec-models.md) | Зміни в моделях БД (`core`, `menu`, `reservations`, `blog`), міграції, констрейнти |
| [spec-reservations.md](spec-reservations.md) | Логіка бронювання, 5 хв `hold`, 12 год `awaiting_confirmation`, `expire_reservations` |
| [spec-mail.md](spec-mail.md) | Відправка листів, `EmailOutbox`, SMTP/API провайдер, шаблони листів, `process_emails`, розсилка |
| [spec-security-infra.md](spec-security-infra.md) | Інфраструктура, конфігурація, наскрізні контролі безпеки та критерії перевірки |
| [spec-security-threat-model.md](spec-security-threat-model.md) | Активи, межі довіри, сценарії атак, поточні прогалини та докази перевірки |
| [spec-roadmap.md](spec-roadmap.md) | Поетапний план ітерацій та статус виконання |

---

## ⚙️ Правила робочого процесу (Workflow)

1. **Робочі гілки та перегляд:** зміни для `main` готуються в окремій гілці через pull request. Перед перемиканням гілок перевіряйте та зберігайте незакомічені зміни. Автор не може схвалити власний PR; схвалення Copilot не є людським. Власник погодив підготовку автоматичного злиття своїх PR за умовами в `README.md`; воно не вважається працюючим, доки його не опубліковано й не перевірено.
2. **Збереження наявного `Superadmin` та контенту:** наявний акаунт `Superadmin` не видаляється і не втрачається; інші користувачі коректно переводяться з `/backstage/` у кабінети на сайті (`/staff/`). Перед переходом на PostgreSQL робиться резервний дамп усіх наявних даних (`Category`, `Tag`, `Dish`, `BlogPost`, медіа).
3. **Суворий цикл ітерацій (STOP-gate):** кожна ітерація завершується станом **STOP** і перевіркою в терміналі:
   ```bash
   uv run python manage.py test
   uv run ruff check .
   ```
   Коміт і перехід до наступної ітерації — **лише після підтвердження користувача**.
4. **Дані та секрети:** нуль секретів, паролів і персональних даних у Git. Новий `Superadmin` (за потреби) створюється виключно через `python manage.py createsuperuser`.
