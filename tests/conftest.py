import os

import pytest
from flask_jwt_extended import create_access_token
from flask_migrate import downgrade, upgrade
from sqlalchemy import create_engine, text

# Ключ для тестів, якщо його не задано ззовні (у CI задається змінною)
os.environ.setdefault("JWT_SECRET_KEY", "pytest-only-secret-key-0123456789abcdef")

from app import create_app  # noqa: E402 - після встановлення змінної
from app.config import database_url, make_config  # noqa: E402
from app.models import Account, Role, User, db  # noqa: E402
from app.security import access_token_claims, hash_password  # noqa: E402

# Окрема БД, щоб тести не чіпали дані локальної розробки
TEST_DATABASE = database_url().database + "_test"
PASSWORD = "correct horse battery staple"
# Той самий Argon2id, але з мінімальною вартістю: тести перевіряють логіку,
# а не стійкість до перебору, і так виконуються в рази швидше
FAST_ARGON2 = {"ARGON2_TIME_COST": 1, "ARGON2_MEMORY_COST": 8, "ARGON2_PARALLELISM": 1}


def make_test_config():
    return make_config(TEST_DATABASE) | FAST_ARGON2


def ensure_test_database():
    engine = create_engine(database_url("postgres"), isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        exists = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": TEST_DATABASE},
        )
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{TEST_DATABASE}"'))
    engine.dispose()


@pytest.fixture(scope="session")
def app():
    """Застосунок із тестовою БД, схему якої створюють міграції.

    Міграції проганяються вниз до нуля і знову вгору, тож downgrade теж
    перевіряється при кожному запуску тестів.
    """
    ensure_test_database()
    app = create_app(make_test_config())
    with app.app_context():
        upgrade()
        downgrade(revision="base")
        upgrade()
    yield app
    with app.app_context():
        db.engine.dispose()


@pytest.fixture
def clean_db(app):
    """Порожня БД; лічильники id починаються з 1."""
    with app.app_context():
        db.session.execute(
            text(
                "TRUNCATE users, categories, accounts, records RESTART IDENTITY CASCADE"
            )
        )
        db.session.commit()


@pytest.fixture
def client(app, clean_db):
    """Анонімний клієнт (без токена) до застосунку з порожньою БД."""
    return app.test_client()


def issue_token(app, user):
    """Access JWT так само, як його видає POST /login, але без перевірки пароля."""
    with app.app_context():
        return create_access_token(
            identity=str(user.id), additional_claims=access_token_claims(user)
        )


def authorized_client(app, token):
    """Клієнт, що додає Authorization: Bearer <token> до кожного запиту."""
    authorized = app.test_client()
    authorized.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    return authorized


@pytest.fixture
def make_user(app, clean_db):
    """Фабрика: створює користувача з роллю в БД і повертає клієнт з його токеном.

    У клієнта є атрибути user_id та token.
    """

    def make_user(username, role=Role.USER, password=PASSWORD):
        with app.app_context():
            user = User(
                username=username,
                name=username.capitalize(),
                password_hash=hash_password(password),
                role=role,
                account=Account(),
            )
            db.session.add(user)
            db.session.commit()
            token = issue_token(app, user)
            user_id = user.id
        authorized = authorized_client(app, token)
        authorized.user_id = user_id
        authorized.token = token
        return authorized

    return make_user


@pytest.fixture
def user(make_user):
    return make_user("anna")


@pytest.fixture
def auditor(make_user):
    return make_user("auditor", Role.AUDITOR)


@pytest.fixture
def admin(make_user):
    return make_user("admin", Role.ADMIN)


@pytest.fixture
def user_jwt_header(user):
    """Заголовок авторизації звичайного користувача."""
    return {"Authorization": f"Bearer {user.token}"}
