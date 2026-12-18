from flask import Blueprint, abort, jsonify, url_for
from flask_jwt_extended import current_user
from marshmallow import ValidationError
from sqlalchemy import delete, select

from app.accounts import debit, lock_account
from app.categories import visible_to
from app.models import Category, Record, User, db
from app.schemas import (
    FILTER_REQUIRED_MESSAGE,
    CreatedRecordSchema,
    NewRecordSchema,
    RecordFilterSchema,
    RecordSchema,
)
from app.security import (
    WRITE_ROLES,
    authenticated,
    can_access_user,
    can_read_all,
    roles_required,
)
from app.validation import load_body, load_query

bp = Blueprint("records", __name__)


def abort_not_found(record_id):
    abort(404, description=f"Record with id {record_id} not found")


def accessible_record(record_id):
    """Запис, якщо він існує і доступний автору запиту, інакше None.

    Чужий запис для звичайного користувача виглядає як неіснуючий (404).
    """
    record = db.session.get(Record, record_id)
    if record is None or not can_access_user(record.user_id):
        return None
    return record


def lock_existing(model, object_id, *conditions):
    """Чи існує рядок; блокує його видалення до кінця транзакції (FOR KEY SHARE).

    Це той самий замок, який БД бере при перевірці зовнішнього ключа. Узятий
    наперед, він не дає паралельному DELETE видалити користувача чи категорію
    посеред створення запису і задає однаковий порядок блокувань (спершу
    користувач, потім рахунок), тож взаємних блокувань не виникає.
    """
    statement = (
        select(model.id)
        .where(model.id == object_id, *conditions)
        .with_for_update(read=True, key_share=True)
    )
    return db.session.scalar(statement) is not None


@bp.get("/record")
@authenticated
def find_records():
    """Фільтрація записів.

    Звичайний користувач фільтрує лише власні записи: user_id за замовчуванням
    його власний, а чужий дає 404. Аудитор та адмін фільтрують за всіма
    користувачами, але мають вказати хоча б один параметр.
    """
    record_filter = load_query(RecordFilterSchema())
    user_id = record_filter.user_id
    if can_read_all():
        if user_id is None and record_filter.category_id is None:
            raise ValidationError(FILTER_REQUIRED_MESSAGE)
    elif user_id is None:
        user_id = current_user.id
    elif user_id != current_user.id:
        abort(404, description=f"User with id {user_id} not found")

    statement = select(Record).order_by(Record.id)
    if user_id is not None:
        statement = statement.where(Record.user_id == user_id)
    if record_filter.category_id is not None:
        statement = statement.where(Record.category_id == record_filter.category_id)
    return jsonify(RecordSchema(many=True).dump(db.session.scalars(statement)))


@bp.get("/record/<id:record_id>")
@authenticated
def get_record(record_id):
    record = accessible_record(record_id)
    if record is None:
        abort_not_found(record_id)
    return jsonify(RecordSchema().dump(record))


@bp.post("/record")
@roles_required(*WRITE_ROLES)
def create_record():
    """Створює витрату й списує її суму з рахунку користувача (варіант 3).

    Користувач створює витрати лише собі, адмін - будь-кому. Категорія має
    бути глобальною або персональною категорією власника запису.
    """
    new_record = load_body(NewRecordSchema())
    user_id = new_record.user_id or current_user.id
    # Чужий користувач для звичайного користувача не існує
    if not can_access_user(user_id) or not lock_existing(User, user_id):
        abort(400, description=f"User with id {user_id} does not exist")
    if not lock_existing(Category, new_record.category_id, visible_to(user_id)):
        abort(
            400,
            description=f"Category with id {new_record.category_id} does not exist",
        )

    account = lock_account(user_id)
    if account is None:
        abort(400, description=f"User with id {user_id} has no account")
    debit(account, new_record.amount)
    record = Record(
        user_id=user_id,
        category_id=new_record.category_id,
        amount=new_record.amount,
    )
    db.session.add(record)
    # Списання і запис зберігаються разом або не зберігаються зовсім
    db.session.commit()

    location = url_for("records.get_record", record_id=record.id)
    return jsonify(CreatedRecordSchema().dump(record)), 201, {"Location": location}


@bp.delete("/record/<id:record_id>")
@roles_required(*WRITE_ROLES)
def delete_record(record_id):
    """Користувач видаляє лише свої записи, адмін - будь-які."""
    if accessible_record(record_id) is None:
        abort_not_found(record_id)
    db.session.execute(delete(Record).where(Record.id == record_id))
    db.session.commit()
    return "", 204
