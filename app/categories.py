"""Категорії: глобальні (керує адмін) та персональні (власні в кожного)."""

from flask import Blueprint, abort, jsonify
from flask_jwt_extended import current_user
from sqlalchemy import delete, or_, select

from app.models import Category, Role, db
from app.schemas import CategorySchema, NameSchema
from app.security import (
    WRITE_ROLES,
    authenticated,
    can_read_all,
    forbidden,
    has_role,
    roles_required,
)
from app.validation import load_body

bp = Blueprint("categories", __name__)


def visible_to(user_id):
    """Умова: категорія доступна користувачу - глобальна або його власна."""
    return or_(Category.owner_id.is_(None), Category.owner_id == user_id)


def create(owner_id):
    category = Category(name=load_body(NameSchema()).name, owner_id=owner_id)
    db.session.add(category)
    db.session.commit()
    return jsonify(CategorySchema().dump(category)), 201


@bp.get("/category")
@authenticated
def list_categories():
    """Користувач бачить глобальні та свої категорії, аудитор і адмін - усі."""
    statement = select(Category).order_by(Category.id)
    if not can_read_all():
        statement = statement.where(visible_to(current_user.id))
    return jsonify(CategorySchema(many=True).dump(db.session.scalars(statement)))


@bp.post("/category")
@roles_required(*WRITE_ROLES)
def create_personal_category():
    """Персональна категорія автора запиту."""
    return create(owner_id=current_user.id)


@bp.post("/category/global")
@roles_required(Role.ADMIN)
def create_global_category():
    return create(owner_id=None)


@bp.delete("/category/<id:category_id>")
@roles_required(*WRITE_ROLES)
def delete_category(category_id):
    """Адмін видаляє будь-яку категорію, користувач - лише свою персональну.

    Глобальну категорію користувач бачить, тож спроба її видалити дає 403.
    Чужа персональна для нього не існує - 404.
    """
    category = db.session.get(Category, category_id)
    if not has_role(Role.ADMIN) and category is not None:
        if category.owner_id is None:
            return forbidden()
        if category.owner_id != current_user.id:
            category = None
    if category is None:
        abort(404, description=f"Category with id {category_id} not found")

    # Записи категорії видаляє БД (ON DELETE CASCADE)
    db.session.execute(delete(Category).where(Category.id == category_id))
    db.session.commit()
    return "", 204
