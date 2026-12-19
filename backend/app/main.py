import logging
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import observability, prompts
from app.assistant import PROMPT_NAME, SYSTEM_PROMPT
from app.config import settings
from app.database import pool
from app.embeddings import EmbeddingError, embed
from app.routers import admin, assistant, auth, categories, chat, checkout, orders, products, returns

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not set. Add it to backend/.env first.")
    pool.open()
    try:
        embed(["warm up"])  # Load the model now, so the first search isn't slow.
    except EmbeddingError as error:
        logger.error("Search will use keywords only. %s", error)
    observability.start()
    prompts.get_prompt(PROMPT_NAME, SYSTEM_PROMPT)  # Look for the latest version early.
    yield
    observability.stop()
    pool.close()


docs = settings.show_api_docs
app = FastAPI(
    title="AI Smart Store API",
    lifespan=lifespan,
    docs_url="/docs" if docs else None,
    redoc_url="/redoc" if docs else None,
    openapi_url="/openapi.json" if docs else None,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Responses are JSON for the store's own pages: browsers shouldn't guess other
    types, frame them, or cache personal data."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path.startswith(("/api/auth", "/api/orders", "/api/returns", "/api/admin",
                                    "/api/checkout", "/api/assistant", "/api/chat")):
        response.headers.setdefault("Cache-Control", "no-store")
    return response
app.include_router(categories.router)
app.include_router(products.router)
app.include_router(chat.router)
app.include_router(admin.router)
app.include_router(auth.router)
app.include_router(checkout.router)
app.include_router(orders.router)
app.include_router(returns.router)
app.include_router(assistant.router)


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(request: Request, error: psycopg.OperationalError):
    logger.error("Database error: %s", error)
    return JSONResponse({"detail": "Database is unavailable. Try again shortly."}, 503)


@app.exception_handler(psycopg.DataError)
def invalid_data(request: Request, error: psycopg.DataError):
    return JSONResponse({"detail": "The request contains invalid characters or values."}, 400)


@app.get("/api/health")
def health():
    """Lets the frontend (and later Railway) check that the API is running."""
    return {"status": "ok"}
