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

## Accounts

Sign-in uses Supabase Auth through the backend: tokens live in httpOnly cookies, and each user's role (customer or admin) is stored in the `profiles` table. Create the demo accounts (safe to run again):

```bash
cd backend && .venv/bin/python -m scripts.seed_auth
```

| Account  | Email                  | Password         |
| -------- | ---------------------- | ---------------- |
| Customer | `customer@example.com` | `CustomerDemo@123` |
| Admin    | `admin@example.com`    | `AdminDemo@123`    |

These are development credentials. The backend refuses the demo admin unless `DEMO_ADMIN_ENABLED=true`, so leave that unset on public deployments and make a private account an admin instead:

```bash
cd backend && .venv/bin/python -m scripts.seed_auth --promote you@example.com
```

## Update an existing database

Schema changes live in `backend/db/migrations`, numbered in the order they run. Apply the new ones (each is recorded in the `schema_migrations` table and never runs twice):

```bash
cd backend && .venv/bin/python -m scripts.migrate --dry-run   # try, then undo
cd backend && .venv/bin/python -m scripts.migrate
```

## Monitor the AI with Langfuse (optional)

Every chat, return step and product search can be recorded as a trace: what was retrieved, the LLM calls with their tokens and estimated cost, tool calls, errors and timings. Without keys the app works the same, just untraced.

1. Sign up at [cloud.langfuse.com](https://cloud.langfuse.com) (free, no card), create an organization and a project, then create keys under **Settings > API Keys**.
2. Add `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_HOST` (your region's URL) to `backend/.env`, and to the backend's variables on Railway. Never add them to Vercel.
3. Check the connection, then upload the assistant's prompt as version 1:

```bash
cd backend && .venv/bin/python -m scripts.langfuse_admin check
cd backend && .venv/bin/python -m scripts.langfuse_admin push
```

Set `LANGFUSE_ENABLED=false` to turn tracing off. Once a prompt is uploaded, the version labelled `production` in Langfuse replaces the one in the code within about five minutes, so treat access to the Langfuse project like access to the code. The copy in the code is used whenever Langfuse can't be reached.

To try a new prompt, upload it with `push --file new.txt --label candidate`, compare with `diff --label candidate --against production`, and run the backend with `LANGFUSE_PROMPT_LABEL=candidate`.

Names, emails, phone numbers, addresses, payment details, keys and photos are removed before anything is sent (`backend/app/sanitize.py`), and customers appear only as a scrambled id. Addresses typed into the chat are recognised by their usual phrasings, so that one rule is best effort.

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
