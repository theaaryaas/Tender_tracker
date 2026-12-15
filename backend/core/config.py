import os
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    PROJECT_NAME: str = "BitVivid Tender Intelligence"
    API_V1_STR: str = "/api/v1"
    
    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR}/tenders.db")
    
    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
        "*"
    ]
    
    # JWT Security
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "bitvivid_super_secret_jwt_key_2026_tender_intelligence_production")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 30 # 30 days
    
    # Scraping Defaults
    DEFAULT_DELAY_SECONDS: float = 1.0
    DEFAULT_GEM_PAGES: int = 3
    USER_AGENT: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )

    # Local Ollama LLM Configuration (loaded from .env / environment variables)
    OLLAMA_ENABLED: bool = True
    OLLAMA_BASE_URL: str = "http://host.docker.internal:11434"
    OLLAMA_MODEL: str = ""
    OLLAMA_VISION_MODEL: str = ""
    OLLAMA_TIMEOUT_SECONDS: float = 150.0
    OLLAMA_VISION_TIMEOUT_SECONDS: float = 180.0
    OLLAMA_MAX_CHARS: int = 32000

    class Config:
        env_file = (".env", str(BASE_DIR.parent / ".env"))
        case_sensitive = True
        extra = "ignore"

settings = Settings()

