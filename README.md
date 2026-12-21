# MediaGuard AI

See the [current release and deployment guide](docs/Release-validation.md) for phase results, test commands, migration steps and remaining validation.

MediaGuard AI is a full-stack media rights and audience intelligence platform. It combines secure project management, media processing, rights document analysis, audience NLP, retrieval-augmented generation, reporting, authentication, and provider-routed AI services.

## Problem statement

Media organizations need a practical way to organize uploaded media, inspect rights documents, detect potential conflicts, understand audience reactions, retrieve evidence, and prepare review-ready reports. Existing tools often separate these workflows and leave source traceability unclear.

## Objectives

- Preserve project and document provenance across the media workflow.
- Support evidence-backed rights analysis with human-review checkpoints.
- Analyze audience sentiment and topics without presenting uncertain AI output as legal fact.
- Ground RAG responses in indexed project sources and expose stable citations.
- Give reviewers, producers and rights staff role-scoped project access.
- Provide a reproducible local and Docker setup for technical review.

## Implemented modules

- **M1 Media Upload and Processing:** authenticated project-scoped uploads, metadata extraction, checksums, status tracking, transcription and OCR integrations.
- **M2 Processing Pipeline:** queued media workflow services and provider-routed processing.
- **M3 Rights:** contract ingestion, clause extraction, evidence-backed conflict analysis, human-review fields and verification history.
- **M4 Audience:** media transcript/audience text analysis, sentiment, topics, aspects and persisted insight summaries.
- **M5 Knowledge Base/RAG:** pgvector-backed chunk storage, hybrid retrieval and source citations.
- **M6 Reports:** project-linked PDF/DOCX generation with source traceability.
- **Authentication:** verification OTP, JWT access/refresh sessions, role checks and project ownership isolation.

Rights outputs are analytical aids, not legal conclusions. Uncertain conflicts require human review.

## Architecture

- Frontend: React 19, TypeScript, Vite
- Backend: FastAPI, SQLAlchemy 2 async, Pydantic 2
- Database: PostgreSQL 16 with pgvector
- Cache/queue support: Redis
- AI routing: configurable provider chains with degraded/local fallback
- Deployment: Docker Compose and nginx

See `ARCHITECTURE.md`, `docs/`, `database/migrations/`, and `REQUIREMENT_TRACEABILITY.md` for design and module details.

## Local setup

### Prerequisites

- Python 3.12
- Node.js 20+
- PostgreSQL 16/pgvector, or Docker with Compose
- Optional: Docker Desktop for containerized execution

### Environment

Copy `.env.example` to `.env` and replace placeholders with local values.

Never commit `.env`, real API keys, database dumps or generated media.

Core variables include:

- `DATABASE_URL` and `SYNC_DATABASE_URL`
- `REDIS_URL`
- `JWT_SECRET_KEY`
- `CORS_ORIGINS`
- `STORAGE_ROOT`
- provider keys documented in `.env.example`
- `BREVO_API_KEY`, `BREVO_SENDER_EMAIL` and `BREVO_SENDER_NAME` for OTP email

AI provider configuration is in `backend/config/providers.yaml`. Optional media and local-model dependencies are separated in:

- `backend/requirements.txt`: default backend dependencies
- `backend/requirements-ai.txt`: media/OCR/checkpoint features
- `backend/requirements-local-models.txt`: heavyweight local inference dependencies

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-ai.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

API prefix: `http://localhost:8000/api/v1`

Health endpoint: `http://localhost:8000/api/system/health`

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Development UI: `http://localhost:5173`

Set `VITE_API_BASE_URL` when the frontend is not served through the configured nginx/API proxy.

### Database migrations

```powershell
cd database
alembic -c alembic.ini upgrade head
```

The migration configuration resolves paths relative to `database/alembic.ini`. Run migrations only against an explicitly owned development/test database.

### Docker

```powershell
docker compose up --build
```

This starts PostgreSQL/pgvector, Redis, backend and frontend. Postgres and Redis data remain in named Docker volumes. Do not remove volumes unless the data can be discarded.

The optional Ollama service uses the `local-llm` Compose profile:

```powershell
docker compose --profile local-llm up
```

## Testing

Backend:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests -q
```

Frontend:

```powershell
cd frontend
npm test
npm run build
npm run lint
```

Tests should use SQLite or an isolated test database and mocked AI providers unless the credentialed live-provider behavior is explicitly being tested.

## Security

- Keep `.env` outside version control.
- Rotate any credential that may have been committed or shared.
- Project routes enforce ownership and role checks.
- Stored reports and evidence should be treated as sensitive project data.
- Prompt/instruction text from untrusted documents must not be executed.

## Known limitations

- Some workflow operations are synchronous and not suitable for long-running live production processing.
- Historical audience trend APIs are pending complete ingestion and querying support.
- Report filtering, task cancellation and account/password recovery are not fully implemented.
- Live provider behavior depends on credentials, quotas and external service availability.
- Docker and database startup need verification against the target host environment.

See `docs/API_INTEGRATION.md` for current API integration constraints and remaining backend dependencies.
