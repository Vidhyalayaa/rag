# PalmMind AI Backend

A typed FastAPI backend for document ingestion and conversational retrieval-augmented generation (RAG) with interview booking.

## What this project does

- Ingests `.pdf` and `.txt` uploads, validates them, extracts and normalizes text.
- Chunks text with a selectable strategy: `fixed_window` or `recursive_structure`.
- Embeds chunks with Google embeddings and stores vectors in Qdrant, with document/chunk metadata in PostgreSQL.
- Answers multi-turn questions with explicit RAG orchestration: Redis history, vector retrieval, context composition, LLM generation.
- Books interviews through conversation: collects name, email, date, and time, validates them in application code, asks for explicit confirmation, and only then persists the booking.
- Returns stable error shapes and never silently substitutes fake embeddings, answers, or persistence.

## Stack

- FastAPI + Pydantic for the API and schemas
- PostgreSQL (SQLAlchemy 2.x + Alembic) for document metadata and bookings
- Qdrant for vector storage and similarity search
- Redis for conversation memory and partial booking state
- SubQ Savant for chat completions
- Google embeddings (REST batch embedding endpoint)

## Local setup

1. Create and activate a virtual environment, then install dependencies:

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

2. Start local dependencies:

   ```bash
   docker compose up -d
   ```

3. Create a local environment file from the template and fill in real credentials:

   ```bash
   cp .env.example .env
   ```

4. Apply database migrations:

   ```bash
   .venv/bin/alembic upgrade head
   ```

5. Start the API:

   ```bash
   .venv/bin/uvicorn app.main:app --reload
   ```

## Environment variables

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL SQLAlchemy URL |
| `QDRANT_URL` / `QDRANT_API_KEY` / `QDRANT_COLLECTION` | Qdrant connection and collection name |
| `REDIS_URL` | Redis connection URL |
| `SUBQ_API_KEY` / `SUBQ_BASE_URL` / `SUBQ_CHAT_MODEL` | Chat provider credentials and model |
| `GOOGLE_API_KEY` / `GOOGLE_EMBEDDING_MODEL` / `GOOGLE_EMBEDDING_BASE_URL` / `GOOGLE_EMBEDDING_DIMENSIONS` | Embedding provider credentials, model, and vector size |
| `UPLOAD_MAX_BYTES` | Maximum upload size (default 10 MiB) |
| `RETRIEVAL_DEFAULT_LIMIT` / `RETRIEVAL_MAX_LIMIT` | Retrieval result limits |
| `CONTEXT_MAX_CHARS` | Maximum composed context size |
| `REDIS_TTL_SECONDS` / `REDIS_MAX_MESSAGES` | Conversation history expiry and retention |

Never commit real credentials. `.env` is ignored by Git.

## API

### Health

```bash
curl http://localhost:8000/health
```

### Upload a document

```bash
curl -X POST http://localhost:8000/api/v1/documents \
  -F "file=@notes.txt;type=text/plain" \
  -F "chunking_strategy=recursive_structure"
```

Response:

```json
{"document_id": "e3f1...", "status": "completed", "chunk_count": 4}
```

### Get document metadata

```bash
curl http://localhost:8000/api/v1/documents/e3f1...
```

### Chat (RAG)

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"conversation_id": "demo-1", "message": "What does the document say about onboarding?"}'
```

Response:

```json
{
  "conversation_id": "demo-1",
  "answer": "The onboarding section covers ...",
  "sources": [{"document_id": "e3f1...", "chunk_id": "9a2c...", "chunk_index": 1, "score": 0.82}],
  "booking": null
}
```

### Booking

Booking continues in the same chat endpoint:

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"conversation_id": "demo-1", "message": "I would like to book an interview, my name is Alex"}'
```

The assistant collects name, email, date, and time one field at a time, shows a summary, and only stores the booking after an explicit confirmation. `booking` reports `status`, `missing_fields`, and the `booking_id` after confirmation.

## Architecture

- `app/api/` - versioned routes and dependency wiring
- `app/services/` - ingestion, retrieval, chat orchestration, memory, booking
- `app/providers/` - SubQ, Google embeddings, and Qdrant adapters behind typed protocols
- `app/db/` - models, repositories, and session lifecycle
- `app/ingestion/` - upload policy, validation, extraction, normalization, and chunking
- `app/schemas/` - request/response and error models
- `migrations/` - Alembic revisions

### Chunking strategies

- `fixed_window`: character windows of `chunk_size` with `chunk_overlap`.
- `recursive_structure`: prefers paragraph, line, sentence, then word boundaries, with a bounded hard-split fallback and best-effort overlap.

Every chunk carries a stable index and its source character span.

### Booking behavior

- Intent and fields are extracted by the LLM, then validated in application code.
- Ambiguous intent triggers a clarification; ordinary questions are not treated as bookings.
- Name, email, date, and time are required; date/time values must be valid and in the future.
- Date/time values are interpreted as UTC.
- Partial state is stored per conversation in Redis and never shared between conversations.
- A booking is persisted only after an explicit confirmation, and the API reports success only after the database commit succeeds.

### Failure handling

Provider and dependency failures return stable error shapes and never expose credentials or provider response bodies:

- 400/413/415 - upload validation errors
- 422 - request validation errors
- 502 - embedding, vector-store, LLM, or ingestion provider failures
- 503 - Redis conversation memory unavailable

## Demo UI (optional)

`ui/` contains an optional Streamlit client (upload, document lookup, chat with sources and booking state). It is a demo frontend only - the backend API works without it. See [ui/README](./ui/README.md).

## Quality checks

```bash
.venv/bin/ruff check app migrations tests
.venv/bin/mypy
.venv/bin/pytest
```

## Migrations

Apply the schema:

```bash
.venv/bin/alembic upgrade head
```

Create a new revision after changing models:

```bash
.venv/bin/alembic revision --autogenerate -m "describe change"
```

See `migrations/README` for details.

## Notes and limitations

- Tests use SQLite, fake Redis (`fakeredis`), and in-memory fakes for embeddings, vectors, and the LLM; live provider integrations are not exercised by the default test suite. The suite contains 229 tests.
- Embeddings default to `gemini-embedding-001` with 768 dimensions; the dimension is configurable and every response is validated against it.
- Ingestion is synchronous within the request. Very large documents may need background processing in a production deployment.
- A failed upload is left visible as a `failed` document; retries create a new document rather than deduplicating content.
- Booking times are interpreted as UTC only; there is no calendar integration or per-timezone interpretation.
- There is no authentication or per-user scoping in this backend; it is intended as a service behind a trusted gateway.
- No UI is included. No FAISS, Chroma, or `RetrievalQAChain` is used; retrieval and prompt assembly are explicit application code.
