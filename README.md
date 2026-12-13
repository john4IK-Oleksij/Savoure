# 🍷 SAVOURE — Haute Cuisine & Restaurant Management System

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.2%20%2F%206.1-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![Railway](https://img.shields.io/badge/Deploy-Railway-0B0D0E?logo=railway&logoColor=white)](https://railway.app/)

**Savoure** — веб-сервіс для ресторану вишуканої паризької кухні (*fine dining*), із гостьовим інтерфейсом та панелями для персоналу.

* **Живий продакшн:** [https://savoure.up.railway.app/](https://savoure.up.railway.app/)
* **Панель керування:** [https://savoure.up.railway.app/backstage/](https://savoure.up.railway.app/backstage/)
* **Повна технічна документація:** [`SAVOURE_PROJECT_FULL_ANALYSIS_AND_ROADMAP.txt`](file:///d:/Projects/Savoure/SAVOURE_PROJECT_FULL_ANALYSIS_AND_ROADMAP.txt)

---

## 🏛️ Цілі розробки (Developer & Agent Benchmark)

Наведені принципи є цілями, а не підтвердженням відповідності поточної реалізації. Правила роботи агента — в `AGENTS.md`, вимоги до модулів — у `spec/`.

1. **Ізоляція секретів (Zero Secrets in Git):**
   * Жодних захардкоджених паролів, API-ключів, персональних даних чи секретних ключів у репозиторії.
   * Конфігурація читається суворо з середовища (`.env` або Railway Variables). На продакшні заборонено використовувати тестовий `SECRET_KEY`.
2. **Максимальна безпека кук (Cookie Hardening):**
   * Сесійні куки передаються виключно з прапорцем `HttpOnly` (захист від викрадення через XSS) та `Secure` (передача тільки через шифрований HTTPS).
   * Захист від міжсайтових атак через `SameSite=Lax`.
3. **Захист від ін'єкцій (XSS / SQLi / CSRF):**
   * Усі запити до БД — виключно через параметризовані запити Django ORM.
   * Усі форми захищені `{% csrf_token %}`.
   * Усі динамічні HTML-фрагменти екрануються через `format_html()` — сирий `mark_safe()` на клієнтських даних суворо заборонений.
4. **Прогресивне покращення та легкість клієнта (Zero-Weight Architecture):**
   * Жодних важких сторонніх бібліотек на зразок jQuery чи Axios там, де достатньо нативного сучасного JavaScript ES6+ (`fetch()`, CSS `:has()`).
   * Будь-яка форма працює як через плавний фоновий запит без перезавантаження сторінки, так і через стандартний серверний fallback при вимкненому JS.
5. **Передбачуваність та обробка помилок (Defensive Error Handling):**
   * Форматування дат використовує безпечні ASCII-специфікатори, що виключає збої `UnicodeEncodeError` системної локалі на різних ОС.
   * Захист цілісності бази даних від збоїв при спробі повторної підписки або дублювання унікальних полів.

---

## 🗺️ Roadmap & Ітерації

Історичний план — у [spec/spec-roadmap.md](spec/spec-roadmap.md). Його позначки не підтверджують реалізацію, якість чи безпеку: кожну вимогу потрібно перевіряти за кодом і тестами.

---

## 🛠️ Швидкий старт для розробника

### 1. Клонування та налаштування оточення
```bash
git clone https://github.com/john4IK-Oleksij/Savoure.git
cd Savoure
uv venv
uv pip install -r requirements.txt
```

### 2. Створення локального файлу змінних середовища (`.env`)
```env
DEBUG=True
SECRET_KEY=local-dev-secret-key-savoure-2026
ALLOWED_HOSTS=localhost,127.0.0.1,testserver
DATABASE_URL=sqlite:///db.sqlite3
```

### 3. Запуск міграцій та локального сервера
```bash
python manage.py migrate
python manage.py runserver
```
Сайт буде доступний за адресою: `http://127.0.0.1:8000/`  
Панель керування: `http://127.0.0.1:8000/backstage/`

Листи підтвердження бронювань зберігаються в черзі. Для її обробки запустіть
`uv run python manage.py process_emails`; у продакшні налаштуйте періодичний
запуск цієї команди та SMTP-провайдера. Без SMTP локально листи виводяться в консоль.

### 4. Перевірки розробника
```bash
# Перевірка стилю та відсутності помилок лінтера:
uv run ruff check .

# Перевірка цілісності системи Django:
uv run python manage.py check

# Перевірка конфігурації Django перед деплоєм (не повний аудит безпеки):
uv run python manage.py check --deploy
```

---

## 📜 Ліцензія та авторство
* **Проєкт:** Savoure Fine Dining Restaurant.
* **Архітектура та реалізація:** Senior Fullstack Developer / Tech Lead.
* **Безпека:** Потребує перевірки за конкретними вимогами та умовами розгортання.
