# MediaGuard AI — Master Development Plan

**Project:** MediaGuard AI — Intelligent Media Rights & Audience Insights Platform  
**Authoritative SRS:** [MediaGuard_AI_SRS_v1.1.docx](file:///D:/MediaGuard_AI/docs/MediaGuard_AI_SRS_v1.1.docx) (IEEE 830 / ISO/IEC/IEEE 29148, v1.1, 14 December 2026)  
**Cross-References:** [ARCHITECTURE.md](file:///D:/MediaGuard_AI/docs/ARCHITECTURE.md) | [REQUIREMENT_TRACEABILITY.md](file:///D:/MediaGuard_AI/docs/REQUIREMENT_TRACEABILITY.md) | [IMPLEMENTATION_STATUS.md](file:///D:/MediaGuard_AI/docs/IMPLEMENTATION_STATUS.md) | [DECISION_LOG.md](file:///D:/MediaGuard_AI/docs/DECISION_LOG.md) | [RISK_REGISTER.md](file:///D:/MediaGuard_AI/docs/RISK_REGISTER.md) | [CHANGELOG.md](file:///D:/MediaGuard_AI/docs/CHANGELOG.md)  
**Workspace Root:** `D:\MediaGuard_AI`  
**Current Phase:** Phase 0 — Requirement Analysis and Architecture *(Mandatory Stop — Awaiting Human Approval)*

---

## 1. Executive Summary & Core Constraints

MediaGuard AI integrates two end-to-end media intelligence workflows into one unified platform powered by LangGraph paired agents, a centralized Provider Router (`LLMGateway`), and a single PostgreSQL + `pgvector` data store:

1. **Pre-Publication Rights Clearance (Modules 1, 2, 3):** Accept video, audio, image, and public URLs; extract technical metadata, timestamped transcripts, sampled frames, scenes, OCR text, and asset inventories; compare media against user-supplied reference assets (similarity indicators only); extract structured `ClauseRecord` entries with exact source page/span; and cross-verify media assets against clauses and intended use to raise human-reviewable `VerificationFlag` items.
2. **Post-Publication Audience Intelligence & Reporting (Modules 4, 5, 6):** Collect and normalize multilingual audience comments (English, Telugu, Hindi minimum, including mixed-language text) from YouTube Data API v3 or uploaded CSV/JSON files; run hybrid local XLM-R sentiment + LLM aggregation; persist all evidence into a `pgvector` knowledge base using a single pinned embedding model (`BAAI/bge-m3`); answer RAG questions with validated citations; and generate PDF/DOCX reports with full provider/model audit appendices.

### Non-Negotiable Principles (from SRS v1.1 & Master Directive)
- **Decision Support Only (`FR-G-12`, `FR-M3-14`, `FR-M6-06`):** Never issue legal judgments, legal advice, or automatic publish/block decisions. `"Clear based on available records"` must never be presented as a legal guarantee. Similarity scores (`FR-M2-09`) are review indicators only, never proof of ownership or infringement.
- **Six Approved Modules Intact (`Section 3.2`, `OI-1`):** Preserve all six approved modules without renaming, merging, removing, or simplifying them.
- **Provider Router Isolation (`FR-G-01`..`FR-G-14`):** Zero direct vendor API calls from any module. All model and external API calls route through `LLMGateway` with config-driven failover chains, retry/backoff, circuit breakers, usage/quota tracking, and offline degraded mode (`NFR-R-01`).
- **Configurable Confidentiality Guardrail (`FR-G-13`, `NFR-S-02`):** Provider eligibility for confidential content (`allows_confidential`) must be **configurable per provider and tier in `providers.yaml`**, not permanently hardcoded from assumptions. Unverified or training-enabled free tiers default to `allows_confidential: false` until verified against current provider terms and account settings.
- **Pinned Embedding Model & Mandatory Parity Gate (`FR-M5-01`, `FR-M5-07`, `FR-M5-08`, `FR-G-07`):** `BAAI/bge-m3` (`1024` dimensions, L2-normalized, consistent app-level truncation). Proposed hosts are Cloudflare Workers AI (`@cf/baai/bge-m3`) and local `sentence-transformers` (`BAAI/bge-m3`). Cross-host embedding failover **must remain disabled until model compatibility and embedding parity verification (`IT-07`, cosine similarity >= configured threshold, initial `0.99`) passes**; mixed-model vector indexes are strictly prohibited.
- **Cost & Tier Transparency (`NFR-C-01`, `SRS Sec 1.5, 4, 5.1, Appendix B`):** Distinguish genuinely free/open-source local tools, recurring free-tier allowances (with `V`/`T`/`U` evidence status requiring console re-verification per `OI-9`), one-time expiring sign-up credits, and paid usage. No hosted cloud service is assumed unconditionally free; paid usage requires explicit approval.
- **Genuine Functionality Only:** No fake API responses, hardcoded analytics, dummy agents, placeholder integrations, or simulated DB persistence.

---

## 2. Six Approved Modules & Paired Agents (`SRS Section 3.2` & `Section 4`)

| Stage | Module Name | Paired Agent(s) | Core Responsibility | Primary Output Contract |
| :--- | :--- | :--- | :--- | :--- |
| **Module 1** | Content Input & Metadata | `Media Analysis Agent` | Validate uploaded media/URLs, extract technical metadata (`ffprobe`/`ExifTool`), capture project & intended-use metadata, produce initial content profile | `ContentRecord` |
| **Module 2** | Media Processing | `Media Analysis Agent` (tools; no separate agent per `OI-1`) | Audio extraction/chunking (`FFmpeg`), timestamped STT failover, scene detection (`PySceneDetect`), frame sampling & OCR (`Tesseract`), perceptual/audio similarity (`ImageHash`/`OpenCV`/`Chromaprint`) | `MediaAssetInventory`, transcripts, frames, scenes, similarity indicators |
| **Module 3** | Rights Document | `Rights Document Analysis Agent` -> `Rights Verification Agent` | Local-first extraction (`PyMuPDF`, `python-docx`, `Tesseract`), optional non-confidential cloud OCR, clause-boundary chunking, `ClauseRecord` extraction with page/span, human confirmation, cross-verification against `MediaAssetInventory` & intended use | `ClauseRecord` set, `VerificationFlag` list, overall verification status |
| **Module 4** | Audience Data | `Audience Intelligence Agent` | Ingest YouTube comments / CSV / JSON, normalize schema, deduplicate/filter spam, detect language (EN/TE/HI+), run local multilingual XLM-R sentiment + LLM topic/aspect/trend summarization | Normalized `audience_comments`, `AudienceInsight` |
| **Module 5** | Knowledge Base & RAG | `Insight & Recommendation Agent` | Chunk & embed clauses, transcripts, insights, and docs (`BAAI/bge-m3` in `pgvector` HNSW), hybrid SQL+vector retrieval, evidence-grounded recommendations & RAG Q&A | Vector KB (`kb_chunks`, `contract_clauses`), `RecommendationRecord` |
| **Module 6** | Dashboard & Report | `Report Agent` | Browser UI (projects, uploads, flag review <=3 actions, audience charts, RAG chat, system health/admin controls), PDF (`ReportLab`) & DOCX (`python-docx`) export with provider audit appendix | Dashboard views, `ReportRecord` (PDF/DOCX) |

---

## 3. Verified Workspace & Environment Baseline

Inspected and re-verified on `D:\MediaGuard_AI` on 2026-12-15:

| Area | Verified Observation | Compatibility & Setup Impact |
| :--- | :--- | :--- |
| **Repository Structure** | Empty directories: `ai_engine/{document_processing,embeddings,llm,prompts}`, `backend/app/{agents,api,core,models,rag,schemas,services,utils}`, `backend/tests`, `database/migrations`, `docker`, `storage`. `git version 2.50.1.windows.1` installed; `.git` not yet initialized. | Clean scaffold; initialize `.gitignore` in Phase 1 before adding code or `.env`. |
| **Host Hardware (Verified)** | `8` CPU cores, `15.41 GB` total physical RAM (`~6.00 GB` available under active IDE/OS load), `328.85 GB` free on `D:\`. | Meets SRS `~16 GB` / `50 GB` disk baseline (`Sec 2.4`), but `~6.00 GB` free RAM requires lazy-loading & unloading local models sequentially (`R-11`). |
| **Authoritative SRS** | `docs/MediaGuard_AI_SRS_v1.1.docx` (634 extracted paragraphs/table rows). | Authoritative source of truth; remains unmodified. |
| **Backend Env (`backend/.venv`)** | Python `3.12.10`. Verified via `pip list` & `pip check` (`No broken requirements found.`): `fastapi==0.168.1`, `uvicorn==0.57.0`, `pydantic==2.14.4`, `pydantic_core==2.50.5`, `pydantic-settings==2.16.4`, `python-dotenv==1.2.4`, `PyYAML==6.0.5`, `starlette==1.10.0`, `anyio==4.16.0`, `click==8.5.1`, `h11==0.16.0`, `httptools==0.9.0`, `idna==3.22`, `opentelemetry-api==1.46.1`, `watchfiles==1.3.0`, `websockets==17.4`, `annotated-doc==0.0.7`, `annotated-types==0.8.0`, `typing_extensions==4.16.0`, `typing-inspection==0.4.5`. | **Unverified downstream deps:** `sqlalchemy`, `alembic`, `pgvector`, `langgraph`, `litellm`, `fastapi-users`, `pymupdf`, `faster-whisper`, `sentence-transformers`, `transformers`, `torch`, etc. are **not yet installed**; compatibility with Python 3.12 / FastAPI `0.168.1` / Pydantic `2.14.4` must be verified during Phase 1–3 installation, not assumed. |
| **Frontend (`frontend/`)** | Verified via `npm.cmd ls --depth=0`: `react@19.3.1`, `react-dom@19.3.1`, `vite@8.4.3`, `typescript@6.0.3`, `eslint@10.17.0`, `@vitejs/plugin-react@6.3.1`, `typescript-eslint@8.76.0`, `@types/react@19.3.4`, `@types/react-dom@19.3.0`, `@types/node@26.6.12`. `tsconfig.app.json` enables `"erasableSyntaxOnly": true`. Baseline `npm.cmd run lint` and `npm.cmd run build` (`tsc -b && vite build`) both passed. | TS `enum`s and parameter properties are disallowed by `erasableSyntaxOnly` (use `as const` unions). Future UI/charting libraries must be verified for React `19.3.1` compatibility before installation. |
| **Container Runtime** | `Docker 29.10.1`; `docker compose version` verified -> **`Docker Compose version v5.8.1`** (requires host `%USERPROFILE%\.docker` CLI-plugin access; inside restricted terminal sandboxes without `.docker` read access, `docker-compose --version` also returns `v5.8.1`). | Standard `docker compose` CLI works on host and is ready for Phase 2. |
| **Missing Host Binaries & Shell Notes** | `ffmpeg`, `tesseract`, `exiftool`, `ollama` are **not** on Windows host PATH. `npm.ps1` is blocked by PowerShell ExecutionPolicy (`npm.cmd` works). | System media/OCR tools will be packaged in Phase 2 backend/worker Dockerfiles; native Windows dev requires `npm.cmd` or installing those tools. |

---

## 4. Provider Cost & Allowance Classification (`SRS Sec 1.5, 4, 5.1, Appendix B`)

All external provider claims carry SRS evidence codes (`V` = verified 14 Dec 2026 from provider docs; `T` = third-party comparison/indicative; `U` = unverified). Every entry must be re-verified in the provider console (`OI-9`) before relying on it:

| Category | Components / Providers | Terms & Operational Rule |
| :--- | :--- | :--- |
| **Genuinely Free / Open-Source Local Software** | `FFmpeg`/`ffprobe`, `ExifTool`, `Tesseract`, `PySceneDetect`, `ImageHash`, `OpenCV`, `Chromaprint`, `python-docx`, `faster-whisper`, `BAAI/bge-m3` (local), `XLM-R` (local), `Ollama` (local), `PostgreSQL + pgvector`, `ReportLab`, `PyMuPDF` *(AGPL/commercial license review pending per `DL-005`)* | Zero API usage cost; constrained only by local CPU/GPU/RAM and disk. |
| **Recurring Free-Tier Allowances** *(Subject to change; verify in console)* | Google Gemini API (`V` — rate limits & free-tier data policy in AI Studio), Cloudflare Workers AI (`V` — shared 10,000 Neurons/day across LLM & BGE-M3), Groq (`T` — Whisper & LLM RPM/RPD/audio-sec caps), OpenRouter (`T` — free models ~50 req/day), Mistral (`T` — RPM/RPD caps; phone verification & training opt-in check required), NVIDIA NIM (`T` — ~40 RPM cap), YouTube Data API v3 (`U` — ~10,000 units/day default quota) | Track consumption in `provider_usage_ledger` (`FR-G-06`) and switch before limits are hit. Do not assume confidentiality safety without verifying current tier terms & account settings. |
| **One-Time Expiring Sign-Up Credits** | Deepgram (`T` — `$200` indicative sign-up credit), AssemblyAI (`T` — `$50` indicative sign-up credit), optional Google Cloud / AWS / Azure trial credits (`V`/`U`) | Finite and time-limited (`R-01`). Reserve for final demonstration and targeted verification (`SRS Sec 8.2`), not routine daily dev. |
| **Paid Tiers / Commercial Usage** | Any paid API plan, overage billing, or enterprise non-training tier | Not enabled by default (`NFR-C-01`); requires explicit user approval before use. |

---

## 5. Phased Implementation Roadmap (Directive Phases 0–8 vs. SRS Section 12)

Each phase ends at a **Mandatory Human Approval Checkpoint** before proceeding.

### Phase Cross-Reference Table
| Master Directive Phase | Scope Summary | Corresponding SRS Section 12 Phase |
| :--- | :--- | :--- |
| **Phase 0** | Requirement Analysis & Architecture *(Current)* | Pre-implementation SRS alignment |
| **Phase 1** | Application Foundation (configs, health, SPA shell, lint/test harness) | SRS Phase 1 (foundation setup) |
| **Phase 2** | Infrastructure, PostgreSQL+`pgvector` DB, Alembic & `LLMGateway` Core | SRS Phase 1 (Provider Router & data layer) |
| **Phase 3** | Authentication, 4-Role RBAC & Project Isolation | SRS Phase 1 (basic authentication) |
| **Phase 4A** | Modules 1 & 2 (Media Input, Metadata, Processing, Similarity) | SRS Phase 2 (Modules 1 and 2) |
| **Phase 4B** | Module 3 (Contract Extraction + Rights Verification) | SRS Phase 3 (extraction) + SRS Phase 4 (verification) |
| **Phase 4C** | Module 4 (Audience Import & Multilingual Hybrid Sentiment) | SRS Phase 5 (Module 4) |
| **Phase 4D** | Modules 5 & 6 (Knowledge Base/RAG, Dashboard & Reports) | SRS Phase 6 (Modules 5 and 6) |
| **Phase 5** | AI Intelligence Layer (LangGraph Checkpoints, Provider Adapters, Parity & Eval) | Cross-cutting AI layer enabling SRS Phases 2–7 |
| **Phase 6** | Complete Application Integration (E2E User Journeys & `IT-01`..`IT-18`) | SRS Phase 7 (Part 1: Integration & E2E verification) |
| **Phase 7** | Quality Assurance & Security (Resilience, Failover, Security, Perf, Regression) | SRS Phase 7 (Part 2: Resilience, quota, failover & hardening) |
| **Phase 8** | Final Deployment & Documentation | SRS Phase 8 (Deployment and acceptance) |

### Phase Details
- **Phase 0 — Requirement Analysis & Architecture:** Complete traceability (`94` requirements, `18` ITs), architecture, ERD, risks, open approval decisions (`DL-001`..`DL-005`).
- **Phase 1 — Application Foundation:** `.gitignore`, `.env.example`, backend settings/logging/exceptions/health, React SPA shell, verify dependency compatibility for Phase 2–3 packages before locking `requirements.txt`, `pytest` & `npm.cmd run lint`/`build`.
- **Phase 2 — Infrastructure, DB & `LLMGateway` Core:** Dockerfiles (bundling `ffmpeg`, `tesseract-ocr`, `exiftool`, `libchromaprint-tools`), `docker-compose.yml` (`pgvector/pgvector:pg16`, optional `redis:7-alpine`, `backend`, `worker`, `frontend`), SQLAlchemy 2.x models & Alembic migrations (`database/migrations/`), `LLMGateway` with configurable `allows_confidential` flags, circuit breaker, retry, quota ledger.
- **Phase 3 — Authentication & User Management:** Local Argon2id + JWT auth (evaluating `FastAPI-Users` compatibility with FastAPI `0.168.1` first), 4 SRS roles, project ownership isolation, audit logging.
- **Phase 4A–4D — Six Functional Modules:** Iterative module-level checkpoints implementing backend services, API endpoints (`SRS Sec 7.3` + supporting endpoints), React views, validation, and module tests.
- **Phase 5 — AI Intelligence Layer:** Stateful LangGraph graphs with `langgraph-checkpoint-postgres` (`FR-D-03`), external provider adapters, **mandatory BGE-M3 cross-host parity gate (`FR-M5-08`, `IT-07`)**, and SRS Section 8.4 evaluation metrics.
- **Phase 6 — Complete Application Integration:** Full E2E integration across React, FastAPI, LangGraph, `LLMGateway`, PostgreSQL/`pgvector`, and local storage; execute `IT-01`..`IT-18` against synthetic datasets (`SRS Sec 8.5`).
- **Phase 7 — Quality Assurance & Security:** Resilience/failover/quota stress tests, security tests (`IT-09`, `IT-13`, `IT-14`, `IT-18`), performance benchmarks (`NFR-P-01`..`05`), `pip-audit`/`npm audit`, regression testing, defect fixes.
- **Phase 8 — Final Deployment & Documentation:** Production Docker configuration, `docs/API_DOCUMENTATION.md`, DB/AI docs, provider verification guide (`OI-9`), user manual, final `docs/TEST_REPORT.md`.

---

## 6. Decisions Requiring Human Approval at Phase 0 Checkpoint

Before Phase 1 begins, explicit approval is required on these decisions (detailed in [DECISION_LOG.md](file:///D:/MediaGuard_AI/docs/DECISION_LOG.md)):

1. **`DL-001` — Frontend Stack:** Proceed with **React 19 + TypeScript + Vite** (already initialized in `frontend/` and specified in the Master Directive) consuming the FastAPI REST API, rather than switching to **Streamlit** (SRS Sec 4.6, 7.1, 10.1)?
2. **`DL-002` — Vector Store:** Use **PostgreSQL 16 + `pgvector` only** (omitting **Qdrant**, per SRS `FR-D-01` and Sec 10.1)?
3. **`DL-003` — Redis Usage:** Include **Redis** as a lightweight async task broker/cache alongside durable PostgreSQL `ai_tasks` & LangGraph checkpoints, or omit Redis and use PostgreSQL-only task coordination?
4. **`DL-004` (`OI-1`) — Agent Pairing & `OI-3` Taxonomy:** Confirm SRS Section 3.2 pairing (Stage 2 uses `Media Analysis Agent` tools; Stage 3 splits into `Rights Document Analysis Agent` -> `Rights Verification Agent`) and draft Section 3.3 clause/flag taxonomy?
5. **`DL-005` — `PyMuPDF` Licensing:** Confirm `PyMuPDF` (AGPL-3.0 / commercial) behind an extractor interface for academic use (SRS Sec 2.5/10.1), or require permissive MIT/BSD alternatives (`pdfplumber`/`pypdf`)?
