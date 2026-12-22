"""Add watsonx guide cache and usage log.

Revision ID: 20261221_0004
Revises: 20261221_0003
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261221_0004"
down_revision: Union[str, None] = "20261221_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("ai_guides"):
        op.create_table(
            "ai_guides",
            sa.Column("cache_key", sa.String(length=200), primary_key=True),
            sa.Column("place_id", sa.String(length=64), nullable=False),
            sa.Column("guide", sa.String(length=2000), nullable=False),
            sa.Column("citations", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    if not inspector.has_table("ai_calls"):
        op.create_table(
            "ai_calls",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("place_id", sa.String(length=64), nullable=True),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("latency_ms", sa.Integer(), nullable=True),
            sa.Column("tokens", sa.Integer(), nullable=True),
        )
        op.create_index("ix_ai_calls_created_at", "ai_calls", ["created_at"])


def downgrade() -> None:
    op.drop_table("ai_calls")
    op.drop_table("ai_guides")
