# MediaGuard AI — Risk Register

**Authoritative Source:** [MediaGuard_AI_SRS_v1.1.docx](./MediaGuard_AI_SRS_v1.1.docx) (Section 9, `R-01`..`R-13`) + Phase 0 Environment Audit  
**Last Updated:** 2026-12-15  
**Cross-References:** [MASTER_DEVELOPMENT_PLAN.md](file:///D:/MediaGuard_AI/docs/MASTER_DEVELOPMENT_PLAN.md) | [DECISION_LOG.md](file:///D:/MediaGuard_AI/docs/DECISION_LOG.md) | [ARCHITECTURE.md](file:///D:/MediaGuard_AI/docs/ARCHITECTURE.md)

---

## 1. SRS Risks (`R-01`..`R-13`) & Engineering Mitigations

| ID | Risk Description | Likelihood | Impact | Severity | Mitigation Strategy | Owner / Phase |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`R-01`** | Sign-up credits (`Deepgram`, `AssemblyAI`, cloud trials) are one-time and expire | High | Medium | High | Use recurring free allowances and local fallbacks for daily development; reserve one-time credits for final verification & demo (`SRS Sec 8.2`) | Phase 2, 5, 6 |
| **`R-02`** | Free-tier limits change or are cut without notice | High | High | High | Config-driven chains in `providers.yaml`, daily `IT-01` health checks, `provider_usage_ledger` proactive switching (`FR-G-06`) | Phase 2, 5, 7 |
| **`R-03`** | Preview APIs (e.g., Gemini YouTube URL input) change or are withdrawn | Medium | Medium | Medium | Isolate behind `LLMGateway` adapters; maintain local FFmpeg + Whisper + vision fallback path | Phase 4A, 5 |
| **`R-04`** | Some providers require card, phone verification, or are region-restricted | Medium | Medium | Medium | Verify at sign-up (`OI-9`); keep >= 2 providers per capability without card requirement plus local fallbacks | Phase 5 |
| **`R-05`** | Hosted free tiers may train on submitted data (`NFR-S-02`, `FR-G-13`) | High | Critical | Critical | Never hardcode assumptions; make `allows_confidential` configurable (`providers.yaml`, defaulting `false` for cloud); enforce `IT-09` confidential routing test | Phase 2, 4B, 7 |
| **`R-06`** | Azure Document Intelligence F0 reads only 2 pages per request | High | Medium | Medium | Local-first extraction (`PyMuPDF`/`python-docx`/`Tesseract`) as default; cloud OCR optional & non-confidential only (`FR-M3-03`) | Phase 4B |
| **`R-07`** | `BAAI/bge-m3` embeddings differ slightly across hosts (Cloudflare vs local) | Medium | High | High | Pin single model (`BAAI/bge-m3`), enforce app-level truncation & L2 normalization (`FR-M5-03`), **disable cross-host failover until `IT-07` parity >= 0.99 passes** | Phase 2, 4D, 5 |
| **`R-08`** | Local fallback models are slow or weak on limited hardware | High | Medium | High | Label outputs `degraded=true` (`FR-G-08`), use quantized `faster-whisper` (`int8`), evaluate hardware early, treat local LLMs as degraded fallback | Phase 4A–5, 7 |
| **`R-09`** | Model output states legal conclusions or invents evidence | Medium | Critical | Critical | Strict Pydantic validation (`FR-G-03`), DB evidence-span existence check, mandatory human review (`FR-M3-10`), locked non-legal-advice disclaimers (`FR-G-12`, `FR-M6-06`) | Phase 4B, 4D, 7 |
| **`R-10`** | Platform API terms restrict audience data collection (private videos, disabled comments) | Medium | Medium | Medium | Use official YouTube Data API v3 + guaranteed CSV/JSON upload path (`FR-M4-01`), surface clear availability errors (`FR-M4-09`, `IT-16`) | Phase 4C |
| **`R-11`** | Development machines with 8 GB RAM (or constrained available RAM) cannot run multiple local models concurrently | High | High | High | Host verified at **15.41 GB total / ~6.00 GB currently available RAM**; lazy-load one local model per task stage and unload/GC after inference | Phase 4A, 4C, 4D, 5 |
| **`R-12`** | Media similarity matching produces false positives or false negatives | Medium | Medium | Medium | Present all similarity matches strictly as review indicators (`FR-M2-09`); measure FPR/FNR on labeled reference set (`SRS Sec 8.4`) | Phase 4A, 5 |
| **`R-13`** | Prompt injection embedded in uploaded documents or audience comments | Medium | Critical | Critical | Wrap untrusted text in `<untrusted_content>` delimiters (`FR-M3-13`), enforce Pydantic output validation, verify against `IT-18` | Phase 4B, 4C, 7 |

---

## 2. Phase 0 Environment & Technical Risks (`TECH-*`)

| ID | Risk Description | Likelihood | Impact | Severity | Mitigation Strategy | Target Phase |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`TECH-01`** | Uninstalled Phase 2–5 Python libraries (`sqlalchemy`, `alembic`, `langgraph`, `litellm`, `fastapi-users`, `pymupdf`, `faster-whisper`, `torch`, `sentence-transformers`) may conflict with `Python 3.12.10` / `fastapi==0.168.1` / `pydantic==2.14.4` | Medium | High | High | Verify and pin compatible versions incrementally during Phase 1–3 installation (`pip check`); fall back from `fastapi-users` to `pwdlib[argon2]` + `PyJWT` if incompatible (`DL-006`) | Phase 1–3 |
| **`TECH-02`** | `React 19.3.1` + `TypeScript 6.0.3` (`erasableSyntaxOnly: true`) incompatibility with older React UI/chart libraries (e.g., `react-plotly.js`) | Medium | Medium | Medium | Use `as const` unions (no TS `enum`s); verify React 19 peer dependencies before installing charting/routing libs (`DL-011`) | Phase 1, 4C |
| **`TECH-03`** | Missing Windows host binaries (`ffmpeg`, `tesseract`, `exiftool`, `fpcalc`, `ollama`) | High | High | High | Package system binaries inside Phase 2 Dockerfiles (`docker/Dockerfile.backend`); provide clear graceful error messages if executed natively without binaries | Phase 2, 4A |
| **`TECH-04`** | `PyMuPDF` AGPL-3.0 license conflict if project distribution requires permissive licensing | Medium | Medium | Medium | Isolate behind `DocumentExtractorInterface` (`DL-005`) so `pdfplumber`/`pypdf` (MIT/BSD) can replace `PyMuPDF` without touching Module 3 logic | Phase 0 Gate, 4B |
| **`TECH-05`** | PowerShell ExecutionPolicy blocks `npm.ps1`; the Docker Compose CLI exists but project service definitions are absent | Medium | Low | Low | Document `npm.cmd` usage and add/validate Compose files in Phase 2 | Phase 1–2 |
| **`TECH-06`** | SRS proposes Streamlit while the directive and existing scaffold use React | Medium | Medium | Medium | Obtain `DL-001` approval before treating React as the final UI decision; preserve the SRS REST contracts either way | Phase 0 gate |
| **`TECH-07`** | Hosted provider terms, quotas, pricing, retention, and training policies were not live-verified in this audit | High | Medium | High | Keep hosted providers disabled for confidential data by default; complete `OI-9` verification before activation | Phase 2 / 5 |
