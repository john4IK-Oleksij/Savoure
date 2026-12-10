# 🔐 Інфраструктура та Безпека

> Конкретні перевірювані заходи проти типових ризиків; твердження про сертифіковану відповідність OWASP або GDPR не робляться.

---

## 1. Інфраструктура (PostgreSQL, Railway Volume, Cron)

1. **PostgreSQL у продакшні (без тихого fallback):**
   * При `DEBUG=False` відсутній або не-PostgreSQL `DATABASE_URL` зупиняє запуск із явною помилкою.
   * SQLite дозволено **виключно** при `DEBUG=True` (локальна розробка).
2. **Railway Volume та роздача `/media/` при `DEBUG=False`:**
   * `MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(BASE_DIR / "media")))`.
   * Контрольована роздача публічних зображень (`dishes/`, `blog/`, `site/`) при `DEBUG=False`: тільки `JPG/JPEG/PNG/WEBP`, без лістингу директорій і без symlink-ів.
3. **Поштова підсистема (`EmailOutbox`):**
   * Детальна специфікація — у [spec-mail.md](spec-mail.md).
4. **Планувальник (Railway Cron):**
   * `python manage.py expire_reservations` (кожні **5 хв**) — звільняє прострочені 5-хвилинні `hold` та 12-годинні `awaiting_confirmation`.
   * `python manage.py process_emails` (кожні **1–5 хв**) — досилає листи з `EmailOutbox` при тимчасових збоях SMTP.

---

## 2. Основні заходи безпеки (10 перевірюваних вимог)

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
