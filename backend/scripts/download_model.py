"""Download the embedding model while the app is being built (see railway.json).

Run from the backend folder: python -m scripts.download_model
"""

from app.embeddings import load_model

if __name__ == "__main__":
    load_model()
    print("Embedding model is ready")
