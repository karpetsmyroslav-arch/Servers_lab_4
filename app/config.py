import os
from datetime import timedelta

from argon2.profiles import RFC_9106_LOW_MEMORY
from sqlalchemy import URL, make_url


def database_url(database=None):
    """Адреса БД: DATABASE_URL або змінні середовища POSTGRES_*.

    Значення за замовчуванням збігаються з docker-compose.yaml, тож для
    локальної розробки достатньо запустити контейнер db. database замінює
    назву БД в адресі (тести працюють з окремою БД).
    """
    if os.environ.get("DATABASE_URL"):
        url = make_url(os.environ["DATABASE_URL"]).set(drivername="postgresql+psycopg")
    else:
        url = URL.create(
            "postgresql+psycopg",
            username=os.environ.get("POSTGRES_USER", "expense"),
            password=os.environ.get("POSTGRES_PASSWORD", "expense"),
            host=os.environ.get("POSTGRES_HOST", "localhost"),
            port=int(os.environ.get("POSTGRES_PORT", "5432")),
            database=os.environ.get("POSTGRES_DB", "expense"),
        )
    return url.set(database=database) if database else url


def make_config(database=None):
    """Налаштування застосунку зі змінних середовища.

    JWT_SECRET_KEY не має значення за замовчуванням: без нього застосунок
    не запуститься, щоб випадково не підписувати токени відомим ключем.
    """
    expires_minutes = int(os.environ.get("JWT_ACCESS_TOKEN_EXPIRES_MINUTES", "60"))
    return {
        "JWT_SECRET_KEY": os.environ.get("JWT_SECRET_KEY"),
        "JWT_ACCESS_TOKEN_EXPIRES": timedelta(minutes=expires_minutes),
        # Токен лише в заголовку Authorization; без cookie не потрібен і CSRF-захист
        "JWT_TOKEN_LOCATION": ["headers"],
        "JWT_COOKIE_CSRF_PROTECT": False,
        # Argon2id, рекомендований профіль RFC 9106: 64 МіБ пам'яті, 3 проходи
        "ARGON2_TIME_COST": RFC_9106_LOW_MEMORY.time_cost,
        "ARGON2_MEMORY_COST": RFC_9106_LOW_MEMORY.memory_cost,
        "ARGON2_PARALLELISM": RFC_9106_LOW_MEMORY.parallelism,
        "SQLALCHEMY_DATABASE_URI": database_url(database),
        "SQLALCHEMY_ENGINE_OPTIONS": {
            # Перевіряти з'єднання перед використанням: БД могла перезапуститися
            "pool_pre_ping": True,
            # Час у відповідях завжди в UTC незалежно від налаштувань сервера
            "connect_args": {"options": "-c timezone=UTC"},
        },
    }
