# Етап 1: встановлення залежностей у віртуальне середовище
FROM python:3.13-slim AS builder

RUN python -m venv /venv
COPY requirements.txt .
RUN /venv/bin/pip install --no-cache-dir --require-hashes -r requirements.txt

# Етап 2: фінальний образ лише із середовищем та кодом
FROM python:3.13-slim

ENV PATH="/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLASK_APP=app

RUN useradd --system --no-create-home appuser
WORKDIR /srv

COPY --from=builder /venv /venv
COPY app ./app
COPY migrations ./migrations
COPY docker-entrypoint.sh ./

USER appuser
EXPOSE 8080

# Спершу застосовуються міграції, потім запускається сервер.
# Стан зберігається в БД, тому воркерів може бути кілька
ENTRYPOINT ["sh", "/srv/docker-entrypoint.sh"]
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "2", "--threads", "4", "--worker-tmp-dir", "/dev/shm", "--no-control-socket", "--access-logfile", "-", "app:create_app()"]
