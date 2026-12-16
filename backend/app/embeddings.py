import logging
from functools import lru_cache

from fastembed import TextEmbedding

from app.config import BACKEND_DIR

logger = logging.getLogger("uvicorn.error")

# A small open-source model that runs inside this app: no API key and no cost.
# It is downloaded once (about 90 MB) into backend/.models.
MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class EmbeddingError(Exception):
    """Embeddings could not be created."""


@lru_cache  # Load the model once, then keep it in memory.
def load_model() -> TextEmbedding:
    return TextEmbedding(MODEL, cache_dir=str(BACKEND_DIR / ".models"), threads=1)


def embed(texts: list[str]) -> list[str]:
    """Turn each text into a vector, written the way pgvector reads it: "[0.1, ...]".

    Products and searches must use the same model, or their vectors can't be compared.
    """
    try:
        return [str(vector.tolist()) for vector in load_model().embed(texts)]
    except Exception as error:  # Downloading or running the model can fail in many ways.
        raise EmbeddingError(f"Could not create embeddings: {error!r}") from error


def product_text(name: str, description: str) -> str:
    """The part of a product that its embedding represents."""
    return f"{name}: {description}"


def embed_product(name: str, description: str) -> str | None:
    """Embed one product. Returns None on failure, so the product can still be saved."""
    try:
        return embed([product_text(name, description)])[0]
    except EmbeddingError as error:
        logger.error("Product saved without an embedding: %s", error)
        return None
