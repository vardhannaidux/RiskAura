"""processed_offsets for exactly-once decisions (T43); creates decisions too when init SQL did not.

Revision ID: 0002_exactly_once
Revises: 0001_users
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0002_exactly_once"
down_revision = "0001_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("decisions"):
        op.create_table(
            "decisions",
            sa.Column("txn_id", sa.Text(), primary_key=True),
            sa.Column("payer_id", sa.Text(), nullable=False),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("decision", sa.Text(), nullable=False),
            sa.Column("risk_score", sa.Float(), nullable=False),
            sa.Column("layer_scores", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
            sa.Column("reason_codes", ARRAY(sa.Text()).with_variant(sa.JSON(), "sqlite"), nullable=False),
            sa.Column("rules_fired", ARRAY(sa.Text()).with_variant(sa.JSON(), "sqlite"), nullable=False),
            sa.Column("model_version", sa.Text(), nullable=False),
            sa.Column("challenger_score", sa.Float()),
            sa.Column("degraded", sa.Boolean(), nullable=False),
            sa.Column("latency_ms", sa.Float(), nullable=False),
            sa.CheckConstraint("decision IN ('APPROVE','REVIEW','DECLINE')", name="decisions_decision_check"),
        )
    if not insp.has_table("processed_offsets"):
        op.create_table(
            "processed_offsets",
            sa.Column("consumer_group", sa.Text(), primary_key=True),
            sa.Column("topic", sa.Text(), primary_key=True),
            sa.Column("partition", sa.Integer(), primary_key=True),
            sa.Column("offset", sa.BigInteger(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("processed_offsets")
