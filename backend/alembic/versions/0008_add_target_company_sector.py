"""add sector column to target_companies

Revision ID: 0008_add_target_company_sector
Revises: 0007_add_target_company_tables
Create Date: 2026-12-14 17:15:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0008_add_target_company_sector"
down_revision: Union[str, None] = "0007_add_target_company_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "target_companies" in inspector.get_table_names():
        cols = [c["name"] for c in inspector.get_columns("target_companies")]
        if "sector" not in cols:
            op.add_column("target_companies", sa.Column("sector", sa.String(length=40), nullable=True))
            op.create_index("ix_target_companies_sector", "target_companies", ["sector"])


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "target_companies" in inspector.get_table_names():
        cols = [c["name"] for c in inspector.get_columns("target_companies")]
        if "sector" in cols:
            op.drop_index("ix_target_companies_sector", table_name="target_companies")
            op.drop_column("target_companies", "sector")
