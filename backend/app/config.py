from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Reads values from environment variables, or from backend/.env locally."""

    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = ""
    admin_api_key: str = ""
    demo_admin_key: str = ""
    groq_api_key: str = ""


settings = Settings()
