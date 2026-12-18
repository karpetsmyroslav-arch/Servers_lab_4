from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import downgrade, upgrade
from sqlalchemy import text

from app import create_app
from app.models import db
from tests.conftest import PASSWORD, make_test_config


def test_migrations_match_models(app):
    """Схема після міграцій збігається з моделями ORM: нової міграції не треба."""
    with app.app_context(), db.engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), db.metadata)

    assert diff == []


def test_data_survives_app_restart(app, client):
    """Дані зберігаються в БД, а не в пам'яті процесу."""
    credentials = {"username": "anna", "password": PASSWORD}
    client.post("/register", json=credentials)

    restarted = create_app(make_test_config()).test_client()

    assert restarted.post("/login", json=credentials).status_code == 200


def test_auth_migration_keeps_existing_data(app, clean_db):
    """0003 на БД з даними: користувачі отримують логін і роль, але без пароля."""
    with app.app_context():
        downgrade(revision="0002")
        db.session.execute(
            text(
                "INSERT INTO users (name) VALUES ('Anna');"
                "INSERT INTO accounts (user_id) VALUES (1);"
                "INSERT INTO categories (name) VALUES ('Food');"
            )
        )
        db.session.commit()
        upgrade()
        users = db.session.execute(text("SELECT username, role FROM users")).all()
        owners = db.session.scalars(text("SELECT owner_id FROM categories")).all()

    assert users == [("user1", "user")]
    assert owners == [None]  # наявні категорії стають глобальними
    response = app.test_client().post(
        "/login", json={"username": "user1", "password": PASSWORD}
    )
    assert response.status_code == 401


def test_auth_migration_downgrade_drops_personal_categories(app, user):
    user.post("/category", json={"name": "Personal"})
    with app.app_context():
        db.session.execute(text("INSERT INTO categories (name) VALUES ('Global')"))
        db.session.commit()

        downgrade(revision="0002")
        names = db.session.scalars(text("SELECT name FROM categories")).all()
        # Відкрита транзакція тримала б замок на categories і блокувала міграцію
        db.session.commit()
        upgrade()

    assert names == ["Global"]
