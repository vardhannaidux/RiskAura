"""audit_log: append-only record of decision batches, rule loads and model promotions/rollbacks (T44).

Revision ID: 0003_audit_log
Revises: 0002_exactly_once

On PostgreSQL the table and trigger already exist from db/init/001_schema.sql on a fresh volume, so
this only fills the gap elsewhere. On SQLite (tests, local tools) it adds the UPDATE/DELETE triggers.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_audit_log"
down_revision = "0002_exactly_once"
branch_labels = None
depends_on = None

SQLITE_TRIGGERS = [
    ("CREATE TRIGGER IF NOT EXISTS trg_audit_no_update BEFORE UPDATE ON audit_log "
     "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"),
    ("CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete BEFORE DELETE ON audit_log "
     "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"),
]


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("audit_log"):
        op.create_table(
            "audit_log",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True,
                      autoincrement=True),
            sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("actor", sa.Text(), nullable=False),
            sa.Column("action", sa.Text(), nullable=False),
            sa.Column("entity_type", sa.Text(), nullable=False),
            sa.Column("entity_id", sa.Text(), nullable=False),
            sa.Column("details", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        )
    if bind.dialect.name == "sqlite":
        for ddl in SQLITE_TRIGGERS:
            op.execute(ddl)
    elif bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION audit_log_immutable() RETURNS trigger AS $$
            BEGIN RAISE EXCEPTION 'audit_log is append-only'; END;
            $$ LANGUAGE plpgsql
        """)
        op.execute("DROP TRIGGER IF EXISTS trg_audit_immutable ON audit_log")
        op.execute("""
            CREATE TRIGGER trg_audit_immutable BEFORE UPDATE OR DELETE ON audit_log
            FOR EACH ROW EXECUTE FUNCTION audit_log_immutable()
        """)
        op.execute("DROP TRIGGER IF EXISTS trg_audit_no_truncate ON audit_log")
        op.execute("""
            CREATE TRIGGER trg_audit_no_truncate BEFORE TRUNCATE ON audit_log
            FOR EACH STATEMENT EXECUTE FUNCTION audit_log_immutable()
        """)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_no_delete")
    op.drop_table("audit_log")
