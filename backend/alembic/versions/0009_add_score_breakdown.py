"""add score_breakdown column to target_companies

Revision ID: 0009_add_score_breakdown
Revises: 0008_add_target_company_sector
Create Date: 2026-12-14 17:35:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0009_add_score_breakdown"
down_revision: Union[str, None] = "0008_add_target_company_sector"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "target_companies" in inspector.get_table_names():
        cols = [c["name"] for c in inspector.get_columns("target_companies")]
        if "score_breakdown" not in cols:
            op.add_column("target_companies", sa.Column("score_breakdown", sa.JSON(), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "target_companies" in inspector.get_table_names():
        cols = [c["name"] for c in inspector.get_columns("target_companies")]
        if "score_breakdown" in cols:
            op.drop_column("target_companies", "score_breakdown")
