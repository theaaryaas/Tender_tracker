"""add target_company tables

Revision ID: 0007_add_target_company_tables
Revises: 0006_add_crm_bidding_fields
Create Date: 2026-12-14 14:25:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0007_add_target_company_tables"
down_revision: Union[str, None] = "0006_add_crm_bidding_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if "target_companies" not in existing_tables:
        op.create_table(
            "target_companies",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("company_name", sa.String(length=255), nullable=False),
            sa.Column("domain", sa.String(length=255), nullable=False),
            sa.Column("website_url", sa.String(length=500), nullable=False),
            sa.Column("industry", sa.String(length=120), nullable=True),
            sa.Column("location", sa.String(length=150), nullable=True),
            sa.Column("summary", sa.Text(), nullable=True),
            sa.Column("analysis_status", sa.String(length=40), server_default="Pending AI Analysis", nullable=False),
            sa.Column("analysis_error", sa.Text(), nullable=True),
            sa.Column("is_relevant", sa.Boolean(), nullable=True),
            sa.Column("buyer_type", sa.String(length=80), nullable=True),
            sa.Column("fit_score", sa.Integer(), nullable=True),
            sa.Column("matched_products", sa.JSON(), nullable=True),
            sa.Column("fit_reason", sa.Text(), nullable=True),
            sa.Column("pitch_angle", sa.Text(), nullable=True),
            sa.Column("ollama_model_used", sa.String(length=100), nullable=True),
            sa.Column("mx_valid", sa.Boolean(), nullable=True),
            sa.Column("source_query", sa.String(length=255), nullable=True),
            sa.Column("source_url", sa.String(length=500), nullable=True),
            sa.Column("discovery_source", sa.String(length=80), nullable=True),
            sa.Column("status", sa.String(length=30), server_default="New", nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("crm_record_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("last_crawled_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_target_companies_id", "target_companies", ["id"])
        op.create_index("ix_target_companies_company_name", "target_companies", ["company_name"])
        op.create_index("ix_target_companies_domain", "target_companies", ["domain"], unique=True)
        op.create_index("ix_target_companies_industry", "target_companies", ["industry"])
        op.create_index("ix_target_companies_location", "target_companies", ["location"])
        op.create_index("ix_target_companies_analysis_status", "target_companies", ["analysis_status"])
        op.create_index("ix_target_companies_buyer_type", "target_companies", ["buyer_type"])
        op.create_index("ix_target_companies_fit_score", "target_companies", ["fit_score"])
        op.create_index("ix_target_companies_status", "target_companies", ["status"])

    if "company_people" not in existing_tables:
        op.create_table(
            "company_people",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column(
                "company_id",
                sa.Integer(),
                sa.ForeignKey("target_companies.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("full_name", sa.String(length=255), nullable=True),
            sa.Column("designation", sa.String(length=255), nullable=True),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("email_type", sa.String(length=30), server_default="role", nullable=False),
            sa.Column("verification_status", sa.String(length=40), server_default="Found on Site", nullable=False),
            sa.Column("phone", sa.String(length=100), nullable=True),
            sa.Column("linkedin_url", sa.String(length=300), nullable=True),
            sa.Column("source_url", sa.String(length=500), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_company_people_id", "company_people", ["id"])
        op.create_index("ix_company_people_company_id", "company_people", ["company_id"])
        op.create_index("ix_company_people_email", "company_people", ["email"])

    if "target_company_runs" not in existing_tables:
        op.create_table(
            "target_company_runs",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("preset_id", sa.String(length=80), nullable=True),
            sa.Column("query_summary", sa.String(length=500), nullable=False),
            sa.Column("location", sa.String(length=120), nullable=True),
            sa.Column("companies_found", sa.Integer(), server_default="0", nullable=True),
            sa.Column("emails_found", sa.Integer(), server_default="0", nullable=True),
            sa.Column("analyzed_count", sa.Integer(), server_default="0", nullable=True),
            sa.Column("status", sa.String(length=40), server_default="Completed", nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_target_company_runs_id", "target_company_runs", ["id"])


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if "target_company_runs" in existing_tables:
        op.drop_table("target_company_runs")
    if "company_people" in existing_tables:
        op.drop_table("company_people")
    if "target_companies" in existing_tables:
        op.drop_table("target_companies")
