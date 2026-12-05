# Deploying the PalmMind RAG backend + Streamlit UI (free tier)

Live stack: **Render** (FastAPI) + **Neon** (Postgres) + **Upstash** (Redis) +
**Qdrant Cloud** (vectors) + **Streamlit Community Cloud** (UI).
Vercel is not used — it cannot run a persistent FastAPI server or a Streamlit app.

## 1. Files in this repo

- `render.yaml` — Render Blueprint for the API (native Python 3.10, free plan,
  Singapore region). Build: `pip install -r requirements.txt`. Before each
  deploy it runs `alembic upgrade head` (migrations). Start:
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Health check: `/health`.
- `.github/workflows/ci.yml` — runs ruff, mypy and pytest on every push/PR.
  Render and Streamlit already redeploy on every push to `main`; this check is
  the early warning, not a gate.
- `ui/streamlit_app.py` — reads the API address from `PALMMIND_API_URL`
  (Streamlit secret or environment variable).

## 2. Create the hosted services (all free, no card)

1. **Neon** (neon.tech) — new project, Postgres. Copy the connection string.
   It looks like `postgresql://user:pass@host/db?sslmode=require`.
2. **Upstash** (upstash.com) — new Redis database (TLS). Copy the `rediss://`
   URL from the details page.
3. **Qdrant Cloud** (cloud.qdrant.io) — new free cluster (1 GB). Copy the
   cluster URL (`https://....cloud.qdrant.io`) and create an API key.
4. **Render** (render.com) — New → Blueprint → connect this repo.
   Render creates the `palmmind-rag-api` web service from `render.yaml`.

## 3. Environment variables on Render

Set these on the web service (Environment tab). `DATABASE_URL` is the one
people get wrong — read the note.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Neon string **rewritten to `postgresql+psycopg://`** (see below) |
| `QDRANT_URL` | Qdrant Cloud cluster URL |
| `QDRANT_API_KEY` | Qdrant Cloud API key |
| `REDIS_URL` | Upstash `rediss://` URL |
| `SUBQ_API_KEY` | SubQ API key (from the SubQ console) |
| `GOOGLE_API_KEY` | Google API key (Google AI Studio, for embeddings) |
| `GOOGLE_EMBEDDING_MODEL` | `gemini-embedding-001` (already in `render.yaml`) |
| `ENVIRONMENT` | `production` (already in `render.yaml`) |

**DATABASE_URL trap:** the app installs only `psycopg` 3, not `psycopg2`, and
its setting defaults to `postgresql+psycopg://...`. Neon hands you
`postgresql://user:password@host:port/dbname?sslmode=require`. Change only the
scheme — `postgresql://` → `postgresql+psycopg://` — and keep everything
else, including `?sslmode=require`. If you paste Neon's string unchanged,
SQLAlchemy tries to load `psycopg2` and the app fails to start.

## 4. Streamlit Community Cloud

1. New app → this repo → main file `ui/streamlit_app.py`.
2. It installs from `ui/requirements-ui.txt` (`streamlit`, `httpx`).
3. Advanced settings → Secrets, add one line:
   `PALMMIND_API_URL = "https://palmmind-rag-api.onrender.com"`
   (use the real Render URL once the API is live). The sidebar "Backend URL"
   field can also be set by hand, but it resets every session — the secret is
   the permanent fix.

## 5. Check it live

1. `curl https://<your-api>.onrender.com/health` → `{"status": "ok"}`
   (first visit after idle takes ~30–60 s — the free service sleeps).
2. Upload a small `.txt` in the Streamlit app → a document ID and chunk count.
3. Ask a question about it in Chat → an answer with cited sources.
4. Book an interview through chat → confirm it, then check the booking form.

## 6. Know the limits

- **No authentication.** The API has no auth and no per-user scoping — anyone
  with the Render URL can upload files and chat, and that spends your SubQ
  and Google credits. Do not publish the raw API URL; link the Streamlit app
  only. If the demo gets abused, add an API-key check in front of it.
- **Free services sleep.** Render sleeps after 15 idle minutes; Neon compute
  scales to zero after 5 idle minutes; Streamlit sleeps after inactivity.
  First load is slow, then it is normal.
- **Render's own free Postgres is not used here on purpose** — it expires
  (about 30 days) and is deleted. Neon does not expire.
- Uploads are capped at 10 MB (`UPLOAD_MAX_BYTES`); ingestion is synchronous,
  so very large documents are slow; bookings are UTC-only.
