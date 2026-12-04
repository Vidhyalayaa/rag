# AI/ML Intern Backend Task — Implementation Instructions

## 1. Goal

Build a clean, typed backend for document ingestion and conversational retrieval-augmented generation (RAG), including interview booking. This repository should contain a runnable API, tests, and setup documentation suitable for a GitHub submission.

## 2. Required scope

### Document ingestion

- Provide a REST endpoint to upload `.pdf` and `.txt` files.
- Accept `.pdf` as `application/pdf` and `.txt` as `text/plain`; default maximum upload size is 10 MiB and is configurable with `UPLOAD_MAX_BYTES`.
- Validate file type and reject empty, unsupported, or invalid files with useful HTTP errors.
- Extract readable text from both supported formats.
- Let the caller select one of two chunking strategies:
  - **Fixed window:** split text into configured-size windows with overlap.
  - **Recursive structure-aware:** split on paragraph/sentence boundaries first, falling back to smaller boundaries when necessary; preserve configured overlap where practical.
- Generate an embedding for each chunk and upsert vectors to one supported vector database.
- Save document and chunk metadata in a SQL or NoSQL database. Metadata should make stored vectors traceable to their source document and chunk.
- Return a stable document identifier and useful ingestion status/counts.

### Conversational RAG

- Provide a REST endpoint for multi-turn questions.
- Keep conversation history in Redis, scoped to a caller-provided conversation/session ID.
- Retrieve relevant document chunks from the vector database and construct the prompt/context in application code. Do not use `RetrievalQAChain` or an equivalent opaque end-to-end chain.
- Return an answer and, where available, source references.
- Support interview booking by collecting and validating **name, email, date, and time** through the conversation.
- Use an LLM to help identify booking intent and extract supplied fields, but validate the result in application code. Ask for missing or ambiguous fields rather than creating an incomplete booking.
- Persist confirmed booking information in the application database. Do not claim a booking was saved unless persistence succeeded.

## 3. Constraints

- Use FastAPI (preferred) or another suitable Python REST framework.
- Do not use FAISS or Chroma.
- Do not build a UI.
- Do not use `RetrievalQAChain`.
- Keep API, domain logic, integrations, persistence, and configuration separated into clear modules.
- Use Python type annotations and typed request/response models throughout.
- Do not commit credentials. Read provider keys and service URLs from environment/configuration.
- Surface integration and validation errors explicitly; do not silently substitute fake embeddings, answers, or successful persistence.

## 4. Confirmed implementation choices

- FastAPI + Pydantic for the API and schemas.
- PostgreSQL for document metadata and bookings, Qdrant for vectors, and Redis for conversation memory.
- SQLAlchemy 2.x with Alembic for SQL persistence and migrations; use SQLite for isolated unit tests and PostgreSQL for integration testing.
- SubQ Savant (`subq-savant-1.4`) for conversational LLM requests and Google for embeddings. Select and verify the Google embedding model ID and dimensions before implementing its adapter; configure credentials and models through environment variables.
- Store complete, validated, explicitly confirmed booking requests in the database. Do not integrate an external calendar unless the scope is later changed.
- Interpret booking date/time using UTC.
- Docker Compose for local Redis, Qdrant, and SQL services.
- Pytest for unit and API/integration tests.

Do not hard-code credentials. Keep model IDs and service URLs configurable.
Apply database changes with `.venv/bin/alembic upgrade head`; see [migrations/README](./migrations/README) for revision workflow.

## 5. Design and quality requirements

- Do not add code comments or docstrings; keep code self-explanatory.
- Keep route handlers thin; put orchestration in services and external calls behind small adapters.
- Use dependency injection/configuration for database, vector-store, Redis, embedding, and LLM clients.
- Make ingestion traceable and retry-conscious: persist a document ID, chunk IDs, strategy, and source metadata; avoid creating duplicate records on a retry where feasible.
- Keep booking creation separate from conversational field extraction. Validate email and date/time as UTC and require user confirmation before persistence.
- Add sensible upload size limits and avoid trusting the filename or MIME type alone.
- Never log secrets, complete uploaded document contents, or unnecessary personal booking details.
- Document required environment variables, local setup, migrations/schema initialization, API usage, and test commands.

## 6. API contract to implement

The paths below are a proposed contract; keep them consistent if adjusted:

- `POST /api/v1/documents` — multipart upload with a `chunking_strategy` selection; returns document ID, status, and chunk count.
- `GET /api/v1/documents/{document_id}` — returns persisted document metadata/status.
- `POST /api/v1/chat` — accepts `conversation_id` and `message`; returns the assistant response, conversation ID, optional sources, and booking state/next required field when relevant.
- `GET /health` — reports application health without exposing secrets.

Use explicit request/response models, appropriate status codes, and stable error shapes. Do not expose internal stack traces in API responses.

## 7. Definition of done

- The API starts from documented local instructions.
- Both supported file types ingest successfully; unsupported, empty, and invalid files fail clearly.
- Both chunking strategies are selectable and produce bounded, overlapping chunks with source metadata.
- Embeddings are stored in the chosen vector database and document metadata is stored in SQL/NoSQL.
- A chat turn retrieves context and generates an answer using explicit application orchestration.
- Redis history supports follow-up turns and is isolated by conversation ID.
- Booking collection handles missing/invalid fields, requests confirmation, and persists only confirmed complete bookings.
- Automated tests cover the core flows and key failure cases; tests do not require live vendor credentials by default.
- No prohibited libraries/chains, secrets, or UI are included.
- README/setup documentation and example requests are ready for a reviewer.

## 8. Very small, dependency-ordered sub-sprints

Each sub-sprint should end with a runnable/testable increment. Keep commits small and avoid beginning dependent work until the preceding acceptance check passes.

### Sprint 0 — Confirm decisions and initialize

1. Confirm the proposed SQL, vector-store, LLM, and embedding providers.
2. Confirm booking timezone semantics and whether booking is available to every chat user or gated by intent.
3. Create the Python project skeleton and package layout.
4. Add dependency management, formatting/linting, typing, and test configuration.
5. Add `.env.example` with placeholders only and verify secret files are ignored.

**Exit check:** a clean environment can install dependencies and run a minimal test.

### Sprint 1 — Configuration and application shell

1. Add typed settings loaded from environment variables.
2. Add the FastAPI application factory and versioned router.
3. Add a consistent API error response and request validation behavior.
4. Add `/health`.
5. Add an application startup test.

**Exit check:** API starts with test configuration and health checks pass.

### Sprint 2 — Persistence foundation

1. Define document, chunk metadata, and booking persistence models.
2. Add database connection/session lifecycle and schema migration or initialization.
3. Add repository interfaces and SQL implementations.
4. Add repository tests using an isolated test database.

**Exit check:** document metadata and a booking can be stored and read in tests.

### Sprint 3 — File validation and extraction

1. Define upload limits and accepted extensions/content types.
2. Implement safe `.txt` decoding and extraction.
3. Implement PDF text extraction and empty/scanned-PDF handling.
4. Add tests for valid, empty, malformed, and unsupported files.

**Exit check:** both supported formats yield normalized text or explicit useful errors.

### Sprint 4 — Chunking

1. Define typed chunk strategy/options and chunk result metadata.
2. Implement fixed-window chunking with overlap.
3. Implement recursive structure-aware chunking with bounded fallback.
4. Test empty input, short input, overlap, boundaries, and maximum chunk size.

**Exit check:** both strategies produce deterministic, source-traceable bounded chunks.

### Sprint 5 — Embedding and vector-store adapters

1. Define typed embedding and vector-store protocols.
2. Implement the selected embedding provider adapter.
3. Implement the selected vector database adapter and health/config validation.
4. Attach document/chunk identifiers and metadata to every vector.
5. Test adapters with fakes and add optional live-service integration tests.

**Exit check:** chunks can be embedded and upserted; adapter failures are visible.

### Sprint 6 — Ingestion orchestration and API

1. Implement the ingestion service using extraction, chunking, embeddings, vector storage, and metadata persistence.
2. Define the upload request/response schemas and strategy enum.
3. Add `POST /api/v1/documents`.
4. Add `GET /api/v1/documents/{document_id}`.
5. Test success, unsupported files, extraction failure, and downstream failure behavior.

**Exit check:** API ingestion persists metadata and vectors and returns a traceable document ID.

### Sprint 7 — Retrieval and prompt construction

1. Define typed retrieval results with source metadata.
2. Implement vector similarity search with a configurable result limit.
3. Build a prompt/context composer that handles no matches and context limits.
4. Add focused tests for ranking/result mapping and prompt construction.

**Exit check:** a query retrieves relevant chunks and prompt assembly is explicit and testable.

### Sprint 8 — Redis conversation memory

1. Define the conversation-memory interface and history data model.
2. Implement Redis read/append behavior with conversation-ID isolation and TTL.
3. Bound history size and handle unavailable Redis explicitly.
4. Test multi-turn order, isolation, expiry/configuration, and Redis errors.

**Exit check:** separate conversation IDs cannot read or overwrite each other's history.

### Sprint 9 — Custom RAG chat endpoint

1. Define chat request/response schemas.
2. Define the LLM client protocol and selected provider adapter.
3. Implement the orchestration sequence: load history, retrieve, compose prompt, generate, append history.
4. Add `POST /api/v1/chat` and source references.
5. Test follow-up context, no retrieved documents, provider errors, and memory errors.

**Exit check:** multi-turn RAG works without `RetrievalQAChain`.

### Sprint 10 — Booking conversation flow

1. Define booking intent and extracted-field models.
2. Add LLM-assisted structured extraction behind a typed service.
3. Validate name, email, date, time, and configured timezone in application code.
4. Track missing fields and ask one clear follow-up at a time.
5. Require explicit confirmation before saving.
6. Persist confirmed bookings and test incomplete, invalid, corrected, duplicate-confirmation, and persistence-failure cases.

**Exit check:** only complete, validated, explicitly confirmed bookings are stored.

### Sprint 11 — Integration and operational readiness

1. Add Docker Compose for the chosen local dependencies, if confirmed.
2. Add startup validation for required settings and dependency connectivity.
3. Add structured, privacy-conscious logging and request correlation.
4. Add integration tests for end-to-end ingestion, retrieval, chat memory, and booking.
5. Verify health/error behavior when each dependency is unavailable.

**Exit check:** a reviewer can run the system locally and diagnose configuration failures.

### Sprint 12 — Documentation and submission polish

1. Write setup and environment-variable instructions.
2. Document endpoints with example requests and responses.
3. Document architecture, chunk strategies, booking confirmation, and timezone behavior.
4. Run formatting, lint, type checks, and the complete test suite.
5. Review the repository for secrets, prohibited dependencies, accidental UI, and incomplete TODOs.
6. Prepare a concise GitHub submission summary and verify the repository is ready to share.

**Exit check:** all definition-of-done items pass and the GitHub repository is submission-ready.
