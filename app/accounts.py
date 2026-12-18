"""Рахунки користувачів (варіант 3): перегляд, поповнення та списання."""

from flask import Blueprint, abort, jsonify
from sqlalchemy import select

from app.errors import ApiError
from app.models import MAX_BALANCE, Account, db
from app.schemas import AccountSchema, DepositSchema
from app.security import WRITE_ROLES, authenticated, can_access_user, roles_required
from app.validation import load_body

bp = Blueprint("accounts", __name__)


def lock_account(user_id):
    """Рахунок користувача, заблокований до кінця транзакції (SELECT FOR UPDATE).

    Паралельні поповнення та списання одного рахунку виконуються по черзі,
    тому жодне з них не загубиться і баланс не стане від'ємним.
    """
    return db.session.scalar(
        select(Account).where(Account.user_id == user_id).with_for_update()
    )


def debit(account, amount):
    """Списує суму з заблокованого рахунку або повертає 400 insufficient_funds."""
    if account.balance < amount:
        raise ApiError(
            400,
            "insufficient_funds",
            f"Insufficient account balance: {account.balance} available, "
            f"{amount} required",
        )
    account.balance -= amount


def abort_not_found(user_id):
    abort(404, description=f"User with id {user_id} not found")


@bp.get("/user/<id:user_id>/account")
@authenticated
def get_account(user_id):
    if not can_access_user(user_id):
        abort_not_found(user_id)
    account = db.session.scalar(select(Account).where(Account.user_id == user_id))
    if account is None:
        abort_not_found(user_id)
    return jsonify(AccountSchema().dump(account))


@bp.post("/user/<id:user_id>/account/deposit")
@roles_required(*WRITE_ROLES)
def deposit(user_id):
    """Поповнення рахунку: користувач - свого, адмін - будь-якого."""
    if not can_access_user(user_id):
        abort_not_found(user_id)
    payload = load_body(DepositSchema())
    account = lock_account(user_id)
    if account is None:
        abort_not_found(user_id)
    if account.balance + payload.amount > MAX_BALANCE:
        raise ApiError(
            400,
            "balance_limit_exceeded",
            f"Balance cannot exceed {MAX_BALANCE}",
        )
    account.balance += payload.amount
    db.session.commit()
    return jsonify(AccountSchema().dump(account))
