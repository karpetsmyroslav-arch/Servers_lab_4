from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    MetaData,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAME_LENGTH = 100
USERNAME_LENGTH = 50
# Суми зберігаються як NUMERIC: копійки не губляться, як це буває з float
AMOUNT_TYPE = Numeric(12, 2)
BALANCE_TYPE = Numeric(14, 2)
MAX_BALANCE = Decimal("999999999999.99")  # найбільше значення NUMERIC(14, 2)


class Base(DeclarativeBase):
    # Сталі імена обмежень, щоб міграції могли посилатися на них
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


db = SQLAlchemy(model_class=Base)


class Role(StrEnum):
    """Ролі користувачів для RBAC."""

    USER = "user"
    AUDITOR = "auditor"
    ADMIN = "admin"


ROLE_CHECK = "role IN ({})".format(", ".join(f"'{role}'" for role in Role))


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint(ROLE_CHECK, name="role_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Логін для входу: унікальний, зберігається в нижньому регістрі
    username: Mapped[str] = mapped_column(String(USERNAME_LENGTH), unique=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    # Лише Argon2id-хеш; сам пароль ніде не зберігається
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(
        String(16), default=Role.USER, server_default=Role.USER
    )

    # passive_deletes: дочірні рядки видаляє сама БД через ON DELETE CASCADE
    account: Mapped["Account"] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    records: Mapped[list["Record"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class Category(db.Model):
    """Категорія витрат: глобальна (owner_id = NULL) або персональна."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    # Персональні категорії видаляються разом з власником
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )

    records: Mapped[list["Record"]] = relationship(
        back_populates="category", cascade="all, delete-orphan", passive_deletes=True
    )


class Account(db.Model):
    """Рахунок користувача. У кожного користувача рівно один рахунок."""

    __tablename__ = "accounts"
    __table_args__ = (CheckConstraint("balance >= 0", name="balance_not_negative"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    balance: Mapped[Decimal] = mapped_column(
        BALANCE_TYPE, default=Decimal("0.00"), server_default="0"
    )

    user: Mapped[User] = relationship(back_populates="account")


class Record(db.Model):
    __tablename__ = "records"
    __table_args__ = (CheckConstraint("amount > 0", name="amount_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    amount: Mapped[Decimal] = mapped_column(AMOUNT_TYPE)

    user: Mapped[User] = relationship(back_populates="records")
    category: Mapped[Category] = relationship(back_populates="records")
