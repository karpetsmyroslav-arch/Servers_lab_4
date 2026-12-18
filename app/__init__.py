from pathlib import Path

from flask import Flask
from flask_migrate import Migrate
from werkzeug.routing import IntegerConverter

from app import accounts, auth, categories, health, records, users
from app.cli import users_cli
from app.config import make_config
from app.errors import register_error_handlers
from app.json_provider import ApiJSONProvider
from app.models import db
from app.schemas import MAX_ID
from app.security import init_security

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class IdConverter(IntegerConverter):
    """<id:...> у маршрутах: число поза межами INTEGER дає 404, а не помилку БД."""

    def __init__(self, url_map):
        super().__init__(url_map, min=1, max=MAX_ID)


def create_app(config=None):
    app = Flask(__name__)
    app.json = ApiJSONProvider(app)
    app.url_map.converters["id"] = IdConverter

    app.config.from_mapping(make_config())
    if config:
        app.config.from_mapping(config)

    db.init_app(app)
    Migrate(app, db, directory=str(MIGRATIONS_DIR))
    init_security(app)

    register_error_handlers(app)
    app.cli.add_command(users_cli)
    app.register_blueprint(health.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(users.bp)
    app.register_blueprint(accounts.bp)
    app.register_blueprint(categories.bp)
    app.register_blueprint(records.bp)

    return app
