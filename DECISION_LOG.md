# MediaGuard AI — Decision Log, Inconsistencies & Risk Register

**Authoritative Source:** [MediaGuard_AI_SRS_v1.1.docx](file:///D:/MediaGuard_AI/docs/MediaGuard_AI_SRS_v1.1.docx) + Workspace Inspection (`D:\MediaGuard_AI`)  
**Cross-References:** [MASTER_DEVELOPMENT_PLAN.md](file:///D:/MediaGuard_AI/docs/MASTER_DEVELOPMENT_PLAN.md) | [ARCHITECTURE.md](file:///D:/MediaGuard_AI/docs/ARCHITECTURE.md)

---

## 1. Decisions Requiring Explicit Human Approval (Phase 0 Checkpoint)

| ID | Topic | Options Considered | Recommended Decision | Rationale & Impact | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **DL-001** | **Frontend Framework** | 1. Streamlit (`SRS Sec 4.6, 7.1, 10.1`)<br>2. React 19 + TypeScript 6 + Vite 8 (`Master Directive Sec 4-5` & existing `frontend/`) | **React 19 + TypeScript 6 + Vite 8** | `frontend/` is already scaffolded with React 19 + TS 6 + Vite 8 + ESLint 10; Directive specifies React + TS + Vite; SRS Sec 4.6 notes React preserves the exact FastAPI REST contract. | **HUMAN APPROVAL REQUIRED** |
| **DL-002** | **Vector Storage** | 1. PostgreSQL 16 + `pgvector` (`SRS FR-D-01, Sec 10.1`)<br>2. Qdrant (`Master Directive Sec 5`) | **PostgreSQL 16 + `pgvector` only (omit Qdrant)** | SRS explicitly evaluated and rejected Qdrant to enforce one transactional relational+vector+checkpoint store (`FR-D-01`, `FR-M5-04`). Directive states *"Qdrant for vector storage, if appropriate to the SRS"*. | **HUMAN APPROVAL REQUIRED** |
| **DL-003** | **Redis Role (Task Queue & Cache)** | 1. Pure PostgreSQL polling<br>2. Lightweight Redis broker/cache + durable PG `ai_tasks` & checkpoints | **Include Redis as lightweight broker/cache; keep durable job state in PostgreSQL** | Aligns with Directive (*"Redis where required"*) while keeping crash/restart recovery (`FR-D-01`, `FR-D-03`) in PostgreSQL. Alternative: omit Redis if PG-only polling is preferred. | **HUMAN APPROVAL REQUIRED** |
| **DL-004** | **Module-Agent Pairing (`SRS OI-1`) & Taxonomy (`OI-3`)** | 1. Separate M2 agent<br>2. SRS Sec 3.2: M2 uses M1 `Media Analysis Agent` tools; M3 splits into `Rights Doc Analysis Agent` + `Rights Verification Agent` | **Adopt SRS Sec 3.2 pairing (6 modules, 6 agents) & Sec 3.3 taxonomy** | Cleanly separates untrusted clause extraction from rights verification while preserving all 6 approved modules. | **HUMAN APPROVAL REQUIRED (`OI-1`, `OI-3`)** |
| **DL-005** | **`PyMuPDF` AGPL Licensing (`SRS Sec 2.5, 10.1`)** | 1. `PyMuPDF` (AGPL-3.0 / commercial)<br>2. `pdfplumber` + `pypdf` (MIT / BSD) | **`PyMuPDF` behind an extractor interface (swappable to `pdfplumber`/`pypdf`)** | SRS Sec 10.1 recommends `PyMuPDF` for academic use subject to guide confirmation; interface ensures trivial swap if permissive MIT/BSD licensing is required. | **HUMAN APPROVAL REQUIRED** |

---

## 2. Technical & Architectural Implementation Decisions

| ID | Topic | Decision | Rationale & Verification Note | Status |
| :--- | :--- | :--- | :--- | :--- |
| **DL-006** | **Authentication Library** | Verify `FastAPI-Users` compatibility against `fastapi==0.168.1` & `pydantic==2.14.4` in Phase 1; fall back to SQLAlchemy 2.x + `pwdlib[argon2]` + `PyJWT` if incompatible | `backend/.venv` runs FastAPI `0.168.1`; compatibility must be tested before locking `requirements.txt` (`NFR-R-01`, `FR-M6-07`). | **Deferred Tech Verification (Phase 1)** |
| **DL-007** | **Configurable Provider Confidentiality (`FR-G-13`, `NFR-S-02`)** | Do **not** hardcode cloud provider privacy flags in code. Store `allows_confidential`, `cost_tier`, `terms_verified_at`, and `account_data_opt_out_verified` in `providers.yaml`, defaulting cloud providers to `allows_confidential: false` until verified | Provider privacy/training terms differ across free vs paid tiers and account settings; config-driven flags prevent stale assumptions. | **Adopted** |
| **DL-008** | **Pinned Embedding Model & Cross-Host Parity Gate (`FR-M5-01..08`, `IT-07`)** | Retain `cloudflare_workers_ai (@cf/baai/bge-m3)` and `local sentence-transformers (BAAI/bge-m3)` as proposed hosts; **disable cross-host failover until model compatibility & parity test (`IT-07`, cosine >= 0.99) passes** | Prevents silent vector-space mismatch; enforces app-level truncation, L2 normalization, and `FR-M5-07` prohibition on mixed-model indexes. | **Adopted (Mandatory Gate)** |
| **DL-009** | **PDF Report Library** | `ReportLab` primary + `python-docx` for DOCX export | Pure-Python `ReportLab` avoids native Pango/Cairo issues on Windows & Docker while fulfilling `FR-M6-05`, `FR-M6-11`, `FR-M6-12`. | **Adopted** |
| **DL-010** | **Multilingual Sentiment Model (`FR-M4-04`, `FR-M4-05`)** | Evaluate `cardiffnlp/twitter-xlm-roberta-base-sentiment-multilingual` for EN/TE/HI per-comment classification + LLM aggregation (VADER rejected) | Zero API quota for per-comment scoring; coverage of EN/TE/HI & code-mixed text must be benchmarked in Phase 4C (`SRS Sec 8.4`). | **Adopted (Verify in Phase 4C)** |
| **DL-011** | **TypeScript 6 & React 19 Compatibility** | Use `as const` union types instead of TS `enum`s (`erasableSyntaxOnly: true` in `tsconfig.app.json`); verify React `19.3.1` peer compatibility before choosing charting packages | Verified directly from `frontend/tsconfig.app.json` and `npm.cmd ls --depth=0`. | **Adopted (Workspace Verified)** |

---

## 3. Identified Inconsistencies, Gaps & Environment Findings

1. **UI Technology Mismatch (`DL-001`):** SRS recommends Streamlit, whereas `frontend/` and Master Directive specify React + TypeScript + Vite.
2. **Data Store Mismatch (`DL-002`, `DL-003`):** Master Directive mentions Qdrant and Redis; SRS `FR-D-01` rejects Qdrant in favor of PostgreSQL + `pgvector`.
3. **SRS Phase Mapping Alignment:** SRS Section 12 lists 8 phases (`1`..`8`) while Master Directive defines Phases `0`..`8`. Mapped cleanly in `MASTER_DEVELOPMENT_PLAN.md` Section 5 (SRS Phase 6 -> Directive Phases 4D & 5; SRS Phase 7 -> Directive Phases 6 & 7; SRS Phase 8 -> Directive Phase 8).
4. **Missing Endpoints in SRS Section 7.3 Table:** SRS prose requires async task polling (`NFR-P-04`), admin provider override (`FR-G-11`), media processing trigger (`FR-M2-01`), reference-asset upload (`FR-M2-08`), user registration/me (`FR-M6-07`), and report download (`FR-M6-08`). All are documented as supporting endpoints in [ARCHITECTURE.md](file:///D:/MediaGuard_AI/docs/ARCHITECTURE.md).
5. **Docker Compose & Sandbox Behavior:** `docker compose version` verified `Docker Compose version v5.8.1` when host `%USERPROFILE%\.docker` is readable (`docker-compose --version` also returns `v5.8.1`). Inside restricted sandboxes denying `.docker/config.json`, `docker compose` fails to load CLI plugins.
6. **Uninstalled Downstream Python Dependencies:** Only 20 FastAPI/Pydantic/Uvicorn baseline packages are installed in `backend/.venv` (`pip check` clean). Compatibility of Phase 2–5 AI/DB packages with Python `3.12.10`, `fastapi==0.168.1`, and `pydantic==2.14.4` is **unverified** until Phase 1–2 installation.
7. **Hardware Memory Constraint (`R-08`, `R-11`, `NFR-P-02`):** Running local `faster-whisper`, `BAAI/bge-m3`, `XLM-R`, and `Ollama` simultaneously on 8 GB RAM risks OOM/swapping; requires lazy model loading/unloading and quantized inference.

---

## 4. Consolidated Risk Register & Mitigations

| Risk ID | Risk | Impact | Recommended Mitigation |
| :--- | :--- | :--- | :--- |
| `R-01` / `R-02` | Free-tier limits/quotas change or one-time credits expire | Job failures during demo/tests | Config-driven `providers.yaml`, `provider_usage_ledger`, daily `IT-01` checks, reserve Deepgram/AssemblyAI credits for final verification, local degraded fallback |
| `R-03` / `R-10` | YouTube preview/API restrictions or disabled comments | Module 1/4 URL ingestion fails | Isolate behind adapter; guarantee local file & CSV/JSON upload paths (`FR-M4-01`); return clear availability errors (`FR-M4-09`) |
| `R-05` | Confidential rights docs sent to training-enabled/unverified tiers | Privacy breach (`NFR-S-02`) | Configurable `allows_confidential` gate defaulting `false` for hosted tiers (`DL-007`) + automated `IT-09` test |
| `R-07` | Cross-host BGE-M3 embedding drift or mixed-model vectors | Degraded RAG recall | Mandatory `IT-07` parity gate before enabling cross-host failover (`DL-008`), app-level L2 norm & truncation (`FR-M5-03`) |
| `R-08` / `R-11` | Local models slow or OOM on 8 GB machines; missing host tools | Failed offline degraded mode | Bundle `ffmpeg`/`tesseract`/`exiftool` in Docker; lazy-load & unload local models; label degraded mode clearly |
| `R-09` / `R-13` | Prompt injection or hallucinated legal conclusions | Unsafe/inaccurate rights output | `<untrusted_content>` delimiters, Pydantic validation, DB evidence-span existence check, mandatory human review & disclaimers (`FR-G-12`, `IT-18`) |
| `TECH-01` | Unverified downstream Python/Node dependency conflicts | Install/build errors in Phase 1–3 | Verify exact versions in `backend/.venv` and `frontend/` during Phase 1 before locking manifests |
