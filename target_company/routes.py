import asyncio
import csv
import io
from datetime import datetime, date, timezone
from typing import Dict, Any, Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from fastapi.responses import Response
from sqlalchemy import desc, or_, func
from sqlalchemy.orm import Session, joinedload

from backend.core.db import get_db, SessionLocal
from backend.models.crm_record import CRMRecord
from backend.models.user import User
from backend.services.auth_service import AuthService
from target_company.models import TargetCompany, CompanyPerson, TargetCompanyRun
from target_company.presets import BITVIVID_TARGET_PRESETS
from target_company.discovery_service import DiscoveryService, infer_sector
from target_company.email_finder_service import EmailFinderService, classify_email_type
from target_company.ollama_analyzer import OllamaAnalyzer
from target_company.schemas import (
    PresetsResponse,
    DiscoverRequest,
    TargetCompanyOut,
    TargetCompanyListResponse,
    TargetCompanyUpdate,
    CompanyPersonCreate,
    CompanyPersonOut,
    AnalyzeRequest,
    PushToCRMRequest,
    DraftEmailRequest,
    DraftEmailResponse,
)

router = APIRouter(prefix="/target-companies", tags=["Target Company Prospecting"])

_PROSPECTING_STATE: Dict[str, Any] = {
    "is_running": False,
    "cancel_requested": False,
    "progress": 0,
    "processed": 0,
    "target": 0,
    "companies_found": 0,
    "emails_found": 0,
    "analyzed_count": 0,
    "stage": "Idle",
    "current_company": None,
    "ollama_available": None,
    "error": None,
}


def _to_company_out(company: TargetCompany) -> TargetCompanyOut:
    people = [CompanyPersonOut.model_validate(p) for p in (company.people or [])]
    personal = next((p.email for p in people if p.email_type == "personal"), None)
    primary = personal or (people[0].email if people else None)
    return TargetCompanyOut(
        id=company.id,
        company_name=company.company_name,
        domain=company.domain,
        website_url=company.website_url,
        industry=company.industry,
        sector=company.sector or infer_sector(company.domain, company.company_name, company.buyer_type or ""),
        location=company.location,
        summary=company.summary,
        analysis_status=company.analysis_status,
        analysis_error=company.analysis_error,
        is_relevant=company.is_relevant,
        buyer_type=company.buyer_type,
        fit_score=company.fit_score,
        score_breakdown=company.score_breakdown,
        matched_products=company.matched_products or [],
        fit_reason=company.fit_reason,
        pitch_angle=company.pitch_angle,
        ollama_model_used=company.ollama_model_used,
        mx_valid=company.mx_valid,
        source_query=company.source_query,
        source_url=company.source_url,
        discovery_source=company.discovery_source,
        status=company.status,
        notes=company.notes,
        crm_record_id=company.crm_record_id,
        people_count=len(people),
        primary_email=primary,
        people=people,
        created_at=company.created_at,
        updated_at=company.updated_at,
        last_crawled_at=company.last_crawled_at,
    )


async def _apply_ollama_analysis(
    company: TargetCompany,
    product_focus: str,
    model: Optional[str],
    ollama_online: bool,
) -> bool:
    """Runs strict Ollama-only analysis. Returns True if analyzed, False otherwise (no fallback)."""
    if not ollama_online:
        company.analysis_status = "Pending AI Analysis"
        company.analysis_error = "Ollama is offline — start Ollama to run AI fit analysis."
        return False

    if not company.summary:
        company.analysis_status = "Analysis Failed"
        company.analysis_error = "Could not extract website text to analyze."
        return False

    try:
        people_dicts = [
            {"full_name": p.full_name, "email": p.email}
            for p in (company.people or [])
        ]
        ai_res = await OllamaAnalyzer.analyze_company(
            company_name=company.company_name,
            domain=company.domain,
            website_text=company.summary,
            product_focus=product_focus,
            model=model,
            discovery_source=company.discovery_source,
            location_hint=company.location,
            people_list=people_dicts,
            mx_valid=company.mx_valid,
            sector=company.sector,
        )
        company.analysis_status = "Analyzed"
        company.analysis_error = None
        company.is_relevant = ai_res["is_relevant"]
        company.buyer_type = ai_res["buyer_type"]
        company.fit_score = ai_res["fit_score"]
        company.score_breakdown = ai_res["score_breakdown"]
        company.matched_products = ai_res["matched_products"]
        if ai_res.get("industry"):
            company.industry = ai_res["industry"]
        if ai_res.get("location") and not company.location:
            company.location = ai_res["location"]
        company.fit_reason = ai_res["fit_reason"]
        company.pitch_angle = ai_res["pitch_angle"]
        company.ollama_model_used = ai_res["ollama_model_used"]
        return True
    except Exception as exc:
        company.analysis_status = "Analysis Failed"
        company.analysis_error = str(exc)
        return False


async def _run_discovery_job(req: DiscoverRequest) -> None:
    db = SessionLocal()
    run_log = TargetCompanyRun(
        preset_id=req.preset_id,
        query_summary=", ".join(req.custom_queries) if req.custom_queries else req.product_focus[:300],
        location=req.location,
        status="Running",
    )
    db.add(run_log)
    db.commit()

    try:
        _PROSPECTING_STATE.update({
            "is_running": True,
            "cancel_requested": False,
            "progress": 5,
            "processed": 0,
            "target": 0,
            "companies_found": 0,
            "emails_found": 0,
            "analyzed_count": 0,
            "stage": "Searching internet for target companies...",
            "current_company": None,
            "error": None,
        })

        ollama_status = await OllamaAnalyzer.check_status(req.ollama_model)
        _PROSPECTING_STATE["ollama_available"] = ollama_status.available

        candidates = await DiscoveryService.discover_candidates(req)
        _PROSPECTING_STATE["target"] = len(candidates)
        _PROSPECTING_STATE["stage"] = f"Found {len(candidates)} candidate domains. Crawling websites & emails..."

        new_companies_count = 0
        new_emails_count = 0
        analyzed_count = 0

        for idx, cand in enumerate(candidates):
            if _PROSPECTING_STATE.get("cancel_requested") or new_companies_count >= req.max_companies:
                break
            domain = cand["domain"]
            _PROSPECTING_STATE["current_company"] = cand["company_name"]
            _PROSPECTING_STATE["processed"] = idx + 1
            _PROSPECTING_STATE["progress"] = min(95, int(((idx + 1) / max(1, len(candidates))) * 90) + 5)
            _PROSPECTING_STATE["stage"] = f"Crawling {cand['company_name']}..."

            company = db.query(TargetCompany).filter(TargetCompany.domain == domain).first()
            is_new = company is None
            if is_new:
                company = TargetCompany(
                    company_name=cand["company_name"],
                    domain=domain,
                    website_url=cand["website_url"],
                    industry=req.target_industry[:120],
                    sector=cand.get("sector") or infer_sector(domain, cand["company_name"]),
                    location=cand.get("location") or req.location,
                    source_query=cand.get("source_query"),
                    source_url=cand.get("source_url"),
                    discovery_source=cand.get("discovery_source"),
                    status="New",
                )
                db.add(company)
                db.flush()

            try:
                crawl_res = await asyncio.wait_for(
                    EmailFinderService.crawl_company_site(
                        website_url=company.website_url,
                        domain=domain,
                    ),
                    timeout=35.0,
                )
            except asyncio.TimeoutError:
                if is_new:
                    db.rollback()
                continue
            summary_text = crawl_res["summary"] or cand.get("snippet") or ""
            worth_it, _reject_reason = DiscoveryService.is_site_worth_analyzing(
                summary_text, is_seed=bool(cand.get("is_seed"))
            )
            if not worth_it and is_new:
                db.rollback()
                continue

            if is_new:
                new_companies_count += 1

            if crawl_res["summary"]:
                company.summary = crawl_res["summary"]
            elif cand.get("snippet") and not company.summary:
                company.summary = cand["snippet"]

            company.mx_valid = crawl_res["mx_valid"]
            company.last_crawled_at = datetime.now(timezone.utc)

            # Save tagged email from OSM if any
            if cand.get("tagged_email"):
                crawl_res["people"].append({
                    "full_name": None,
                    "designation": None,
                    "email": cand["tagged_email"].strip().lower(),
                    "email_type": classify_email_type(cand["tagged_email"]),
                    "verification_status": "Found on Site",
                    "phone": cand.get("tagged_phone"),
                    "linkedin_url": None,
                    "source_url": cand.get("source_url"),
                })

            existing_emails = {
                p.email.lower()
                for p in db.query(CompanyPerson).filter(CompanyPerson.company_id == company.id).all()
            }
            for person_data in crawl_res["people"]:
                em = (person_data.get("email") or "").strip().lower()
                if not em or em in existing_emails:
                    continue
                existing_emails.add(em)
                db.add(CompanyPerson(
                    company_id=company.id,
                    full_name=person_data.get("full_name"),
                    designation=person_data.get("designation"),
                    email=em,
                    email_type=person_data.get("email_type", "role"),
                    verification_status=person_data.get("verification_status", "Found on Site"),
                    phone=person_data.get("phone"),
                    linkedin_url=person_data.get("linkedin_url"),
                    source_url=person_data.get("source_url"),
                ))
                new_emails_count += 1

            db.flush()
            db.refresh(company)

            # Strict Ollama-only analysis (no fallback)
            if req.run_ollama_analysis:
                _PROSPECTING_STATE["stage"] = f"Crawling & analyzing {company.company_name}..."
                if await _apply_ollama_analysis(company, req.product_focus, req.ollama_model, ollama_status.available):
                    analyzed_count += 1
            else:
                company.analysis_status = "Pending AI Analysis"

            db.commit()
            _PROSPECTING_STATE["companies_found"] = new_companies_count
            _PROSPECTING_STATE["emails_found"] = new_emails_count
            _PROSPECTING_STATE["analyzed_count"] = analyzed_count

        run_log.companies_found = new_companies_count
        run_log.emails_found = new_emails_count
        run_log.analyzed_count = analyzed_count
        run_log.status = "Completed"
        db.commit()

        _PROSPECTING_STATE.update({
            "is_running": False,
            "cancel_requested": False,
            "progress": 100,
            "stage": "Discovery stopped" if _PROSPECTING_STATE.get("cancel_requested") else "Discovery completed",
            "current_company": None,
        })
    except Exception as exc:
        run_log.status = "Failed"
        run_log.error_message = str(exc)
        db.commit()
        _PROSPECTING_STATE.update({
            "is_running": False,
            "stage": "Discovery failed",
            "error": str(exc),
        })
    finally:
        db.close()


def _trigger_discovery_sync(req: DiscoverRequest) -> None:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(_run_discovery_job(req))
    finally:
        loop.close()


async def _run_analyze_pending_job(model: Optional[str], product_focus: str) -> None:
    db = SessionLocal()
    try:
        ollama_status = await OllamaAnalyzer.check_status(model)
        _PROSPECTING_STATE.update({
            "is_running": True,
            "cancel_requested": False,
            "progress": 0,
            "processed": 0,
            "target": 0,
            "analyzed_count": 0,
            "ollama_available": ollama_status.available,
            "stage": "Checking Ollama availability...",
            "error": None,
        })
        if not ollama_status.available:
            _PROSPECTING_STATE.update({
                "is_running": False,
                "stage": "Ollama offline",
                "error": ollama_status.error,
            })
            return

        pending = db.query(TargetCompany).filter(
            TargetCompany.analysis_status.in_(["Pending AI Analysis", "Analysis Failed"])
        ).all()
        _PROSPECTING_STATE["target"] = len(pending)

        analyzed = 0
        for idx, company in enumerate(pending):
            if _PROSPECTING_STATE.get("cancel_requested"):
                break
            _PROSPECTING_STATE["current_company"] = company.company_name
            _PROSPECTING_STATE["processed"] = idx + 1
            _PROSPECTING_STATE["progress"] = int(((idx + 1) / max(1, len(pending))) * 100)
            _PROSPECTING_STATE["stage"] = f"Analyzing {company.company_name} with Ollama..."
            if await _apply_ollama_analysis(company, product_focus, model, True):
                analyzed += 1
            db.commit()
            _PROSPECTING_STATE["analyzed_count"] = analyzed

        _PROSPECTING_STATE.update({
            "is_running": False,
            "progress": 100,
            "stage": f"Analyzed {analyzed} companies with Ollama",
            "current_company": None,
        })
    finally:
        db.close()


def _trigger_analyze_pending_sync(model: Optional[str], product_focus: str) -> None:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(_run_analyze_pending_job(model, product_focus))
    finally:
        loop.close()


@router.get("/presets", response_model=PresetsResponse)
async def get_presets_and_ollama_status():
    ollama_status = await OllamaAnalyzer.check_status()
    return PresetsResponse(presets=BITVIVID_TARGET_PRESETS, ollama=ollama_status)


@router.get("/status")
def get_prospecting_status():
    return dict(_PROSPECTING_STATE)


@router.post("/discover")
def start_discovery(payload: DiscoverRequest, background_tasks: BackgroundTasks):
    if _PROSPECTING_STATE["is_running"]:
        raise HTTPException(status_code=409, detail="A discovery scan is already running.")
    background_tasks.add_task(_trigger_discovery_sync, payload)
    return {"message": "Target company discovery started.", "status": "started"}


@router.post("/stop")
def stop_or_reset_scan():
    """Requests cancellation of an active scan and resets the running lock."""
    _PROSPECTING_STATE["cancel_requested"] = True
    _PROSPECTING_STATE["is_running"] = False
    _PROSPECTING_STATE["stage"] = "Scan stopped by user"
    _PROSPECTING_STATE["current_company"] = None
    return dict(_PROSPECTING_STATE)


@router.post("/analyze-pending")
def analyze_pending_companies(
    background_tasks: BackgroundTasks,
    payload: AnalyzeRequest = AnalyzeRequest(),
):
    if _PROSPECTING_STATE["is_running"]:
        raise HTTPException(status_code=409, detail="A prospecting task is already running.")
    focus = payload.product_focus or "AI video analytics, ANPR, ITMS, crowd analytics, centralized CCTV"
    background_tasks.add_task(_trigger_analyze_pending_sync, payload.ollama_model, focus)
    return {"message": "Ollama batch analysis started.", "status": "started"}


@router.get("", response_model=TargetCompanyListResponse)
@router.get("/", response_model=TargetCompanyListResponse)
def list_target_companies(
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=200),
    search: Optional[str] = None,
    status: Optional[str] = None,
    sector: Optional[str] = None,
    analysis_status: Optional[str] = None,
    buyer_type: Optional[str] = None,
    has_email_only: bool = False,
    include_rejected: bool = False,
    min_fit_score: Optional[int] = Query(None, ge=0, le=100),
    sort_by: str = Query("fit_score"),
    sort_desc: bool = True,
    db: Session = Depends(get_db),
):
    query = db.query(TargetCompany).options(joinedload(TargetCompany.people))

    if not include_rejected:
        query = query.filter(
            or_(
                TargetCompany.is_relevant.is_(True),
                TargetCompany.is_relevant.is_(None),
            )
        )

    if search and search.strip():
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                TargetCompany.company_name.ilike(s),
                TargetCompany.domain.ilike(s),
                TargetCompany.industry.ilike(s),
                TargetCompany.location.ilike(s),
                TargetCompany.fit_reason.ilike(s),
            )
        )
    if status and status != "all":
        query = query.filter(TargetCompany.status == status)
    if sector and sector != "all":
        query = query.filter(TargetCompany.sector == sector)
    if analysis_status and analysis_status != "all":
        query = query.filter(TargetCompany.analysis_status == analysis_status)
    if buyer_type and buyer_type != "all":
        query = query.filter(TargetCompany.buyer_type == buyer_type)
    if min_fit_score is not None:
        query = query.filter(TargetCompany.fit_score >= min_fit_score)
    if has_email_only:
        query = query.filter(TargetCompany.people.any())

    sort_col_map = {
        "fit_score": TargetCompany.fit_score,
        "company_name": TargetCompany.company_name,
        "created_at": TargetCompany.created_at,
        "status": TargetCompany.status,
    }
    sort_col = sort_col_map.get(sort_by, TargetCompany.fit_score)
    if sort_desc:
        query = query.order_by(desc(sort_col).nullslast(), desc(TargetCompany.id))
    else:
        query = query.order_by(sort_col.asc().nullslast(), TargetCompany.id.asc())

    all_matching = query.all()
    total = len(all_matching)
    skip = (page - 1) * limit
    paged = all_matching[skip : skip + limit]
    pages = (total + limit - 1) // limit if total > 0 else 1

    # Aggregate stats across all stored companies
    all_count = db.query(func.count(TargetCompany.id)).scalar() or 0
    with_emails_count = db.query(func.count(TargetCompany.id)).filter(TargetCompany.people.any()).scalar() or 0
    high_fit_count = db.query(func.count(TargetCompany.id)).filter(TargetCompany.fit_score >= 70).scalar() or 0
    pending_ai_count = (
        db.query(func.count(TargetCompany.id))
        .filter(TargetCompany.analysis_status.in_(["Pending AI Analysis", "Analysis Failed"]))
        .scalar()
        or 0
    )
    in_crm_count = db.query(func.count(TargetCompany.id)).filter(TargetCompany.status == "In CRM").scalar() or 0
    total_people = db.query(func.count(CompanyPerson.id)).scalar() or 0

    return TargetCompanyListResponse(
        total=total,
        page=page,
        limit=limit,
        pages=pages,
        stats={
            "total_companies": all_count,
            "with_emails": with_emails_count,
            "high_fit": high_fit_count,
            "pending_ai": pending_ai_count,
            "in_crm": in_crm_count,
            "total_people": total_people,
        },
        items=[_to_company_out(c) for c in paged],
    )


@router.get("/export/csv")
def export_target_companies_csv(
    status: Optional[str] = None,
    has_email_only: bool = False,
    db: Session = Depends(get_db),
):
    query = db.query(TargetCompany).options(joinedload(TargetCompany.people))
    if status and status != "all":
        query = query.filter(TargetCompany.status == status)
    if has_email_only:
        query = query.filter(TargetCompany.people.any())

    companies = query.order_by(desc(TargetCompany.fit_score).nullslast()).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Company Name", "Domain", "Website", "Industry", "Location",
        "Analysis Status", "Fit Score", "Buyer Type", "Matched Products",
        "Pitch Angle", "Person Name", "Designation", "Email", "Email Type",
        "Verification", "Phone", "Status",
    ])
    for comp in companies:
        people = comp.people or [None]
        for person in people:
            writer.writerow([
                comp.company_name,
                comp.domain,
                comp.website_url,
                comp.industry or "",
                comp.location or "",
                comp.analysis_status,
                comp.fit_score if comp.fit_score is not None else "",
                comp.buyer_type or "",
                ", ".join(comp.matched_products or []),
                comp.pitch_angle or "",
                person.full_name or "" if person else "",
                person.designation or "" if person else "",
                person.email if person else "",
                person.email_type if person else "",
                person.verification_status if person else "",
                person.phone or "" if person else "",
                comp.status,
            ])

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=bitvivid_target_companies.csv"},
    )


@router.get("/{company_id}", response_model=TargetCompanyOut)
def get_target_company(company_id: int, db: Session = Depends(get_db)):
    company = (
        db.query(TargetCompany)
        .options(joinedload(TargetCompany.people))
        .filter(TargetCompany.id == company_id)
        .first()
    )
    if not company:
        raise HTTPException(status_code=404, detail="Target company not found")
    return _to_company_out(company)


@router.post("/{company_id}/analyze", response_model=TargetCompanyOut)
async def analyze_single_company(
    company_id: int,
    payload: AnalyzeRequest = AnalyzeRequest(),
    db: Session = Depends(get_db),
):
    company = (
        db.query(TargetCompany)
        .options(joinedload(TargetCompany.people))
        .filter(TargetCompany.id == company_id)
        .first()
    )
    if not company:
        raise HTTPException(status_code=404, detail="Target company not found")

    ollama_status = await OllamaAnalyzer.check_status(payload.ollama_model)
    if not ollama_status.available:
        raise HTTPException(status_code=503, detail=ollama_status.error or "Ollama is offline.")

    if not company.summary:
        crawl_res = await EmailFinderService.crawl_company_site(company.website_url, company.domain)
        company.summary = crawl_res["summary"]
        company.mx_valid = crawl_res["mx_valid"]
        company.last_crawled_at = datetime.now(timezone.utc)

    focus = payload.product_focus or "AI video analytics, ANPR, ITMS, crowd analytics, centralized CCTV"
    await _apply_ollama_analysis(company, focus, payload.ollama_model, True)
    db.commit()
    db.refresh(company)
    return _to_company_out(company)


@router.patch("/{company_id}", response_model=TargetCompanyOut)
def update_target_company(
    company_id: int,
    payload: TargetCompanyUpdate,
    db: Session = Depends(get_db),
):
    company = (
        db.query(TargetCompany)
        .options(joinedload(TargetCompany.people))
        .filter(TargetCompany.id == company_id)
        .first()
    )
    if not company:
        raise HTTPException(status_code=404, detail="Target company not found")

    if payload.status is not None:
        company.status = payload.status
    if payload.notes is not None:
        company.notes = payload.notes
    if payload.industry is not None:
        company.industry = payload.industry
    if payload.location is not None:
        company.location = payload.location
    db.commit()
    db.refresh(company)
    return _to_company_out(company)


@router.post("/{company_id}/people", response_model=CompanyPersonOut)
def add_company_person(
    company_id: int,
    payload: CompanyPersonCreate,
    db: Session = Depends(get_db),
):
    company = db.query(TargetCompany).filter(TargetCompany.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Target company not found")

    em = payload.email.strip().lower()
    if "@" not in em:
        raise HTTPException(status_code=400, detail="Valid email address is required.")

    existing = (
        db.query(CompanyPerson)
        .filter(CompanyPerson.company_id == company_id, CompanyPerson.email == em)
        .first()
    )
    if existing:
        existing.full_name = payload.full_name or existing.full_name
        existing.designation = payload.designation or existing.designation
        existing.phone = payload.phone or existing.phone
        existing.linkedin_url = payload.linkedin_url or existing.linkedin_url
        existing.verification_status = "Manual"
        db.commit()
        db.refresh(existing)
        return CompanyPersonOut.model_validate(existing)

    person = CompanyPerson(
        company_id=company_id,
        full_name=payload.full_name,
        designation=payload.designation,
        email=em,
        email_type=payload.email_type or classify_email_type(em),
        verification_status="Manual",
        phone=payload.phone,
        linkedin_url=payload.linkedin_url,
        source_url=company.website_url,
    )
    db.add(person)
    db.commit()
    db.refresh(person)
    return CompanyPersonOut.model_validate(person)


@router.post("/{company_id}/draft-email", response_model=DraftEmailResponse)
async def draft_cold_email_for_company(
    company_id: int,
    payload: DraftEmailRequest = DraftEmailRequest(),
    db: Session = Depends(get_db),
):
    company = (
        db.query(TargetCompany)
        .options(joinedload(TargetCompany.people))
        .filter(TargetCompany.id == company_id)
        .first()
    )
    if not company:
        raise HTTPException(status_code=404, detail="Target company not found")

    ollama_status = await OllamaAnalyzer.check_status(payload.ollama_model)
    if not ollama_status.available:
        raise HTTPException(status_code=503, detail=ollama_status.error or "Ollama is offline.")

    selected_person: Optional[CompanyPerson] = None
    if payload.person_id:
        selected_person = next((p for p in company.people if p.id == payload.person_id), None)
    if not selected_person and company.people:
        selected_person = next((p for p in company.people if p.email_type == "personal"), company.people[0])

    try:
        draft = await OllamaAnalyzer.draft_cold_email(
            company_name=company.company_name,
            domain=company.domain,
            buyer_type=company.buyer_type,
            matched_products=company.matched_products or [],
            fit_reason=company.fit_reason,
            pitch_angle=company.pitch_angle,
            recipient_name=selected_person.full_name if selected_person else None,
            recipient_designation=selected_person.designation if selected_person else None,
            tone=payload.tone,
            model=payload.ollama_model or company.ollama_model_used,
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    return DraftEmailResponse(
        subject=draft["subject"],
        body=draft["body"],
        recipient_email=selected_person.email if selected_person else None,
        recipient_name=selected_person.full_name if selected_person else None,
        ollama_model_used=draft["ollama_model_used"],
    )


@router.post("/{company_id}/push-to-crm")
def push_company_to_crm(
    company_id: int,
    payload: PushToCRMRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(AuthService.get_current_user),
):
    company = (
        db.query(TargetCompany)
        .options(joinedload(TargetCompany.people))
        .filter(TargetCompany.id == company_id)
        .first()
    )
    if not company:
        raise HTTPException(status_code=404, detail="Target company not found")

    selected_person: Optional[CompanyPerson] = None
    if payload.person_id:
        selected_person = next((p for p in company.people if p.id == payload.person_id), None)
    if not selected_person and company.people:
        selected_person = next((p for p in company.people if p.email_type == "personal"), company.people[0])

    pitch_parts = []
    if company.buyer_type:
        pitch_parts.append(f"Buyer Type: {company.buyer_type}")
    if company.fit_score is not None:
        pitch_parts.append(f"Fit Score: {company.fit_score}/100")
    if company.pitch_angle:
        pitch_parts.append(f"Pitch: {company.pitch_angle}")
    if payload.remarks:
        pitch_parts.append(payload.remarks)
    pitch_parts.append(f"Website: {company.website_url}")

    crm_record = CRMRecord(
        tender_id=None,
        user_id=current_user.id,
        entered_date=date.today(),
        lead_status=payload.lead_status or "Warm",
        bidding_status="Reviewing",
        company_name=company.company_name,
        client_name=selected_person.full_name if selected_person else None,
        client_designation=selected_person.designation if selected_person else None,
        client_phone=selected_person.phone if selected_person else None,
        client_email=selected_person.email if selected_person else None,
        linkedin_url=selected_person.linkedin_url if selected_person else None,
        remarks="\n".join(pitch_parts),
        visibility=payload.visibility or "all",
    )
    db.add(crm_record)
    db.flush()

    company.status = "In CRM"
    company.crm_record_id = crm_record.id
    db.commit()

    return {
        "message": f"Pushed {company.company_name} to Bidding CRM.",
        "crm_record_id": crm_record.id,
        "company_status": company.status,
    }


@router.delete("/{company_id}")
def delete_target_company(company_id: int, db: Session = Depends(get_db)):
    company = db.query(TargetCompany).filter(TargetCompany.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Target company not found")
    db.delete(company)
    db.commit()
    return {"message": f"Deleted {company.company_name}"}
