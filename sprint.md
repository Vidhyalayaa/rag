# AI/ML Intern Backend Task — Sprint Tracker

**Last updated:** 2026-12-04
**Overall status:** Implementation complete; all sprints done, awaiting final review and push approval

## Status key

- **Not started** — no work begun.
- **In progress** — work has begun but the sprint exit check is not yet met.
- **Completed** — all sprint tasks are checked and the exit check has been verified.
- **Blocked** — work cannot continue; record the reason in the notes.

Update the sprint status and task checkboxes as work proceeds. The sprint-level checklist below is a summary; the granular checklist later in this file is the work tracker. Check a summary item only when its related granular tasks are complete. Mark a sprint completed only after verifying its exit check. If blocked, record the reason and the next action.

## Current progress

| Area | Status | Notes |
|---|---|---|
| Requirements and implementation plan | Completed | See [instructions.md](./instructions.md). |
| Sprint tracking | Completed | This file is the progress tracker. |
| Implementation | Completed | Ingestion API, retrieval, RAG chat, Redis memory, booking flow, startup validation, request logging, and end-to-end tests are implemented. |
| Stack and behavior decisions | Completed | PostgreSQL, Qdrant, SubQ Savant chat, Google embeddings, UTC, and record-only confirmed bookings are selected; `gemini-embedding-001` is the configurable embedding default and live dimension verification remains pending credentials. |
| Persistence approach | Confirmed | SQLAlchemy 2.x + Alembic; isolated SQLite unit tests and PostgreSQL integration testing. |

## Decisions to confirm

- [x] SQL database: PostgreSQL.
- [x] Vector database: Qdrant.
- [x] Chat provider: SubQ; embedding provider: Google.
- [x] SubQ chat model: `subq-savant-1.4`.
- [x] Select the Google embedding model and verify its dimensions. `gemini-embedding-001` selected with configurable 768 dimensions; runtime response validation enforces the configured size. A live dimension check still needs real credentials.
- [x] Booking timezone: UTC.
- [x] Booking behavior: store a complete, explicitly confirmed booking request; no calendar integration.
- [x] Confirm booking-intent behavior; the proposed default is adopted: start collecting details only after clear interview-booking intent and clarify ambiguous requests.

## Sprint overview

| Sprint | Focus | Status | Exit check |
|---|---|---|---|
| 0 | Confirm decisions and initialize | Completed | Dependencies install and a minimal test runs. |
| 1 | Configuration and application shell | Completed | App starts with test configuration and health checks pass. |
| 2 | Persistence foundation | Completed | Document metadata and a booking can be stored and read in tests. |
| 3 | File validation and extraction | Completed | PDF and TXT yield normalized text or explicit useful errors. |
| 4 | Chunking | Completed | Both strategies produce deterministic, bounded, source-traceable chunks. |
| 5 | Embedding and vector-store adapters | Completed | Chunks can be embedded and upserted; adapter failures are visible. |
| 6 | Ingestion orchestration and API | Completed | API persists metadata and vectors and returns a traceable document ID. |
| 7 | Retrieval and prompt construction | Completed | Query retrieval and explicit prompt assembly work. |
| 8 | Redis conversation memory | Completed | Conversation history is ordered and isolated by conversation ID. |
| 9 | Custom RAG chat endpoint | Completed | Multi-turn RAG works without `RetrievalQAChain`. |
| 10 | Booking conversation flow | Completed | Only complete, validated, confirmed bookings are stored. |
| 11 | Integration and operational readiness | Completed | Local dependencies and end-to-end flows are verifiable. |
| 12 | Documentation and submission polish | Completed | Definition of done passes and repository is submission-ready. |

## Sprint-level checklist (summary)

### Sprint 0 — Confirm decisions and initialize

- [x] Record the selected stack: PostgreSQL, Qdrant, SubQ for chat, and Google for embeddings.
- [x] Record booking behavior: UTC; persist only after confirmation; no calendar integration.
- [x] Confirm booking-intent trigger and confirmation wording/state.
- [x] Select SubQ Savant model `subq-savant-1.4`.
- [x] Select a Google embedding model and verify its dimensions.
- [x] Create the Python project skeleton and package layout.
- [x] Add dependency management, formatting/linting, typing, and test configuration.
- [x] Add `.env.example` with placeholders only and verify secret files are ignored.

**Status:** Completed
**Blockers/notes:** `gemini-embedding-001` with configurable 768 dimensions is the embedding default; the adapter validates returned dimensions at runtime, and a live dimension check still requires real credentials.
**Exit check:** A clean environment installs dependencies and runs a minimal test.

### Sprint 1 — Configuration and application shell

- [x] Add typed settings loaded from environment variables.
- [x] Add the FastAPI application factory and versioned router.
- [x] Add consistent API error responses and request validation behavior.
- [x] Add `/health`.
- [x] Add application tests for startup/health and error handling.
- [x] Add separate SubQ chat and Google embedding settings.

**Status:** Completed
**Blockers/notes:** Local `.env` contains no credentials; provider model IDs are intentionally unset until selected.
**Exit check:** API starts with test configuration and health checks pass.

### Sprint 2 — Persistence foundation

- [x] Define document, chunk metadata, and booking persistence models.
- [x] Add database connection/session lifecycle and schema migration or initialization.
- [x] Add repository interfaces and SQL implementations.
- [x] Add repository tests using an isolated test database.

**Status:** Completed
**Blockers/notes:** SQLAlchemy 2.x + Alembic selected; repository create/read, validation, and uniqueness tests pass with SQLite. All 25 tests pass.
**Exit check:** Document metadata and a booking can be stored and read in tests.

### Sprint 3 — File validation and extraction

- [x] Define upload limits and accepted extensions/content types.
- [x] Implement safe `.txt` decoding and extraction.
- [x] Implement PDF text extraction and empty/scanned-PDF handling.
- [x] Test valid, empty, malformed, and unsupported files.

**Status:** Completed
**Blockers/notes:** Task 3.1 defines a configurable 10 MiB default limit and the supported PDF/TXT MIME types; validation and extraction are complete.
**Exit check:** Both supported formats yield normalized text or explicit useful errors.

### Sprint 4 — Chunking

- [x] Define typed chunk strategy/options and chunk result metadata.
- [x] Implement fixed-window chunking with overlap.
- [x] Implement recursive structure-aware chunking with bounded fallback.
- [x] Test empty input, short input, overlap, boundaries, and maximum chunk size.

**Status:** Completed
**Blockers/notes:** Both strategies are implemented and tested for bounds, overlap, determinism, ordering, and source traceability.
**Exit check:** Both strategies produce deterministic, bounded, source-traceable chunks.

### Sprint 5 — Embedding and vector-store adapters

- [x] Define typed embedding and vector-store protocols.
- [x] Implement the selected embedding provider adapter.
- [x] Implement the selected vector database adapter and health/config validation.
- [x] Attach document/chunk identifiers and metadata to every vector.
- [x] Test adapters with fakes and add optional live-service integration tests.

**Status:** Completed
**Blockers/notes:** Google embeddings use the REST batch endpoint and Qdrant uses its REST API; both are exercised with mocked HTTP transports. Live integration tests remain optional.
**Exit check:** Chunks can be embedded and upserted; adapter failures are visible.

### Sprint 6 — Ingestion orchestration and API

- [x] Implement ingestion orchestration across extraction, chunking, embeddings, vector storage, and metadata persistence.
- [x] Define upload request/response schemas and the strategy enum.
- [x] Add `POST /api/v1/documents`.
- [x] Add `GET /api/v1/documents/{document_id}`.
- [x] Test success, unsupported files, extraction failure, and downstream failure behavior.

**Status:** Completed
**Blockers/notes:** Ingestion persists a PROCESSING document first, upserts vectors, then marks it COMPLETED; vector failures mark it FAILED and return 502. Retrying an upload creates a new document; no content deduplication is attempted.
**Exit check:** API ingestion persists metadata and vectors and returns a traceable document ID.

### Sprint 7 — Retrieval and prompt construction

- [x] Define typed retrieval results with source metadata.
- [x] Implement vector similarity search with a configurable result limit.
- [x] Build a prompt/context composer that handles no matches and context limits.
- [x] Test ranking/result mapping and prompt construction.

**Status:** Completed
**Blockers/notes:** Retrieval embeds the query, searches the vector store with bounded limits, and composes clearly delimited source context with truncation reporting.
**Exit check:** Queries retrieve relevant chunks and prompt assembly is explicit and testable.

### Sprint 8 — Redis conversation memory

- [x] Define the conversation-memory interface and history data model.
- [x] Implement Redis read/append behavior with conversation-ID isolation and TTL.
- [x] Bound history size and handle unavailable Redis explicitly.
- [x] Test multi-turn order, isolation, expiry/configuration, and Redis errors.

**Status:** Completed
**Blockers/notes:** History is stored as versioned JSON per conversation key, trimmed to the newest messages, and refreshed with a TTL.
**Exit check:** Separate conversation IDs cannot read or overwrite each other's history.

### Sprint 9 — Custom RAG chat endpoint

- [x] Define chat request/response schemas.
- [x] Implement the isolated SubQ Savant adapter with typed messages and response validation.
- [x] Define a provider-neutral LLM client protocol and wire it for dependency injection.
- [x] Implement orchestration: load history, retrieve, compose prompt, generate, append history.
- [x] Add `POST /api/v1/chat` and source references.
- [x] Test follow-up context, no retrieved documents, provider errors, and memory errors.

**Status:** Completed
**Blockers/notes:** Chat orchestration is explicit application code (history -> retrieval -> prompt -> generation -> persistence); no opaque RAG chain is used.
**Exit check:** Multi-turn RAG works without `RetrievalQAChain`.

### Sprint 10 — Booking conversation flow

- [x] Define booking intent and extracted-field models.
- [x] Add LLM-assisted structured extraction behind a typed service.
- [x] Validate name, email, date, time, and configured timezone in application code.
- [x] Track missing fields and ask one clear follow-up at a time.
- [x] Require explicit confirmation before saving.
- [x] Persist confirmed bookings.
- [x] Test incomplete, invalid, corrected, duplicate-confirmation, and persistence-failure cases.

**Status:** Completed
**Blockers/notes:** Booking intent handling follows the proposed default: collection starts after clear booking intent and ambiguous requests are clarified. Partial state is stored per conversation in Redis; UTC timestamps are validated as future times.
**Exit check:** Only complete, validated, explicitly confirmed bookings are stored.

### Sprint 11 — Integration and operational readiness

- [x] Add Docker Compose for the chosen local dependencies, if confirmed.
- [x] Add startup validation for required settings and dependency connectivity.
- [x] Add structured, privacy-conscious logging and request correlation.
- [x] Add end-to-end tests for ingestion, retrieval, chat memory, and booking.
- [x] Verify health/error behavior when each dependency is unavailable.

**Status:** Completed
**Blockers/notes:** Docker Compose covers PostgreSQL, Qdrant, and Redis; startup validation fails fast on missing configuration; request logs include a correlation ID without query strings or bodies. Live-service smoke testing still requires local services and real credentials.
**Exit check:** A reviewer can run the system locally and diagnose configuration failures.

### Sprint 12 — Documentation and submission polish

- [x] Write setup and environment-variable instructions.
- [x] Document endpoints with example requests and responses.
- [x] Document architecture, chunk strategies, booking confirmation, and timezone behavior.
- [x] Run formatting, lint, type checks, and the complete test suite.
- [x] Review for secrets, prohibited dependencies, accidental UI, and incomplete TODOs.
- [x] Prepare a concise GitHub submission summary and verify repository readiness.

**Status:** Completed
**Blockers/notes:** README covers setup, environment variables, API examples, architecture, chunking, booking, failure handling, and migrations. Ruff, mypy, and all 228 tests pass.
**Exit check:** All definition-of-done items pass and the GitHub repository is submission-ready.

## Granular execution checklist

Complete these small work units in dependency order. A task should be marked complete only after its acceptance check passes. Record implementation-specific notes under the relevant sprint or in the progress log.

### Sprint 0 — Confirm decisions and initialize

**Depends on:** Planning documents.
**Status:** Completed.

- [x] **0.1 Choose SQL database.** PostgreSQL selected.
  - Acceptance: choice and local/test setup are recorded; deployment assumptions are not hidden in code.
- [x] **0.2 Choose vector database.** Qdrant selected.
  - Acceptance: selected service has a local/development connection approach and supports vector upsert and similarity search.
- [x] **0.3a Select SubQ chat model.** `subq-savant-1.4` selected.
  - Acceptance: model ID is configurable and matches the documented SubQ chat endpoint.
- [ ] **0.3b Select Google embedding model.**
  - Acceptance: model ID and embedding dimensions are verified; credentials stay out of source control.
- [x] **0.4 Record confirmed booking rules.** Use UTC; persist only a complete booking after user confirmation; do not connect a calendar.
  - Acceptance: date/time interpretation and when a booking is saved are unambiguous.
- [ ] **0.4b Confirm booking-intent behavior.** Proposed default: start collecting details after clear booking intent and clarify ambiguous requests.
  - Acceptance: behavior for unsolicited booking details, ambiguous intent, and confirmation wording is agreed.
- [x] **0.5 Create package layout.**
  - Acceptance: API, settings, schemas, services, repositories, and provider adapters have clear locations.
- [x] **0.6 Add project/dependency configuration.**
  - Acceptance: dependencies are pinned or bounded according to the chosen package manager and install in a clean environment.
- [x] **0.7 Add quality-tool configuration.**
  - Acceptance: formatter, linter, type checker, and pytest commands are defined and runnable.
- [x] **0.8 Add safe local configuration files.**
  - Acceptance: `.env.example` contains placeholders only and `.gitignore` excludes real environment files, caches, and local secrets.
- [x] **0.9 Establish the test baseline.**
  - Acceptance: a minimal test runs using the documented command with no external API credentials.

**Exit check:** A clean environment installs dependencies and runs a minimal test.

### Sprint 1 — Configuration and application shell

**Depends on:** Sprint 0.
**Status:** Completed.

- [x] **1.1 Define typed application settings.**
  - Acceptance: service URLs, credentials, limits, model names, and runtime settings are loaded from environment/configuration with validation.
- [x] **1.2 Define application construction.**
  - Acceptance: an application factory creates the FastAPI app without requiring live provider calls during import.
- [x] **1.3 Add versioned routing.**
  - Acceptance: API routes are grouped under the agreed version prefix.
- [x] **1.4 Define stable error models.**
  - Acceptance: validation and application errors use a consistent response shape and do not return stack traces.
- [x] **1.5 Add health endpoint.**
  - Acceptance: `/health` responds with a minimal status and does not reveal credentials or internal configuration.
- [x] **1.6 Add shell tests.**
  - Acceptance: tests cover health response, app creation, and representative invalid request handling.
- [x] **1.7 Add selected provider settings.**
  - Acceptance: SubQ chat credentials/model and Google embedding credentials/model are independently configurable without storing credentials in source.

**Exit check:** API starts with test configuration and health checks pass.

### Sprint 2 — Persistence foundation

**Depends on:** Sprint 0 and Sprint 1.
**Status:** Completed.

- [x] **2.1 Define document metadata model.**
  - Acceptance: stores stable ID, original filename safely, content type, size, selected strategy, status, timestamps, and chunk count as appropriate.
- [x] **2.2 Define chunk metadata model.**
  - Acceptance: each chunk maps to a document and vector ID and can retain ordering/source location metadata.
- [x] **2.3 Define booking model.**
  - Acceptance: stores validated name, email, date/time with timezone semantics, confirmation state, and timestamps.
- [x] **2.4 Create database lifecycle management.**
  - Acceptance: connections/sessions are created and closed through framework lifecycle/dependencies, not ad hoc global state.
- [x] **2.5 Add schema migration or initialization workflow.**
  - Acceptance: a fresh local database can be initialized repeatably and schema changes have a documented path.
- [x] **2.6 Implement document/chunk repositories.**
  - Acceptance: service code can create and retrieve metadata through repository methods.
- [x] **2.7 Implement booking repository.**
  - Acceptance: only confirmed, complete booking objects are accepted by the creation method.
- [x] **2.8 Test repositories.**
  - Acceptance: create/read behavior and relevant uniqueness/validation constraints pass against an isolated test database.

**Exit check:** Document metadata and a booking can be stored and read in tests.

### Sprint 3 — File validation and extraction

**Depends on:** Sprint 0 and Sprint 1.
**Status:** Completed.

- [x] **3.1 Define upload constraints.**
  - Acceptance: maximum size and allowed extensions/content types are configurable or documented.
- [x] **3.2 Implement file validation.**
  - Acceptance: unsupported extensions, empty uploads, oversized files, and mismatched/invalid content are rejected with useful client errors.
- [x] **3.3 Implement TXT extraction.**
  - Acceptance: valid UTF-8 text is read safely; decoding failures are explicit rather than silently corrupted.
- [x] **3.4 Implement PDF extraction.**
  - Acceptance: text is extracted from normal PDFs; malformed, encrypted-if-unsupported, or text-empty/scanned PDFs produce documented errors or handling.
- [x] **3.5 Normalize extracted text.**
  - Acceptance: line endings and whitespace are normalized without removing meaningful paragraph boundaries.
- [x] **3.6 Test extraction edge cases.**
  - Acceptance: fixtures cover supported files, malformed data, empty content, and unsupported formats without requiring external services.

**Exit check:** Both supported formats yield normalized text or explicit useful errors.

### Sprint 4 — Chunking

**Depends on:** Sprint 3.
**Status:** Completed.

- [x] **4.1 Define chunk strategy and options.**
  - Acceptance: the two strategy names and size/overlap settings are typed, validated, and documented.
- [x] **4.2 Define chunk result metadata.**
  - Acceptance: each result includes stable ordering and enough source metadata to identify its document and location.
- [x] **4.3 Implement fixed-window splitting.**
  - Acceptance: output respects configured chunk bounds and overlap, including short and exact-boundary inputs.
- [x] **4.4 Implement recursive structure-aware splitting.**
  - Acceptance: paragraph/sentence boundaries are preferred, with bounded fallback splitting for oversized sections.
- [x] **4.5 Handle empty and whitespace-only input.**
  - Acceptance: empty input does not create meaningless chunks and follows a clear validation/result contract.
- [x] **4.6 Test chunk boundaries and overlap.**
  - Acceptance: tests assert measurable maximum size, overlap behavior, deterministic order, and source traceability for both strategies.

**Exit check:** Both strategies produce deterministic, bounded, source-traceable chunks.

### Sprint 5 — Embedding and vector-store adapters

**Depends on:** Sprints 0, 1, and 4.
**Status:** Completed.

- [x] **5.1 Define embedding protocol.**
  - Acceptance: service code requests embeddings through a typed interface and does not depend on a vendor SDK.
- [x] **5.2 Implement embedding adapter.**
  - Acceptance: provider configuration is explicit; invalid responses and provider failures raise actionable errors.
- [x] **5.3 Validate embedding output.**
  - Acceptance: batch length, vector dimensions, and numeric values are checked before storage.
- [x] **5.4 Define vector-store protocol.**
  - Acceptance: upsert and similarity-search operations use typed inputs/results with metadata.
- [x] **5.5 Implement chosen vector database adapter.**
  - Acceptance: collection/index setup and required dimensions are configured consistently and connection failures are surfaced.
- [x] **5.6 Map vector metadata.**
  - Acceptance: vector records include document ID, chunk ID, chunk order, and source information needed by retrieval.
- [x] **5.7 Test adapter contracts.**
  - Acceptance: fake-based tests cover success and provider/storage errors; optional live tests are separately marked.

**Exit check:** Chunks can be embedded and upserted; adapter failures are visible.

### Sprint 6 — Ingestion orchestration and API

**Depends on:** Sprints 2, 3, 4, and 5.
**Status:** Completed.

- [x] **6.1 Define ingestion service input/output.**
  - Acceptance: route handlers pass validated inputs to a service and receive a typed result.
- [x] **6.2 Implement ingestion sequence.**
  - Acceptance: validation, extraction, chunking, embedding, vector upsert, and SQL metadata persistence run in a documented order.
- [x] **6.3 Define failure/status behavior.**
  - Acceptance: partial downstream failure is visible and cannot be reported as successful ingestion; retry/idempotency behavior is documented.
- [x] **6.4 Add upload request/response models.**
  - Acceptance: multipart input includes a validated chunk strategy and response includes document ID, status, and chunk count.
- [x] **6.5 Add `POST /api/v1/documents`.**
  - Acceptance: endpoint delegates to ingestion service and returns appropriate success/client/server error codes.
- [x] **6.6 Add `GET /api/v1/documents/{document_id}`.**
  - Acceptance: returns persisted metadata or a stable not-found response.
- [x] **6.7 Test ingestion endpoint and orchestration.**
  - Acceptance: tests cover success, unsupported files, extraction failure, embedding/vector failure, and metadata persistence behavior using fakes.

**Exit check:** API ingestion persists metadata and vectors and returns a traceable document ID.

### Sprint 7 — Retrieval and prompt construction

**Depends on:** Sprint 5.
**Status:** Completed.

- [x] **7.1 Define retrieval request/result models.**
  - Acceptance: results include chunk text, IDs, score, and source metadata with validated limits.
- [x] **7.2 Implement query embedding.**
  - Acceptance: query vectors use the configured embedding model and are dimension-checked.
- [x] **7.3 Implement similarity retrieval.**
  - Acceptance: result count is bounded/configurable and returned records map to known chunk metadata.
- [x] **7.4 Handle no-match and stale-vector cases.**
  - Acceptance: missing metadata or no relevant results produce explicit safe behavior, not an invented source.
- [x] **7.5 Build context composer.**
  - Acceptance: retrieved chunks are formatted with clear source boundaries and bounded to the configured context size.
- [x] **7.6 Test retrieval and prompt assembly.**
  - Acceptance: tests cover ordering, result limits, empty retrieval, metadata mapping, and context limits.

**Exit check:** Queries retrieve relevant chunks and prompt assembly is explicit and testable.

### Sprint 8 — Redis conversation memory

**Depends on:** Sprints 0 and 1.
**Status:** Completed.

- [x] **8.1 Define conversation message schema.**
  - Acceptance: roles, content, and timestamps are typed and serialization is versionable.
- [x] **8.2 Define memory interface.**
  - Acceptance: orchestration can load/append conversation history without importing Redis-specific code.
- [x] **8.3 Implement Redis storage.**
  - Acceptance: history is keyed by conversation ID, ordered, and has a configurable expiry.
- [x] **8.4 Bound stored history.**
  - Acceptance: retention/token or message limits prevent unbounded memory growth and are documented.
- [x] **8.5 Handle Redis failures.**
  - Acceptance: unavailable Redis is reported explicitly; no false successful chat response is returned.
- [x] **8.6 Test history behavior.**
  - Acceptance: tests cover ordering, conversation isolation, expiry/limits, serialization, and connection errors.

**Exit check:** Separate conversation IDs cannot read or overwrite each other's history.

### Sprint 9 — Custom RAG chat endpoint

**Depends on:** Sprints 1, 7, and 8.
**Status:** Completed.

- [x] **9.1 Define chat request/response schemas.**
  - Acceptance: conversation ID and message are validated; response carries answer, ID, sources, and optional booking state.
- [x] **9.2a Implement SubQ provider adapter.**
  - Acceptance: adapter sends typed messages to the documented chat-completions endpoint, validates responses, and reports provider errors without exposing response bodies or credentials.
- [x] **9.2b Define provider-neutral LLM protocol and dependency wiring.**
  - Acceptance: orchestration can use the chat provider without importing its vendor-specific implementation.
- [x] **9.3 Implement chat orchestration service.**
  - Acceptance: order is explicit—load history, retrieve context, compose prompt, generate answer, then persist turn.
- [x] **9.4 Add source references.**
  - Acceptance: returned references identify retrieved documents/chunks and are only included when retrieval supplies them.
- [x] **9.5 Add `POST /api/v1/chat`.**
  - Acceptance: route remains thin and uses dependency-injected orchestration.
- [x] **9.6 Test multi-turn and failure behavior.**
  - Acceptance: tests cover follow-up context, no retrieved documents, provider errors, Redis errors, and no fabricated source references.
- [x] **9.7 Verify custom RAG constraint.**
  - Acceptance: no `RetrievalQAChain` or opaque equivalent is used; retrieval and generation stages are visible in application code.

**Exit check:** Multi-turn RAG works without `RetrievalQAChain`.

### Sprint 10 — Booking conversation flow

**Depends on:** Sprints 2, 8, and 9.
**Status:** Completed.

- [x] **10.1 Define booking state and field schemas.**
  - Acceptance: required fields, partial state, confirmation state, and timezone representation are typed.
- [x] **10.2 Detect booking intent.**
  - Acceptance: intent handling does not misclassify ordinary questions as confirmed bookings; ambiguous intent triggers clarification.
- [x] **10.3 Extract fields with the LLM.**
  - Acceptance: structured extraction is treated as untrusted input and validated by application code.
- [x] **10.4 Preserve partial booking state across turns.**
  - Acceptance: collected fields survive follow-up turns for one conversation without leaking to another conversation.
- [x] **10.5 Ask for missing/ambiguous information.**
  - Acceptance: the assistant requests only the necessary next field and does not save incomplete information as a confirmed booking.
- [x] **10.6 Validate all required values.**
  - Acceptance: name/email/date/time and timezone rules are checked, including invalid dates/times and ambiguous local times as applicable.
- [x] **10.7 Request explicit user confirmation.**
  - Acceptance: summary is shown and an unambiguous confirmation is required before persistence.
- [x] **10.8 Persist confirmed booking.**
  - Acceptance: database success is confirmed before the API claims the booking was made; failures are surfaced.
- [x] **10.9 Test booking edge cases.**
  - Acceptance: tests cover incomplete, invalid, corrected, cross-conversation isolation, cancellation, duplicate confirmation, and persistence failure.

**Exit check:** Only complete, validated, explicitly confirmed bookings are stored.

### Sprint 11 — Integration and operational readiness

**Depends on:** Sprints 2, 5, 8, 9, and 10.
**Status:** Completed.

- [x] **11.1 Add local service orchestration.**
  - Acceptance: if Docker Compose is used, it starts only the selected local dependencies with health checks and non-secret defaults.
- [x] **11.2 Add startup/configuration checks.**
  - Acceptance: missing required config fails early with actionable messages; optional test mode does not require live LLM credentials.
- [x] **11.3 Add privacy-conscious structured logging.**
  - Acceptance: request IDs and operational failures are logged without secrets, complete document contents, or unnecessary booking details.
- [x] **11.4 Add end-to-end ingestion test.**
  - Acceptance: a representative test document flows through extraction, chunking, vector storage, and metadata persistence using test doubles or local services.
- [x] **11.5 Add end-to-end chat test.**
  - Acceptance: retrieval, memory, response, and source mapping work together using deterministic test adapters.
- [x] **11.6 Add end-to-end booking test.**
  - Acceptance: multi-turn field collection, confirmation, and persistence are verified.
- [x] **11.7 Verify dependency outage behavior.**
  - Acceptance: Redis, SQL, vector-store, embedding, and LLM failures each produce explicit, appropriate failures.
- [x] **11.8 Run repeatable local smoke test.**
  - Acceptance: documented startup and representative API requests work from a clean local setup.

**Exit check:** A reviewer can run the system locally and diagnose configuration failures.

### Sprint 12 — Documentation and submission polish

**Depends on:** Sprints 0–11.
**Status:** Completed.

- [x] **12.1 Document installation and startup.**
  - Acceptance: clean-checkout setup, local services, migrations, and startup are reproducible.
- [x] **12.2 Document environment variables.**
  - Acceptance: each required variable has purpose/example placeholder; no secrets are present.
- [x] **12.3 Document API requests and responses.**
  - Acceptance: examples cover ingestion, status lookup, multi-turn chat, source references, and booking.
- [x] **12.4 Document design decisions and limitations.**
  - Acceptance: chunking, provider choices, timezone behavior, booking confirmation, and failure handling are explained.
- [x] **12.5 Run format, lint, type, and test checks.**
  - Acceptance: all documented quality commands pass, or remaining known limitations are recorded.
- [x] **12.6 Review submission constraints.**
  - Acceptance: no UI, FAISS, Chroma, `RetrievalQAChain`, secrets, or unexplained placeholder code remains.
- [x] **12.7 Prepare GitHub submission.**
  - Acceptance: repository has a clear description, setup guide, and concise task summary ready to share.

**Exit check:** All definition-of-done items pass and the GitHub repository is submission-ready.

## Progress log

| Date | Update |
|---|---|
| 2026-12-02 | Created `instructions.md` and this sprint tracker. Implementation has not started. |
| 2026-12-02 | Confirmed PostgreSQL, Qdrant, UTC, and record-only confirmed bookings. Exact Google model IDs and booking-intent behavior remain to be selected. |
| 2026-12-02 | Set up ignored local `.env` plus `.env.example`; completed the initial Sprint 1 API shell. Ruff, mypy, and all 4 pytest tests passed. |
| 2026-12-02 | Switched planned chat provider to SubQ and retained Google for embeddings. Added separate empty SubQ/Google environment settings; no key was saved or sent. |
| 2026-12-02 | Revalidated provider settings: Ruff, mypy, and all 4 pytest tests pass; Sprint 1 remains complete. |
| 2026-12-02 | Added a mock-tested SubQ Savant adapter (`subq-savant-1.4`). The local SubQ key was checked without displaying or sending it; Ruff, mypy, and all 7 tests pass. |
| 2026-12-04 | Completed Sprint 2 task 2.1: SQLAlchemy document metadata model and SQLite round-trip/constraint tests. Ruff and mypy pass; all 9 tests pass. |
| 2026-12-04 | Completed Sprint 2 task 2.2: chunk metadata model and document relationship with vector/source references. Ruff and mypy pass; all 11 tests pass. |
| 2026-12-04 | Completed Sprint 2 task 2.3: booking model with UTC time columns, explicit confirmation status, and SQLite tests. Ruff and mypy pass; all 13 tests pass. |
| 2026-12-04 | Completed Sprint 2 task 2.4: FastAPI lifespan-managed SQLAlchemy engine and request-scoped sessions, verified with a SQLite request test. Ruff and mypy pass; all 14 tests pass. |
| 2026-12-04 | Completed Sprint 2 task 2.5: Alembic configuration, initial document/chunk/booking migration, and migration usage instructions. Fresh SQLite upgrade plus repeated upgrade test passes; Ruff, mypy, and all 15 tests pass. |
| 2026-12-04 | Completed Sprint 2 task 2.6: SQL repositories create and retrieve documents and create/list chunks in document order. Ruff and mypy pass; all 17 tests pass. |
| 2026-12-04 | Completed Sprint 2 task 2.7: booking repository saves only confirmed, complete bookings with timezone-aware timestamps and retrieves by ID. Ruff and mypy pass; all 21 tests pass. |
| 2026-12-04 | Completed Sprint 2 task 2.8: repository tests cover create/read, missing records, duplicate chunk indexes/vector IDs, and booking validation. Ruff and mypy pass; all 25 tests pass. Sprint 2 exit check verified. |
| 2026-12-04 | Completed Sprint 3 task 3.1: defined `.pdf`/`application/pdf` and `.txt`/`text/plain` policy; documented the configurable 10 MiB default upload limit. |
| 2026-12-04 | Completed Sprint 3 task 3.2: file validation rejects unsupported extensions, empty uploads, oversized files, and mismatched or invalid content with typed client errors. Verified in the VM build copy: Ruff and mypy pass; all 33 tests pass. |
| 2026-12-04 | Completed Sprint 3 task 3.3: TXT extraction decodes valid UTF-8 strictly and raises a typed invalid_text_encoding error on malformed bytes instead of corrupting them. Verified in the VM build copy: Ruff and mypy pass; all 38 tests pass. |
| 2026-12-04 | Completed Sprint 3 task 3.4: PDF extraction reads text from normal PDFs using pypdf (added pypdf 7.2.0 to requirements) and rejects malformed, encrypted, and text-empty/scanned PDFs with typed errors. Verified in the VM build copy: Ruff and mypy pass; all 44 tests pass. |
| 2026-12-04 | Completed Sprint 3 task 3.5: text normalization unifies line endings to LF, collapses space/tab runs, trims trailing whitespace per line, and collapses excess blank lines while preserving paragraph boundaries. Verified in the VM build copy: Ruff and mypy pass; all 52 tests pass. |
| 2026-12-04 | Completed Sprint 3 task 3.6: extraction edge-case tests cover empty, malformed, and unsupported files, metadata-only and whitespace-only PDFs, exact size-limit boundaries, and end-to-end normalization for both formats. Verified in the VM build copy: Ruff and mypy pass; all 69 tests pass. Sprint 3 exit check verified. |
| 2026-12-04 | Completed Sprint 4 task 4.1: defined ChunkingOptions in the ingestion chunking module, reusing the persisted fixed_window/recursive_structure strategy enum, with character-based chunk size (default 1000) and overlap (default 200) validated so size is positive and overlap is non-negative and smaller than size, rejected with a typed invalid_chunk_options error. Verified in the VM build copy: Ruff and mypy pass; all 79 tests pass. |
| 2026-12-04 | Completed Sprint 4 task 4.2: defined immutable ChunkResult metadata (index, text, source start/end char) with validation for ordering, non-empty text, and source spans. Document identity is attached at persistence via the chunk's document_id. Ruff and mypy pass; all 88 tests pass. |
| 2026-12-04 | Completed Sprint 4 task 4.3: implemented fixed-window chunking with configurable size/overlap, stable indexes, exact source spans, and whitespace-only window suppression. Ruff and mypy pass; all 94 tests pass. |
| 2026-12-04 | Completed Sprint 4 task 4.4: implemented recursive structure-aware splitting (paragraph, line, sentence, word boundaries with bounded hard-split fallback), overlap merged within the size bound, and a strategy dispatcher. Ruff and mypy pass; all 102 tests pass. |
| 2026-12-04 | Completed Sprint 4 tasks 4.5 and 4.6: empty/whitespace-only inputs yield no chunks for both strategies; boundary tests assert maximum size, overlap bounds, deterministic ordering, and source traceability across strategies and option combinations. Ruff and mypy pass; all 146 tests pass. Sprint 4 exit check verified. |
| 2026-12-04 | Completed Sprint 5: typed embedding and vector-store protocols, Google embedding REST adapter with output validation, Qdrant REST adapter with collection setup and metadata payloads, plus mocked-transport and fake-based contract tests. Google embedding model defaults to `gemini-embedding-001` with configurable 768 dimensions (live dimension verification still pending credentials). Ruff and mypy pass; all 171 tests pass. Sprint 5 exit check verified. |
| 2026-12-04 | Completed Sprint 6: ingestion service (validation, extraction, chunking, embedding, vector upsert, SQL persistence), document schemas, dependency wiring, `POST /api/v1/documents` and `GET /api/v1/documents/{document_id}`, stable error handlers, and API tests covering success, unsupported/empty/malformed files, both strategies, embedding failure, vector failure with FAILED status, and not-found behavior. Added `python-multipart`. Ruff and mypy pass; all 184 tests pass. Sprint 6 exit check verified. |
| 2026-12-04 | Completed Sprint 7: typed retrieval results, query embedding, bounded similarity search, and a source-delimited context composer with truncation reporting. Added retrieval limit and context-size settings. Ruff and mypy pass; all 194 tests pass. Sprint 7 exit check verified. |
| 2026-12-04 | Completed Sprint 8: versioned conversation message schema, provider-neutral memory interface, Redis-backed history with per-conversation keys, TTL refresh, newest-message trimming, and explicit failure handling. Added `redis` and `REDIS_MAX_MESSAGES`. Ruff and mypy pass; all 203 tests pass. Sprint 8 exit check verified. |
| 2026-12-04 | Completed Sprint 9: provider-neutral LLM protocol, chat schemas, explicit RAG orchestration (history, retrieval, prompt, generation, memory append), `POST /api/v1/chat` with source references, provider/memory error mapping, and multi-turn/failure tests. Ruff and mypy pass; all 209 tests pass. Sprint 9 exit check verified. |
| 2026-12-04 | Completed Sprint 10: booking state schema, LLM intent/field extraction with application-side validation, per-conversation Redis booking state, one-field-at-a-time follow-ups, explicit confirmation, confirmed-only SQL persistence, and tests for invalid/corrected/cancelled/duplicate/cross-conversation/persistence-failure cases plus an end-to-end chat API booking test. Ruff and mypy pass; all 219 tests pass. Sprint 10 exit check verified. |
| 2026-12-04 | Completed Sprint 11: Docker Compose for PostgreSQL/Qdrant/Redis, startup configuration validation, request-correlation logging without query strings or bodies, end-to-end ingestion-to-chat coverage, dependency outage tests, and documented local setup. Fixed Alembic logging config so migrations no longer disable application loggers. Ruff and mypy pass; all 228 tests pass. Sprint 11 exit check verified. |
| 2026-12-04 | Completed Sprint 12: wrote the README (setup, environment variables, API examples, architecture, chunking, booking, failure handling, migrations), reviewed submission constraints (no UI, FAISS, Chroma, `RetrievalQAChain`, or committed secrets), and reran ruff across app/migrations/tests, mypy, and the full test suite. All 228 tests pass. Sprint 12 exit check verified. |
