from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class TargetPreset(BaseModel):
    id: str
    label: str
    description: str
    product_focus: str
    target_industry: str
    default_queries: List[str]
    osm_tags: List[str] = []


class OllamaStatus(BaseModel):
    available: bool
    base_url: str
    configured_model: str
    installed_models: List[str] = []
    error: Optional[str] = None


class PresetsResponse(BaseModel):
    presets: List[TargetPreset]
    ollama: OllamaStatus


class DiscoverRequest(BaseModel):
    preset_id: Optional[str] = None
    product_focus: str = Field(
        default="AI video analytics, ANPR, ITMS, crowd analytics, centralized CCTV",
        description="Product/solution you want to sell",
    )
    target_industry: str = Field(
        default="System Integrators, Smart City, Highway EPC, Logistics & Industrial",
        description="Target buyer industries",
    )
    location: str = Field(default="India", description="Target city, state, or country")
    custom_queries: List[str] = Field(default_factory=list)
    seed_urls: List[str] = Field(default_factory=list, description="Optional direct company URLs or domains")
    max_companies: int = Field(default=25, ge=1, le=60)
    include_news: bool = True
    include_tradeindia: bool = True
    include_wiki_lists: bool = True
    include_wiki_search: bool = True
    include_osm: bool = True
    include_github: bool = True
    run_ollama_analysis: bool = True
    ollama_model: Optional[str] = None


class CompanyPersonOut(BaseModel):
    id: int
    company_id: int
    full_name: Optional[str] = None
    designation: Optional[str] = None
    email: str
    email_type: str
    verification_status: str
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    source_url: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class CompanyPersonCreate(BaseModel):
    full_name: Optional[str] = None
    designation: Optional[str] = None
    email: str
    email_type: str = "personal"
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None


class TargetCompanyOut(BaseModel):
    id: int
    company_name: str
    domain: str
    website_url: str
    industry: Optional[str] = None
    sector: Optional[str] = None
    location: Optional[str] = None
    summary: Optional[str] = None
    analysis_status: str
    analysis_error: Optional[str] = None
    is_relevant: Optional[bool] = None
    buyer_type: Optional[str] = None
    fit_score: Optional[int] = None
    score_breakdown: Optional[Dict[str, Any]] = None
    matched_products: List[str] = []
    fit_reason: Optional[str] = None
    pitch_angle: Optional[str] = None
    ollama_model_used: Optional[str] = None
    mx_valid: Optional[bool] = None
    source_query: Optional[str] = None
    source_url: Optional[str] = None
    discovery_source: Optional[str] = None
    status: str
    notes: Optional[str] = None
    crm_record_id: Optional[int] = None
    people_count: int = 0
    primary_email: Optional[str] = None
    people: List[CompanyPersonOut] = []
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    last_crawled_at: Optional[datetime] = None


class TargetCompanyListResponse(BaseModel):
    total: int
    page: int
    limit: int
    pages: int
    stats: Dict[str, Any]
    items: List[TargetCompanyOut]


class TargetCompanyUpdate(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None
    industry: Optional[str] = None
    sector: Optional[str] = None
    location: Optional[str] = None


class AnalyzeRequest(BaseModel):
    ollama_model: Optional[str] = None
    product_focus: Optional[str] = None


class PushToCRMRequest(BaseModel):
    person_id: Optional[int] = None
    lead_status: str = "Warm"
    visibility: str = "all"
    remarks: Optional[str] = None


class DraftEmailRequest(BaseModel):
    person_id: Optional[int] = None
    ollama_model: Optional[str] = None
    tone: str = "professional"


class DraftEmailResponse(BaseModel):
    subject: str
    body: str
    recipient_email: Optional[str] = None
    recipient_name: Optional[str] = None
    ollama_model_used: str
