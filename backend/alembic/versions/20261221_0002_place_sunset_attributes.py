"""Add verified sunset attributes to places.

Revision ID: 20261221_0002
Revises: 20261220_0001
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261221_0002"
down_revision: Union[str, None] = "20261220_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = [
    sa.Column("west_openness", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("parking", sa.String(length=8), nullable=False, server_default="미확인"),
    sa.Column("toilet", sa.String(length=8), nullable=False, server_default="미확인"),
    sa.Column("car_camping", sa.String(length=8), nullable=False, server_default="미확인"),
    sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column("verified_at", sa.Date(), nullable=True),
    sa.Column("source_note", sa.String(length=300), nullable=True),
]


def upgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("places")}
    for column in COLUMNS:
        if column.name not in existing:
            op.add_column("places", column)


def downgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("places")}
    with op.batch_alter_table("places") as batch:
        for column in reversed(COLUMNS):
            if column.name in existing:
                batch.drop_column(column.name)
