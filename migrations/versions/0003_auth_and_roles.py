"""Аутентифікація та ролі: логін, пароль і роль, персональні категорії.

Користувачі, створені до цієї міграції, отримують логін user<id>, роль user
і хеш-заглушку "!", з якою вхід неможливий: пароля в них ніколи не було.
Адміністратор може видалити такі облікові записи, а нові користувачі
реєструються через POST /register. Наявні категорії стають глобальними.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("username", sa.String(length=50)))
    op.add_column("users", sa.Column("password_hash", sa.String(length=255)))
    op.add_column(
        "users",
        sa.Column("role", sa.String(length=16), server_default="user", nullable=False),
    )
    op.execute("UPDATE users SET username = 'user' || id, password_hash = '!'")
    op.alter_column("users", "username", nullable=False)
    op.alter_column("users", "password_hash", nullable=False)
    op.create_unique_constraint(op.f("uq_users_username"), "users", ["username"])
    op.create_check_constraint(
        op.f("ck_users_role_valid"), "users", "role IN ('user', 'auditor', 'admin')"
    )

    op.add_column("categories", sa.Column("owner_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_categories_owner_id_users"),
        "categories",
        "users",
        ["owner_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(op.f("ix_categories_owner_id"), "categories", ["owner_id"])


def downgrade():
    # Без owner_id персональні категорії стали б глобальними й видимими всім,
    # тому вони видаляються разом зі своїми записами
    op.execute("DELETE FROM categories WHERE owner_id IS NOT NULL")
    op.drop_index(op.f("ix_categories_owner_id"), table_name="categories")
    op.drop_constraint(
        op.f("fk_categories_owner_id_users"), "categories", type_="foreignkey"
    )
    op.drop_column("categories", "owner_id")

    op.drop_constraint(op.f("ck_users_role_valid"), "users", type_="check")
    op.drop_constraint(op.f("uq_users_username"), "users", type_="unique")
    op.drop_column("users", "role")
    op.drop_column("users", "password_hash")
    op.drop_column("users", "username")
