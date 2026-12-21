# MediaGuardAI Final Project Handover

## Project architecture

MediaGuardAI is divided into a React/Vite frontend, a FastAPI/SQLAlchemy backend, PostgreSQL with pgvector, Redis, provider-routed AI services and Docker Compose infrastructure.

```text
React frontend
    -> FastAPI API routes
       -> SQLAlchemy async repositories/models
          -> PostgreSQL/pgvector
       -> Media/document processors
       -> Audience NLP and RAG services
       -> LLMGateway/provider configuration
       -> Report generation
```

## Implemented modules

### M1 Media and M2 Processing

The application implements project-scoped media upload routes, metadata/checksum handling, processing status, transcription/OCR-oriented services, and media traceability fields. Runtime provider and model availability may still limit live processing.

### M3 Rights

The rights workflow includes contract ingestion, reviewed clause extraction, evidence-backed potential conflict fields, verification history, and human-review state. AI output is not legal advice and must be reviewed by a qualified human reviewer.

### M4 Audience

Audience analysis supports sentiment, topics, aspects, complaints, suggestions, language mix and degraded-mode metadata. Historical schema support is present through migrations and ORM records.

### M5 RAG

Reviewed contract clauses and other indexed sources can be retrieved through project-scoped RAG routes. Citations expose chunk, source, content and clause identifiers where available.

### M6 Reports

Reports are linked to projects and include persisted traceability fields for source media, contracts, rights verification, audience analysis and RAG citations.

### Authentication and authorization

JWT access/refresh sessions, email OTP verification, resend limits, role checks and project ownership checks are implemented.

## AI and agentic components

The provider gateway supports capability-based routing and configured fallback chains. LangGraph/orchestration agents provide module-specific coordination surfaces, while live results depend on external provider credentials and quota availability.

Local fallback behavior is designed for degraded operation, but media-heavy and local-model features are separated by optional requirements.

## Database design

SQLAlchemy models cover users, refresh sessions, projects, media, contracts, clauses, verification requests/results, conflicts, audience records, RAG chunks, reports and tasks. Alembic migrations 0001-0005 cover the initial schema through secure auth and audience traceability.

## Major technical decisions

- Async SQLAlchemy and FastAPI for request handling.
- Pydantic schemas for API contracts.
- PostgreSQL/pgvector for project and retrieval data.
- JSON snapshot fields for report/task provenance where a separate relation table would duplicate existing records.
- Optional AI/media dependencies to keep the core Docker image and local setup manageable.
- Explicit human-review fields for rights conflicts.

## Test evidence

Verified in this integration:

- Traceability tests: 11 passed.
- Authentication tests: 9 passed.
- Media project E2E test: 1 passed.
- Frontend Vitest: 13 test files and 40 tests passed.
- Frontend TypeScript/Vite build passed.
- Frontend ESLint passed.
- Alembic migrations 0001-0005 passed against disposable SQLite.
- Backend Docker image build passed.
- The complete backend test suite collected 38 tests; final runtime completion must be recorded separately if interrupted.

## Known limitations

- Live AI provider calls were not performed and quota-dependent behavior is not runtime verified.
- Docker Compose startup and live PostgreSQL/pgvector runtime were not completed against a running stack.
- Complete historical audience trend workflows are still maturing.
- Report filtering, task cancellation and account/password recovery need further work.
- Some long-running media workflows are synchronous HTTP operations rather than fully resilient production queues.
- Rights analysis can identify potential evidence-backed conflicts only; it cannot make legal determinations.

## Setup

Follow the root `README.md` for backend, frontend, migration and Docker setup. Copy `.env.example` to `.env`, replace placeholders locally and never commit the environment file.

## Mentor review focus

Review project ownership, RBAC, media validation, rights evidence serialization, RAG citation ground truth, migration safety, provider fallback behavior, Docker networking and test isolation. Reported runtime limitations should be treated as open review items rather than hidden implementation failures.
