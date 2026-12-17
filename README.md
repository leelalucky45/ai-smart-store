# AI Smart Store

AI-powered e-commerce app: Next.js → FastAPI → Supabase (pgvector), with Groq and a local embedding model.

## Set up the database (first time only)

Copy `backend/.env.example` to `backend/.env`, set `DATABASE_URL`, then:

```bash
cd backend && .venv/bin/python -m scripts.setup_db
```

Then add the full sample catalogue (about 85 products, priced in Indian rupees, with return policies) and create the embeddings used by semantic search. The first run downloads a free embedding model (about 90 MB) that runs locally, so there is no API quota to use up:

```bash
cd backend && .venv/bin/python -m scripts.seed_catalogue
```

Both scripts are safe to run again: nothing is duplicated, and only products without an embedding are embedded.

## Update an existing database

Schema changes live in `backend/db/migrations`, numbered in the order they run. Apply the new ones (each is recorded in the `schema_migrations` table and never runs twice):

```bash
cd backend && .venv/bin/python -m scripts.migrate --dry-run   # try, then undo
cd backend && .venv/bin/python -m scripts.migrate
```

## Run locally

Backend (terminal 1):

```bash
cd backend
python3 -m venv .venv                          # first time only
.venv/bin/pip install -r requirements-dev.txt  # first time only
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Frontend (terminal 2):

```bash
cd frontend
npm install   # first time only
npm run dev
```

Open port 3000. API docs are at http://localhost:8000/docs.

## Test

```bash
cd backend && .venv/bin/python -m pytest
cd frontend && npm run lint && npm run build
```
