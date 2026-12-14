FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install gettext for Django i18n (.po -> .mo compilation)
RUN apt-get update && apt-get install -y --no-install-recommends gettext && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY . .

# Compile Django i18n message catalogs (.po -> .mo) during image build
RUN SECRET_KEY=build-only-i18n-placeholder DEBUG=True python manage.py compilemessages

# Collect static files via WhiteNoise (build-time only; runtime still enforces real SECRET_KEY & PostgreSQL)
RUN SECRET_KEY=build-only-collectstatic-placeholder DEBUG=True python manage.py collectstatic --noinput

# Pre-populate media dishes so uploaded images are baked in and never lost
RUN mkdir -p media/dishes media/dishes/2026/11 && \
    cp static/dish-list/* media/dishes/ && \
    cp static/dish-list/* media/dishes/2026/11/

EXPOSE 8000

# sh -c ensures the dynamic $PORT provided by Railway is properly expanded by the shell
CMD sh -c "python manage.py migrate && gunicorn config.wsgi:application --bind 0.0.0.0:\${PORT:-8000}"
