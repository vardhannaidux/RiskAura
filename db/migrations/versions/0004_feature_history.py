"""feature_history and accounts: the Postgres feature store used when Redis is down (T57).

Revision ID: 0004_feature_history
Revises: 0003_audit_log

``feature_history`` holds one narrow row per processed transaction (keyed by txn_id, so redelivered
records are ignored); ``accounts`` holds account creation times for the account-age features. Both are
created only when missing, so the upgrade is safe on any database.
"""
import sqlalchemy as sa
from alembic import op

revision = "0004_feature_history"
down_revision = "0003_audit_log"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("feature_history"):
        op.create_table(
            "feature_history",
            sa.Column("txn_id", sa.Text(), primary_key=True),
            sa.Column("payer_id", sa.Text(), nullable=False),
            sa.Column("payee_id", sa.Text(), nullable=False),
            sa.Column("device_id", sa.Text(), nullable=False),
            sa.Column("amount", sa.Float(), nullable=False),
            sa.Column("event_ms", sa.BigInteger(), nullable=False),
            sa.Column("lat", sa.Float(), nullable=False),
            sa.Column("lon", sa.Float(), nullable=False),
        )
        op.create_index("ix_fh_payer_time", "feature_history", ["payer_id", "event_ms"])
        op.create_index("ix_fh_payee_time", "feature_history", ["payee_id", "event_ms"])
        op.create_index("ix_fh_device_time", "feature_history", ["device_id", "event_ms"])
    if not insp.has_table("accounts"):
        op.create_table(
            "accounts",
            sa.Column("account_id", sa.Text(), primary_key=True),
            sa.Column("created_ms", sa.BigInteger(), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("accounts")
    op.drop_index("ix_fh_device_time", table_name="feature_history")
    op.drop_index("ix_fh_payee_time", table_name="feature_history")
    op.drop_index("ix_fh_payer_time", table_name="feature_history")
    op.drop_table("feature_history")
