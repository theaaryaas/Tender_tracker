import json
from pathlib import Path
from typing import Dict, Any, List
from target_company.schemas import TargetPreset

COMPANY_PROFILE_PATH = Path(__file__).resolve().parent.parent / "backend" / "data" / "company_profile.json"

BITVIVID_TARGET_PRESETS: List[TargetPreset] = [
    TargetPreset(
        id="smart_city_si",
        label="Smart City & Safe City SIs",
        description="Smart City SPVs, Municipal Corps & System Integrators needing VMS and AI surveillance.",
        product_focus="VMS (Video Management Software), AI Surveillance Software, Crowd Analytics, Safe City ICCC",
        target_industry="Smart City SPVs, System Integrators & GovTech EPCs",
        default_queries=[
            "smart city system integrator surveillance India",
            "intelligent transportation system India",
            "Indian information technology smart city ICCC company",
        ],
        osm_tags=["Smart Cities Mission", "List of municipal corporations in India", "List of Indian IT companies"],
    ),
    TargetPreset(
        id="highway_anpr_itms",
        label="Highway, Toll & AITMS EPCs",
        description="Highway EPCs, toll operators, Metro & Transit authorities needing AITMS and ANPR.",
        product_focus="AITMS (AI Traffic Management System), Multi-language ANPR, VMS for Highway Surveillance",
        target_industry="Highway EPC, Toll Management, Metro & Traffic Authorities",
        default_queries=[
            "Indian infrastructure engineering company highway",
            "highway toll management ATMS ITMS India",
            "intelligent transportation system India",
        ],
        osm_tags=["Urban rail transit in India", "Expressways of India", "List of public sector undertakings in India"],
    ),
    TargetPreset(
        id="security_partners",
        label="CCTV & Security Hardware Partners",
        description="IP camera OEMs, NVR vendors & BMS integrators who can bundle BitVivid VMS & AI surveillance.",
        product_focus="OEM VMS (Video Management Software) & AI Surveillance Analytics",
        target_industry="CCTV OEMs, Electronic Security Distributors & BMS Integrators",
        default_queries=[
            "video management software surveillance company",
            "CCTV security camera manufacturer integrator India",
            "electronic security system integrator India",
        ],
        osm_tags=["List of Indian IT companies"],
    ),
    TargetPreset(
        id="logistics_ports",
        label="Ports, Warehousing & Logistics Parks",
        description="Port Trusts, ICDs & logistics operators needing centralized VMS and gate ANPR.",
        product_focus="Centralized VMS, Gate ANPR, AITMS Yard Tracking & Perimeter Surveillance",
        target_industry="Ports, ICDs, Warehousing & Logistics Parks",
        default_queries=[
            "Indian logistics warehousing port company",
            "container freight station terminal India",
        ],
        osm_tags=["List of ports in India"],
    ),
    TargetPreset(
        id="industrial_campus",
        label="Industrial Plants & Large Campuses",
        description="PSUs, manufacturing plants & campuses needing multi-site VMS and AI safety surveillance.",
        product_focus="Multi-site VMS, AI Perimeter & PPE Safety Surveillance Software",
        target_industry="PSUs, Manufacturing Plants, Industrial Estates & Campuses",
        default_queries=[
            "Indian engineering infrastructure conglomerate",
            "industrial park SEZ facility management India",
        ],
        osm_tags=["List of public sector undertakings in India", "List of steel producers in India"],
    ),
]


def get_preset_by_id(preset_id: str) -> TargetPreset | None:
    return next((p for p in BITVIVID_TARGET_PRESETS if p.id == preset_id), None)


def load_bitvivid_profile() -> Dict[str, Any]:
    """Loads BitVivid company capabilities from backend/data/company_profile.json if available."""
    try:
        if COMPANY_PROFILE_PATH.exists():
            return json.loads(COMPANY_PROFILE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {
        "company_name": "BitVivid Solutions Private Limited",
        "direct_bidder_type": "VMS, AITMS, and AI Surveillance Software OEM and solution provider",
        "known_project_experience": [
            "MP Police ITMS across 8 cities",
            "Magh Mela 2026 surveillance and crowd analytics",
            "Prayagraj Smart City surveillance and analytics",
            "Ghaziabad Safe City surveillance",
            "Land Ports Authority of India multi-language ANPR",
            "Cotton Corporation of India centralized CCTV",
        ],
    }
