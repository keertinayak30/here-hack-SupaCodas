# pyre-ignore-all-errors
# ============================================================================
# Application Configuration & Environment Variables
# ============================================================================
import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Ensure absolute paths resolve relative to this file
BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """
    Centralized configuration managed by pydantic-settings.
    Validates and loads environment variables from backend/.env
    """
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Context & Environment
    env: str = "development"
    log_level: str = "INFO"

    # Ports
    backend_port: int = 8080
    frontend_port: int = 5174

    # Core Paths
    baseline_geojson_path: str = str(PROJECT_ROOT / "baseline_consolidated.geojson")
    
    # Optional 3rd Party API Keys (Agent integration)
    openai_api_key: str | None = None
    mapbox_access_token: str | None = None
    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    tripadvisor_api_key: str | None = None
    one_map_token: str | None = None

    # Extraction Settings
    request_timeout_seconds: int = 15
    max_retries: int = 2

# Constants mapped directly from previous versions
HERE_DIR = str(PROJECT_ROOT / "here")
MATCH_STRONG = 0.85
MATCH_MODERATE = 0.55
MATCH_WEAK = 0.40
SEARCH_RADIUS_M = 100.0   # Singapore buildings are large; 100m avoids false-closed


# Singleton Settings Instance
settings = Settings()

# Setup logging automatically based on config
import logging
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
