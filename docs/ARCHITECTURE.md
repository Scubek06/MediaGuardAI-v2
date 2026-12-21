# MediaGuard AI — System Architecture

**Version:** 1.2 (Phase 0 Review Corrected)  
**Authoritative Source:** [MediaGuard_AI_SRS_v1.1.docx](./MediaGuard_AI_SRS_v1.1.docx)  
**Cross-References:** [MASTER_DEVELOPMENT_PLAN.md](file:///D:/MediaGuard_AI/docs/MASTER_DEVELOPMENT_PLAN.md) | [REQUIREMENT_TRACEABILITY.md](file:///D:/MediaGuard_AI/docs/REQUIREMENT_TRACEABILITY.md) | [DECISION_LOG.md](file:///D:/MediaGuard_AI/docs/DECISION_LOG.md)

---

## 1. High-Level Layered System Architecture

MediaGuard AI separates presentation, REST orchestration, asynchronous agent execution, provider routing, and unified relational/vector storage:

```mermaid
flowchart TB
    User["Browser Client (React 19 + TypeScript 6 + Vite 8)"] -->|"HTTPS / REST JSON"| API["FastAPI Backend (/api/*)"]
    API -->|"Argon2id + JWT + 4-Role RBAC"| Auth["Auth & Project Isolation Layer"]
    API -->|"Transactional Queries & Vector Reads"| DB[("PostgreSQL 16 + pgvector (Single Persistent Store)")]
    API -->|"Enqueue Async Jobs"| Queue["Redis Queue (Pending DL-003) + PG ai_tasks"]
    Queue -->|"Execute Checkpointed Graphs"| Agents["LangGraph Paired Agents (6 Stages)"]
    API -->|"Stream Validated Files"| Storage["Local Object Storage (/storage)"]
    Agents -->|"Checkpoints, Records & Vectors"| DB
    Agents -->|"Read Media & Contracts"| Storage
    Agents -->|"ALL Model & External API Calls"| Router["Provider Router (LLMGateway)"]
    Router -->|"Policy + Quota + Circuit Breaker + Retries"| Cloud["Hosted Providers (activation and terms verification pending)"]
    Router -->|"Confidential / Offline Degraded Path"| Local["Local Runtime (FFmpeg, Tesseract, PyMuPDF, faster-whisper, XLM-R, BGE-M3, Ollama)"]
```

---

## 2. Six-Stage Paired Agent Pipeline (`SRS Section 3.2 & 3.3`)

Every stage produces a strict Pydantic v2 data contract. Schema validation failure on any agent output is classified as a failover trigger (`FR-G-03`).

```mermaid
flowchart LR
    M1["Module 1: Content Input & Metadata\n(Media Analysis Agent)"] -->|"ContentRecord"| M2["Module 2: Media Processing\n(Media Analysis Agent Tools)"]
    M2 -->|"MediaAssetInventory"| M3A["Module 3a: Rights Extraction\n(Rights Document Analysis Agent)"]
    M3A -->|"ClauseRecord (Human Confirmed)"| M3B["Module 3b: Rights Verification\n(Rights Verification Agent)"]
    M3B -->|"VerificationFlag[] + Status"| M5["Module 5: Knowledge Base & RAG\n(Insight & Recommendation Agent)"]
    M4["Module 4: Audience Data\n(Audience Intelligence Agent)"] -->|"AudienceInsight"| M5
    M5 -->|"RecommendationRecord[]"| M6["Module 6: Dashboard & Report\n(Report Agent)"]
    M3B --> M6
    M4 --> M6
```

### Inter-Module Pydantic v2 Contracts
- **`AuditFields` (embedded on every analysis output):** `provider`, `model`, `host`, `degraded`, `timestamp`, `confidence_note`, `schema_version`, `fallback_events[]`
- **`ContentRecord` (M1 -> M2, M3, M6):** `content_id`, `project_id`, `file_ref`, `technical_metadata` (`duration`, `codec`, `resolution`, `fps`, `audio_tracks`, `creation_date`), `project_metadata` (`title`, `producer`, `territories[]`, `platforms[]`, `release_date`, `intended_use_period`), `intended_use` (`commercial`, `modification_planned`, `distribution_channels[]`), `content_profile` (`summary`, `scenes[]`, `detected_elements[]`), `confidential`, `audit`
- **`MediaAssetInventory` (M2 -> M3):** `content_id`, `assets[]` (`asset_id`, `asset_type` in `{music, footage, logo, person, artwork, text}`, `timestamp_range`, `description`, `source_module` in `{transcript, frame, scene}`, `confidence`, `similarity_matches[]` with `{reference_asset_id, score, method, indicator_only: true}`), `transcript_segments[]` (`start`, `end`, `text`, `provider`, `degraded`), `audit`
- **`ClauseRecord` (M3a -> M3b, M5):** `clause_id`, `contract_id`, `document_type` (`licence`, `contract`, `release_form`, `permission_email`), `clause_type`, `parties[]`, `owner`, `licence_type`, `territory`, `duration`, `start_date`, `end_date`, `exclusivity`, `permitted_media[]`, `commercial_rights`, `modification_rights`, `attribution`, `restrictions`, `renewal_termination`, `source_page`, `text_span`, `extraction_confidence`, `review_status` (`extracted`, `confirmed`, `corrected`), `audit`
- **`VerificationFlag` (M3b -> M5, M6):** `flag_id`, `request_id`, `asset_id`, `clause_ids[]`, `flag_type` (`no_rights_found`, `expired`, `territory_mismatch`, `media_not_permitted`, `exclusivity_conflict`, `ambiguous`, `insufficient_evidence`), `severity`, `evidence` (`document_id`, `page`, `span`, `media_timestamp`), `explanation`, `confidence_note`, `status` (`open`, `confirmed`, `dismissed`), `reviewer_id`, `decision_at`, `overall_status` (`Clear based on available records`, `Potential conflict`, `Restricted`, `Expired licence`, `Missing information`, `Pending review`), `audit`
- **`AudienceInsight` (M4 -> M5, M6):** `insight_id`, `content_id`, `source`, `period`, `dataset_size`, `sentiment_distribution`, `topics[]`, `aspects[]`, `trend[]`, `complaints[]`, `suggestions[]`, `sample_comment_ids[]`, `language_mix`, `limitations`, `degraded`, `audit`
- **`RecommendationRecord` (M5 -> M6):** `recommendation_id`, `project_id`, `text`, `supporting_evidence_ids[]`, `retrieval_scores[]`, `insufficient_evidence`, `audit`

---

## 3. Provider Router (`LLMGateway`) Architecture (`SRS Section 3.4 & 5.2`)

Every model, STT, OCR, embedding, and social API call goes through `LLMGateway` (`backend/app/core/gateway/`), configured via `backend/config/providers.yaml`.

### Default Capability Failover Chains
| Capability | Default Chain (Configurable) | Constraints & Guardrails |
| :--- | :--- | :--- |
| **Video Understanding** | `gemini` -> `frames+transcript via vision LLM chain` -> `local (FFmpeg + faster-whisper + Ollama vision)` | Confidential filtering governed by configurable `allows_confidential` metadata (`FR-G-13`) |
| **Speech-to-Text (STT)** | `groq` -> `deepgram` -> `assemblyai` -> `local faster-whisper` | Audio converted to mono 16 kHz and chunked per provider cap; segment provider logged; Deepgram/AssemblyAI use finite sign-up credits |
| **Text Generation & Reasoning** | `gemini` -> `groq` -> `openrouter` -> `mistral` -> `nvidia_nim` -> `cloudflare_workers_ai` -> `local ollama` | Confidential requests routed only to providers with `allows_confidential: true` (local components by default; hosted tiers require verified non-training terms) |
| **Embeddings (`BAAI/bge-m3` Pinned)** | `cloudflare_workers_ai (@cf/baai/bge-m3)` -> `local sentence-transformers (BAAI/bge-m3)` | **Same pinned model only (`FR-G-07`)**; 1024-dim, L2-normalized, consistent app-level truncation (`FR-M5-03`). **Cross-host failover disabled until parity & compatibility verification (`IT-07`) passes.** |
| **Document Extraction & OCR** | `local (PyMuPDF / python-docx / Tesseract)` -> optional cloud OCR (`mistral_ocr` / `azure` / `textract`) | Local-first by default (`FR-M3-02`); cloud OCR allowed only when `confidential=false` and provider privacy terms are verified (`FR-M3-03`) |

### Configurable Provider Privacy Metadata (`FR-G-13`, `NFR-S-02`)
Provider confidentiality eligibility is **never hardcoded permanently** in application logic. Each entry in `backend/config/providers.yaml` carries:
- `allows_confidential: bool` (defaults conservatively to `false` for all hosted cloud providers until verified)
- `cost_tier`: `local_free` | `recurring_free_allowance` | `expiring_signup_credit` | `paid`
- `terms_verified_at`: ISO date of last console/terms check (`OI-9`)
- `account_data_opt_out_verified: bool`

When `confidential=true`, `LLMGateway` permits **only** local providers and cloud entries explicitly configured and verified as `allows_confidential: true` + `account_data_opt_out_verified: true`.

Hosted provider terms, quotas, pricing, retention, and training policies were not live-verified during Phase 0. Until `OI-9` is completed, hosted entries must remain disabled for confidential documents and all cost/allowance values are planning data only.

### Embedding Compatibility & Cross-Host Parity Gate (`FR-M5-07`, `FR-M5-08`, `IT-07`)
1. Both `cloudflare_workers_ai (@cf/baai/bge-m3)` and `local sentence-transformers (BAAI/bge-m3)` must enforce identical dimension (`1024`), identical app-level max-length truncation, and app-level L2 normalization (`FR-M5-03`).
2. Every stored vector records `embedding_model`, `embedding_host`, and `embedded_at` (`FR-M5-02`).
3. **Mandatory Gate:** Cross-host failover (`cloudflare` <-> `local`) is disabled (`cross_host_embedding_failover: false`) until the `IT-07` parity test verifies cosine similarity >= configured threshold (initial `0.99`) across representative English, Telugu, Hindi, and contract texts. Incompatible vectors are never mixed in the same index (`FR-M5-07`).

### Routing & Resilience State Machine
1. **Candidate Selection:** Filter `providers.yaml` chain by: (a) enabled status (`FR-G-11` admin overrides), (b) circuit breaker closed or cooldown elapsed (`FR-G-05`, default 5 min), (c) remaining quota in `provider_usage_ledger` (`FR-G-06`), and (d) `allows_confidential` when `confidential=true` (`FR-G-13`).
2. **Execution & Retries (`FR-G-04`):** Retry transient network/5xx errors up to 2 times with exponential backoff.
3. **Failover (`FR-G-03`, `NFR-P-03`):** Switch within `<10s` on HTTP 429, quota limit, 5xx after retries, timeout, or Pydantic schema validation failure. Record `fallback_events`.
4. **Total Exhaustion (`FR-G-10`):** Persist LangGraph checkpoint + set `ai_tasks.status = "paused_waiting_provider"`, surface clear message to UI, and auto-resume upon recovery.
5. **Degraded Mode (`FR-G-08`, `NFR-R-01`):** When offline or cloud disabled, run local tools/models and stamp `degraded = true` on all resulting records and UI displays.

---

## 4. Database Schema & Entity Relationships (`PostgreSQL 16 + pgvector`)

All persistent relational data, `vector(1024)` embeddings (HNSW cosine index), audit logs, and LangGraph checkpoints live in PostgreSQL (`FR-D-01`..`FR-D-04`). Every analysis table includes `provider`, `model`, `host`, `degraded`, and `created_at`; vector tables add `embedding_model` and `embedding_host`.

```mermaid
erDiagram
    users ||--o{ projects : owns
    users ||--o{ audit_logs : performs
    projects ||--o{ media_assets : contains
    projects ||--o{ contracts : contains
    projects ||--o{ reference_assets : stores
    projects ||--o{ ai_tasks : runs
    projects ||--o{ kb_chunks : indexes
    projects ||--o{ reports : exports

    media_assets ||--|| media_metadata : has
    media_assets ||--o{ media_transcripts : produces
    media_assets ||--o{ media_scenes : produces
    media_assets ||--o{ rights_records : has
    media_assets ||--o{ verification_requests : subject_of
    media_assets ||--o{ published_content : published_as
    media_assets ||--o{ similarity_matches : compared_in
    reference_assets ||--o{ similarity_matches : matched_against

    contracts ||--o{ contract_parties : names
    contracts ||--o{ license_details : specifies
    contracts ||--o{ contract_clauses : contains

    verification_requests ||--|| verification_results : yields
    verification_results ||--o{ conflict_records : raises

    published_content ||--o{ audience_comments : receives
    published_content ||--o{ engagement_metrics : tracks
    published_content ||--o{ audience_insights : summarizes

    ai_tasks ||--o{ ai_agent_logs : logs
```

### Complete Table Inventory (21 SRS Tables + Supporting Operational Tables)
1. **Core Identity & Tasks:** `users`, `projects`, `ai_tasks`, `ai_agent_logs`, `provider_usage_ledger`, `audit_logs`, `reports`
2. **Modules 1 & 2:** `media_assets`, `media_metadata`, `media_transcripts`, `media_scenes`, `reference_assets`, `similarity_matches`
3. **Module 3:** `contracts`, `contract_parties`, `license_details`, `contract_clauses` (`embedding vector(1024)` HNSW), `rights_records`, `verification_requests`, `verification_results`, `conflict_records`
4. **Module 4:** `published_content`, `audience_comments`, `engagement_metrics`, `audience_insights`
5. **Module 5 & LangGraph:** `kb_chunks` (`embedding vector(1024)` HNSW, `source_type`, `source_id`, `embedding_model`, `embedding_host`), `recommendations`, plus `langgraph` checkpoint tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`).

---

## 5. REST API Surface (`SRS Section 7.3` + Required Supporting Endpoints)

### Authoritative SRS Section 7.3 Endpoints
`POST /api/auth/login` | `GET / POST /api/projects` | `POST /api/media/upload` | `GET /api/media/{asset_id}` | `POST /api/contracts/upload` | `POST /api/contracts/{contract_id}/analyze` | `POST /api/contracts/{contract_id}/confirm` | `POST /api/rights/verify` | `GET /api/rights/{request_id}` | `POST /api/rights/{request_id}/decision` | `POST /api/audience/analyze` | `GET /api/audience/{content_id}` | `POST /api/ai/chat` | `POST /api/reports/generate` | `GET /api/reports/{report_id}` | `GET /api/system/health`

### Required Supporting Endpoints (Derived from SRS FRs)
- **Auth & Users (`FR-M6-07`):** `POST /api/auth/register`, `GET /api/auth/me`, `GET/PATCH /api/admin/users`
- **Projects & Tasks (`NFR-P-04`, `FR-M6-10`):** `GET /api/projects/{project_id}`, `GET /api/projects/{project_id}/history`, `GET /api/tasks/{task_id}`
- **Media Processing & Reference Assets (`FR-M2-01..09`):** `POST /api/media/{asset_id}/process`, `POST /api/reference-assets`, `GET /api/media/{asset_id}/similarity`
- **Contracts & Reports (`FR-M3-04`, `FR-M6-08`):** `GET /api/contracts/{contract_id}`, `GET /api/reports`, `GET /api/reports/{report_id}/download`
- **Admin Provider Controls (`FR-G-11`):** `GET /api/admin/providers`, `POST /api/admin/providers/{capability}/override`

---

## 6. Security, Privacy & Prompt-Injection Controls

1. **Authentication & RBAC (`NFR-S-01`):** Argon2id password hashing + short-lived JWT Bearer tokens; 4 roles (`rights_officer`, `producer`, `audience_analyst`, `admin`) enforced via FastAPI dependencies + project ownership checks.
2. **Untrusted Content Isolation (`FR-M3-13`, `IT-18`):** All contract text, OCR text, transcripts, and audience comments are isolated inside structured `<untrusted_content>` delimiters with hardened system prompts prohibiting instruction overrides, followed by strict Pydantic schema parsing and DB citation verification.
3. **File Storage Security (`FR-M1-04`, `IT-14`):** Magic-byte + extension validation, configurable max upload size, UUID filenames in `/storage/projects/{project_id}/`, SHA-256 checksums, zero raw file execution.
4. **Secrets Management:** `.env` excluded from Git; frontend receives zero provider API keys.
