from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, JSON, ForeignKey
from sqlalchemy.orm import relationship
from backend.core.db import Base


class TargetCompany(Base):
    """Represents a discovered external B2B company that may buy or integrate BitVivid products."""

    __tablename__ = "target_companies"

    id = Column(Integer, primary_key=True, index=True)
    company_name = Column(String(255), nullable=False, index=True)
    domain = Column(String(255), unique=True, nullable=False, index=True)
    website_url = Column(String(500), nullable=False)
    industry = Column(String(120), nullable=True, index=True)
    sector = Column(String(40), nullable=True, index=True)  # 'Government / PSU' | 'Private'
    location = Column(String(150), nullable=True, index=True)
    summary = Column(Text, nullable=True)

    # Strict Ollama-only AI analysis fields (no keyword fallback)
    analysis_status = Column(
        String(40),
        nullable=False,
        default="Pending AI Analysis",
        index=True,
    )  # 'Analyzed' | 'Pending AI Analysis' | 'Analysis Failed'
    analysis_error = Column(Text, nullable=True)
    is_relevant = Column(Boolean, nullable=True)
    buyer_type = Column(String(80), nullable=True, index=True)
    fit_score = Column(Integer, nullable=True, index=True)
    score_breakdown = Column(JSON, nullable=True)
    matched_products = Column(JSON, nullable=True)
    fit_reason = Column(Text, nullable=True)
    pitch_angle = Column(Text, nullable=True)
    ollama_model_used = Column(String(100), nullable=True)

    # Provenance & Mail validation
    mx_valid = Column(Boolean, nullable=True)
    source_query = Column(String(255), nullable=True)
    source_url = Column(String(500), nullable=True)
    discovery_source = Column(String(80), nullable=True)

    # Workflow & CRM Link
    status = Column(String(30), nullable=False, default="New", index=True)  # 'New' | 'Shortlisted' | 'In CRM' | 'Ignored'
    notes = Column(Text, nullable=True)
    crm_record_id = Column(Integer, nullable=True)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    last_crawled_at = Column(DateTime, nullable=True)

    people = relationship(
        "CompanyPerson",
        back_populates="company",
        cascade="all, delete-orphan",
        order_by="CompanyPerson.id.asc()",
    )


class CompanyPerson(Base):
    """Represents a contact person or email address found for a TargetCompany."""

    __tablename__ = "company_people"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(
        Integer,
        ForeignKey("target_companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    full_name = Column(String(255), nullable=True)
    designation = Column(String(255), nullable=True)
    email = Column(String(255), nullable=False, index=True)
    email_type = Column(String(30), nullable=False, default="role")  # 'personal' | 'role'
    verification_status = Column(
        String(40),
        nullable=False,
        default="Found on Site",
    )  # 'Found on Site' | 'MX Validated' | 'Pattern Inferred' | 'Manual'
    phone = Column(String(100), nullable=True)
    linkedin_url = Column(String(300), nullable=True)
    source_url = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    company = relationship("TargetCompany", back_populates="people")


class TargetCompanyRun(Base):
    """Logs each internet discovery run for auditing and quick re-runs."""

    __tablename__ = "target_company_runs"

    id = Column(Integer, primary_key=True, index=True)
    preset_id = Column(String(80), nullable=True)
    query_summary = Column(String(500), nullable=False)
    location = Column(String(120), nullable=True)
    companies_found = Column(Integer, default=0)
    emails_found = Column(Integer, default=0)
    analyzed_count = Column(Integer, default=0)
    status = Column(String(40), default="Completed")
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
