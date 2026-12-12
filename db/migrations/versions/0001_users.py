"""users table for DB-backed login.

Revision ID: 0001_users
Revises:
db/init/001_schema.sql already creates this table on a fresh Compose volume, so the
upgrade is a no-op when it exists; on any other database it creates it.
"""
import sqlalchemy as sa
from alembic import op

revision = "0001_users"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("users"):
        return
    op.create_table(
        "users",
        sa.Column("user_id", sa.Text(), primary_key=True),
        sa.Column("username", sa.Text(), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('admin','analyst','viewer')", name="users_role_check"),
    )


def downgrade() -> None:
    op.drop_table("users")
