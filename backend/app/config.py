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

    # Supabase Auth. The service role key bypasses all security: backend only.
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    # The demo admin's password is public, so the account is refused unless this
    # is true. Leave it false on any public deployment.
    demo_admin_enabled: bool = False
    demo_admin_email: str = "admin@example.com"


settings = Settings()
