import os
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Reads values from environment variables, or from backend/.env locally."""

    # env_ignore_empty: a blank line copied from .env.example (e.g. LLM_DAILY_LIMIT=)
    # means "use the default" instead of failing to start.
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", extra="ignore", env_ignore_empty=True
    )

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

    # The most LLM calls the whole app may make in 24 hours (one chat message can
    # need two or three when the assistant looks up orders).
    llm_daily_limit: int = 1000

    # The interactive API docs (/docs, /redoc, /openapi.json). Off by default when
    # running on Railway, where the API is public; on elsewhere. API_DOCS sets it.
    api_docs: bool | None = None

    # Langfuse: traces of the AI features (app/observability.py). Off without both keys.
    langfuse_enabled: bool = True
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    # Langfuse's own pages now call this LANGFUSE_BASE_URL, so both names work.
    langfuse_host: str = Field(
        "https://cloud.langfuse.com",
        validation_alias=AliasChoices("langfuse_host", "langfuse_base_url"),
    )
    # Separates local traces from live ones. Default: production on Railway.
    langfuse_tracing_environment: str = ""
    # Which version of the prompts to use (app/prompts.py).
    langfuse_prompt_label: str = "production"

    @property
    def on_railway(self) -> bool:
        return bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RAILWAY_ENVIRONMENT_NAME"))

    @property
    def show_api_docs(self) -> bool:
        return not self.on_railway if self.api_docs is None else self.api_docs

    @property
    def trace_environment(self) -> str:
        return self.langfuse_tracing_environment or ("production" if self.on_railway else "development")


settings = Settings()
