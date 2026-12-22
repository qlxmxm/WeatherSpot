"""Record which AI provider handled each call (watsonx or gemini).

Revision ID: 20261222_0005
Revises: 20261221_0004
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261222_0005"
down_revision: Union[str, None] = "20261221_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("ai_calls")}
    if "provider" not in columns:
        op.add_column("ai_calls", sa.Column("provider", sa.String(length=16), nullable=True))


def downgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("ai_calls")}
    if "provider" in columns:
        with op.batch_alter_table("ai_calls") as batch:
            batch.drop_column("provider")
