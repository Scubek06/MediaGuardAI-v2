# MediaGuard AI — Requirement Traceability Matrix

**Authoritative Source:** [MediaGuard_AI_SRS_v1.1.docx](file:///D:/MediaGuard_AI/docs/MediaGuard_AI_SRS_v1.1.docx)  
**Coverage:** All 94 explicit SRS requirements (`79 FRs` + `15 NFRs`), 18 Integration Tests (`IT-01`..`IT-18`), and 11 Capsule Traceability Items (`Appendix A`)  
**Status Key:** `Planned` | `In Progress` | `Implemented` | `Verified`

---

## 1. Module 1 — Content Input & Metadata (`Media Analysis Agent`) [8/8 FRs]

| ID | Requirement Summary | Backend / AI Component & Endpoint | Data Model / Schema | Frontend Component | Test(s) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `FR-M1-01` | Accept video (`MP4, MOV, MKV, WebM, AVI`), images (`JPG, PNG, WEBP`), audio (`MP3, WAV`), public video URLs | `POST /api/media/upload`, `MediaIngestionService` | `media_assets`, `ContentRecord` | `MediaUploadForm` | `IT-06`, `IT-10`, `IT-14` | Planned |
| `FR-M1-02` | Capture title, producer, intended territories, platforms, release date, intended period of use, confidential flag | `POST /api/media/upload`, `MediaIngestionService` | `media_metadata`, `contracts`, `ContentRecord` | `MediaUploadForm` | `IT-06`, `IT-09` | Planned |
| `FR-M1-03` | Extract technical metadata (duration, codec, resolution, fps, audio tracks, creation date) via `ffprobe` / `ExifTool` | `TechnicalMetadataExtractor` (`ai_engine/document_processing/media_meta.py`) | `media_assets.technical_metadata` | `MediaDetailView` | `IT-06`, `IT-10` | Planned |
| `FR-M1-04` | Validate format, MIME/magic bytes, size, and integrity; reject invalid files with clear error message | `FileValidator` (`backend/app/utils/validation.py`) | Upload Pydantic validator | `MediaUploadForm` error alert | `IT-14` | Planned |
| `FR-M1-05` | `Media Analysis Agent` produces content profile (summary, scene list, detected elements needing clearance) | `MediaAnalysisAgent` (`backend/app/agents/media_analysis.py`) | `ContentRecord.content_profile` | `MediaDetailView` | `IT-02`, `IT-06`, `IT-10` | Planned |
| `FR-M1-06` | Files above provider limits split/downsampled or routed to next provider/local path | `MediaChunker`, `LLMGateway.analyze_video()` | `ai_tasks`, `ai_agent_logs` | `TaskProgressBanner` | `IT-03`, `IT-04`, `IT-08` | Planned |
| `FR-M1-07` | Store `ContentRecord` with audit fields; mark confidential files ineligible for training-enabled providers | `MediaIngestionService`, `LLMGateway` privacy filter | `media_assets`, `AuditFields` | `MediaDetailView` audit badge | `IT-09` | Planned |
| `FR-M1-08` | Capture intended use: commercial/non-commercial, modification planned, distribution channel | `POST /api/media/upload` | `media_metadata.intended_use` | `MediaUploadForm` | `IT-15` | Planned |

---

## 2. Module 2 — Media Processing (`Media Analysis Agent` Tools) [9/9 FRs]

| ID | Requirement Summary | Backend / AI Component & Endpoint | Data Model / Schema | Frontend Component | Test(s) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `FR-M2-01` | Extract audio (mono 16 kHz) and split into chunks satisfying active STT provider size/duration limits | `AudioExtractor` (`ai_engine/document_processing/audio.py`), `POST /api/media/{asset_id}/process` | `media_assets` | `ProcessingStatusCard` | `IT-06`, `IT-10` | Planned |
| `FR-M2-02` | Produce timestamped transcript through STT failover chain (`Groq` -> `Deepgram` -> `AssemblyAI` -> `faster-whisper`) | `LLMGateway.transcribe()` | `media_transcripts` | `TranscriptViewer` | `IT-01`, `IT-03`, `IT-08` | Planned |
| `FR-M2-03` | Sample frames, detect scene boundaries (`PySceneDetect`), extract on-screen text (`Tesseract`) | `VideoFrameProcessor`, `OCRService` | `media_scenes` | `SceneTimelineViewer` | `IT-06`, `IT-10` | Planned |
| `FR-M2-04` | Build `MediaAssetInventory` listing asset type, timestamp range, description, source, confidence | `MediaAnalysisAgent` | `MediaAssetInventory` | `AssetInventoryTable` | `IT-02`, `IT-06` | Planned |
| `FR-M2-05` | List music, third-party footage, logos, people needing review even when unidentified; never guess ownership | `MediaAnalysisAgent` prompt & schema guard | `MediaAssetInventory` | `AssetInventoryTable` | `IT-10`, `IT-12` | Planned |
| `FR-M2-06` | Record which STT provider produced each transcript segment and whether it ran in degraded mode | `LLMGateway.transcribe()` | `media_transcripts.provider`, `degraded` | `TranscriptViewer` provider badge | `IT-08` | Planned |
| `FR-M2-07` | Validate all outputs against `MediaAssetInventory` Pydantic schema before hand-off | `MediaAnalysisAgent` schema validator | `MediaAssetInventory` | N/A | `IT-02`, `IT-06` | Planned |
| `FR-M2-08` | Compare images/frames (`ImageHash`/`OpenCV`) and audio (`Chromaprint`) against reference assets; report matches as indicators | `SimilarityService`, `POST /api/reference-assets` | `reference_assets`, `similarity_matches` | `SimilarityMatchesPanel` | `IT-06`, Sec 8.4 | Planned |
| `FR-M2-09` | Similarity results never presented as proof of ownership or infringement | `SimilarityService` + UI disclaimer lock | `similarity_matches` | `SimilarityMatchesPanel` notice | `IT-10`, `IT-12` | Planned |

---

## 3. Module 3 — Rights Document (`Rights Document Analysis Agent` + `Rights Verification Agent`) [14/14 FRs]

| ID | Requirement Summary | Backend / AI Component & Endpoint | Data Model / Schema | Frontend Component | Test(s) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `FR-M3-01` | Accept rights documents in PDF, DOCX, and image formats | `POST /api/contracts/upload` | `contracts` | `ContractUploadModal` | `IT-10`, `IT-14` | Planned |
| `FR-M3-02` | Choose extraction path by type: `PyMuPDF` (digital PDF), `python-docx` (DOCX), `Tesseract` (scans/images) | `DocumentExtractor` (`ai_engine/document_processing/doc_extractor.py`) | `contracts.extraction_method` | `ContractDetailView` | `IT-06`, `IT-08` | Planned |
| `FR-M3-03` | Use cloud OCR only when `confidential=false`; fall back to `Tesseract` on failure/rate limit | `DocumentExtractor`, `LLMGateway.ocr()` | `contracts`, `AuditFields` | `ContractUploadModal` | `IT-03`, `IT-08`, `IT-09` | Planned |
| `FR-M3-04` | Classify document (`licence`, `contract`, `release_form`, `permission_email`) and extract full `ClauseRecord` fields | `POST /api/contracts/{id}/analyze`, `RightsDocAgent` | `contracts`, `contract_parties`, `license_details`, `contract_clauses` | `ClauseReviewTable` | `IT-02`, `IT-10`, `IT-12` | Planned |
| `FR-M3-05` | Every extracted clause carries source page number and text span | `RightsDocAgent`, `ClauseRecord` | `contract_clauses.page_number`, `span` | `ClauseEvidenceViewer` | `IT-10` | Planned |
| `FR-M3-06` | Chunk long documents by clause/section boundary before analysis | `ClauseBoundaryChunker` | `contract_clauses` | N/A | `NFR-P-01`, `IT-06` | Planned |
| `FR-M3-07` | Compare each `MediaAssetInventory` item against clauses, project metadata, and intended use; raise typed flags | `POST /api/rights/verify`, `RightsVerificationAgent` | `verification_requests`, `verification_results`, `conflict_records` | `VerificationWorkspace` | `IT-12`, `IT-15` | Planned |
| `FR-M3-08` | Each flag cites evidence (document, page, span, media timestamp) and carries confidence note | `RightsVerificationAgent`, `VerificationFlag` | `conflict_records` | `FlagReviewCard` | `IT-10` | Planned |
| `FR-M3-09` | Raise `insufficient_evidence` or `ambiguous` when evidence is missing/unclear; never infer permission | `RightsVerificationAgent` | `conflict_records` | `FlagReviewCard` | `IT-12`, `IT-15` | Planned |
| `FR-M3-10` | Flags support human review workflow: `open`, `confirmed`, `dismissed` with reviewer & timestamp | `POST /api/rights/{request_id}/decision` | `conflict_records` | `FlagReviewCard` | `IT-10` | Planned |
| `FR-M3-11` | Failed schema validation of agent output triggers retry or failover (`FR-G-03`) | `LLMGateway` Pydantic validator | `ai_agent_logs` | `SystemHealthPage` | `IT-02`, `IT-03` | Planned |
| `FR-M3-12` | Extracted contract data not treated as approved until user confirms or corrects it | `POST /api/contracts/{id}/confirm` | `contract_clauses.review_status` | `ClauseApprovalBar` | `IT-06`, `IT-10` | Planned |
| `FR-M3-13` | Document text treated as untrusted content and shall not override system instructions | Prompt delimiting + verification (`ai_engine/prompts/`) | N/A | N/A | `IT-18` | Planned |
| `FR-M3-14` | Assign 1 of 6 overall statuses; `"Clear based on available records"` never presented as legal guarantee | `RightsVerificationAgent` | `verification_results.overall_status` | `VerificationStatusBanner` | `IT-10`, `IT-12` | Planned |

---

## 4. Module 4 — Audience Data (`Audience Intelligence Agent`) [10/10 FRs]

| ID | Requirement Summary | Backend / AI Component & Endpoint | Data Model / Schema | Frontend Component | Test(s) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `FR-M4-01` | Import comments from YouTube Data API v3 and uploaded CSV/JSON files | `POST /api/audience/analyze`, `AudienceImporter` | `published_content`, `audience_comments` | `AudienceImportForm` | `IT-06`, `IT-11` | Planned |
| `FR-M4-02` | Normalize records to unified schema (`id, text, timestamp, likes, language, source, content_id`) | `AudienceNormalizer` | `audience_comments` | `CommentsTable` | `IT-02`, `IT-06` | Planned |
| `FR-M4-03` | Remove duplicates and obvious spam; detect each comment's language | `AudiencePreprocessor` | `audience_comments.language`, `is_spam` | `AudienceSummaryCard` | `IT-11` | Planned |
| `FR-M4-04` | Support English, Telugu, Hindi minimum, and handle mixed-language text | `LanguageDetector` + multilingual XLM-R model | `audience_comments.language`, `sentiment` | `LanguageMixChart` | `IT-11` | Planned |
| `FR-M4-05` | Produce sentiment distribution, topics, aspects, trend over time (local model per comment + LLM summary) | `AudienceIntelligenceAgent` | `audience_insights`, `engagement_metrics` | `AudienceDashboard` | `IT-08`, `IT-11` | Planned |
| `FR-M4-06` | Process large comment sets in batches respecting provider rate limits & daily quotas | `AudienceBatchProcessor`, `LLMGateway` | `ai_tasks` | `TaskProgressBanner` | `IT-04`, `IT-11` | Planned |
| `FR-M4-07` | If all LLMs fail, produce comment-level sentiment locally, defer summaries, label results degraded | `AudienceIntelligenceAgent` degraded fallback | `audience_insights.degraded` | `DegradedModeBanner` | `IT-05`, `IT-08` | Planned |
| `FR-M4-08` | Each insight references sample comment IDs as evidence | `AudienceIntelligenceAgent`, `AudienceInsight` | `audience_insights.sample_comment_ids` | `InsightEvidenceDrawer` | `IT-10` | Planned |
| `FR-M4-09` | Show clear permission/availability message when platform data unavailable (private, disabled, auth, quota) | `YouTubeClient` structured error handler | HTTP 4xx/503 JSON error | `AudienceErrorAlert` | `IT-16` | Planned |
| `FR-M4-10` | Displayed percentages derived strictly from collected data; demo figures labelled illustrative | `GET /api/audience/{content_id}` | `audience_insights` | `AudienceDashboard` | `IT-10` | Planned |

---

## 5. Module 5 — Knowledge Base & RAG (`Insight & Recommendation Agent`) [8/8 FRs]

| ID | Requirement Summary | Backend / AI Component & Endpoint | Data Model / Schema | Frontend Component | Test(s) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `FR-M5-01` | Chunk & embed clauses, transcripts, insights, and project docs using single pinned model (`BAAI/bge-m3`) | `EmbeddingPipeline`, `LLMGateway.embed()` | `kb_chunks`, `contract_clauses` (`vector(1024)`) | `KnowledgeBasePanel` | `IT-07`, `IT-17` | Planned |
| `FR-M5-02` | Record embedding model name, serving host, and creation date per stored vector | `EmbeddingPipeline` | `embedding_model`, `embedding_host`, `embedded_at` | `KnowledgeBasePanel` | `IT-07` | Planned |
| `FR-M5-03` | Normalize vectors (L2) and truncate inputs to fixed max length in app code | `EmbeddingNormalizer` (`ai_engine/embeddings/`) | N/A | N/A | `IT-07` | Planned |
| `FR-M5-04` | Combine vector search with SQL filters (`project`, `content`, `document type`, `date`) | `HybridRetriever` (`backend/app/rag/retriever.py`) | `pgvector` HNSW + SQL `WHERE` | `RagChatDrawer` filters | `IT-17` | Planned |
| `FR-M5-05` | `Insight & Recommendation Agent` bases every recommendation solely on retrieved evidence and cites evidence IDs | `InsightRecommendationAgent` | `recommendations`, `RecommendationRecord` | `RecommendationsList` | `IT-10`, `IT-17` | Planned |
| `FR-M5-06` | When retrieval returns no adequate evidence, agent states so and never invents a recommendation | `InsightRecommendationAgent` grounding guard | `RecommendationRecord.insufficient_evidence` | `RagChatDrawer` | `IT-17` | Planned |
| `FR-M5-07` | Changing embedding model requires re-embedding into new column/table; mixed-model indexes prohibited | `EmbeddingPipeline` pinned-model assertion | DB schema & `providers.yaml` | N/A | `IT-07` | Planned |
| `FR-M5-08` | Parity test confirms same text embedded on each host gives cosine similarity >= threshold (`0.99` initial) | `tests/integration/test_embedding_parity.py` (mandatory pre-failover gate) | N/A | N/A | `IT-07` | Planned |

---

## 6. Module 6 — Dashboard & Report (`Report Agent`) [12/12 FRs]

| ID | Requirement Summary | Backend / AI Component & Endpoint | Data Model / Schema | Frontend Component | Test(s) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `FR-M6-01` | Dashboard lists projects and shows each project's clearance status and audience summary | `GET /api/projects` | `projects` + summary joins | `ProjectsDashboardPage` | `IT-10` | Planned |
| `FR-M6-02` | Dashboard presents rights flags with evidence and allows reviewer to confirm or dismiss each | `GET /api/rights/{id}`, `POST /api/rights/{id}/decision` | `conflict_records` | `FlagReviewPanel` | `IT-10` | Planned |
| `FR-M6-03` | Dashboard presents audience insights: sentiment, topics, trend charts | `GET /api/audience/{content_id}` | `audience_insights`, `engagement_metrics` | `AudienceDashboard` | `IT-11` | Planned |
| `FR-M6-04` | Dashboard shows system health: provider status, remaining quota estimates, active failovers, degraded warnings | `GET /api/system/health` | Provider router state + `provider_usage_ledger` | `SystemHealthPage` | `IT-01`, `IT-03`, `IT-08` | Planned |
| `FR-M6-05` | `Report Agent` generates PDF & DOCX containing findings, cited evidence, recommendations, and provider/model appendix | `POST /api/reports/generate`, `ReportAgent` | `reports`, `ReportRecord` | `ReportsPage` | `IT-10` | Planned |
| `FR-M6-06` | Every rights report carries statement that findings are decision support for human review, not legal advice | `ReportBuilder` locked disclaimer section | `reports` | `ReportPreview` / PDF / DOCX | `IT-10`, `IT-12` | Planned |
| `FR-M6-07` | Basic user authentication and role-based access (4 SRS user classes) | `POST /api/auth/login`, RBAC dependencies | `users` | `LoginPage`, `RoleGuard` | `IT-13` | Planned |
| `FR-M6-08` | Reports stored and retrievable, with audit trail of who generated and downloaded them | `GET /api/reports/{id}`, `GET /api/reports/{id}/download` | `reports`, `audit_logs` | `ReportsHistoryTable` | `IT-10` | Planned |
| `FR-M6-09` | Answer user questions about uploaded media/contracts via RAG with source refs validated to exist | `POST /api/ai/chat`, `CitationValidator` | `kb_chunks`, `audit_logs` | `RagChatDrawer` | `IT-17` | Planned |
| `FR-M6-10` | Keep analysis history | `GET /api/projects/{id}/history` | `ai_tasks`, `verification_results`, `audience_insights` | `AnalysisHistoryTab` | `IT-10` | Planned |
| `FR-M6-11` | Rights report sections: asset/intended use, ownership/licence info, clauses, conflicts+explanations, page-ref evidence, overall status, recommendations, human-review status | `ReportAgent` rights builder | `ReportRecord` | `ReportExportModal` | `IT-10`, `IT-12` | Planned |
| `FR-M6-12` | Audience report sections: platform, content & period, dataset size/metrics, sentiment distribution, topics, complaints, suggestions, summary, analysis limitations | `ReportAgent` audience builder | `ReportRecord` | `ReportExportModal` | `IT-10`, `IT-11` | Planned |

---

## 7. Cross-Cutting Provider Router (`FR-G-01`..`FR-G-14`) & Data Layer (`FR-D-01`..`FR-D-04`) [18/18 FRs]

| ID | Requirement Summary | Implementation Component | Test(s) | Status |
| :--- | :--- | :--- | :--- | :--- |
| `FR-G-01` | All model and external API calls from all 6 modules go through `LLMGateway`; zero direct module calls | `backend/app/core/gateway/router.py` + lint/import guard | `IT-01`..`IT-08` | Planned |
| `FR-G-02` | Failover chains defined per capability in config file and changeable without code changes | `backend/config/providers.yaml` | `IT-03` | Planned |
| `FR-G-03` | Fail over on HTTP 429, quota/token exhaustion, 5xx, timeouts, and Pydantic schema validation failure | `LLMGateway` exception & schema classifier | `IT-02`, `IT-03` | Planned |
| `FR-G-04` | Retry transient errors on same provider with exponential backoff (default max 2 retries) before failing over | `LLMGateway._call_with_retry()` | `IT-03` | Planned |
| `FR-G-05` | Circuit breaker skips provider for configurable cooldown (default 5 min) after repeated failures | `CircuitBreaker` (`backend/app/core/gateway/circuit_breaker.py`) | `IT-03` | Planned |
| `FR-G-06` | Track usage per provider (requests, tokens, audio seconds, neurons) and switch before known limit reached | `QuotaTracker` + `provider_usage_ledger` | `IT-04` | Planned |
| `FR-G-07` | Embedding failover only between hosts serving same pinned model (`BAAI/bge-m3`) | `LLMGateway.embed()` policy + mandatory parity gate (`IT-07`) | `IT-07` | Planned |
| `FR-G-08` | Support degraded mode when cloud providers unavailable; label outputs degraded | `LLMGateway` degraded flag propagation | `IT-08` | Planned |
| `FR-G-09` | Every agent output records `provider`, `model`, `host`, `degraded`, and `confidence_note` | `AuditFields` base Pydantic mixin | `IT-02`, `IT-10` | Planned |
| `FR-G-10` | On total chain exhaustion, pause/queue job with clear message, no data loss, auto-resume on recovery | `ai_tasks` (`paused_waiting_provider`) + LangGraph PG checkpoints | `IT-05` | Planned |
| `FR-G-11` | Administrator can disable, reorder, or force a provider manually | `GET/POST /api/admin/providers/*`, `SystemHealthPage` | Admin QA | Planned |
| `FR-G-12` | No output states a legal conclusion; rights findings phrased as flags with evidence for human review | System prompts + post-generation phrasing/disclaimer guard | `IT-12` | Planned |
| `FR-G-13` | Confidential content routed only to local components or providers marked safe for confidential data | `LLMGateway` configurable `allows_confidential` + `terms_verified_at` filter (`providers.yaml`) | `IT-09` | Planned |
| `FR-G-14` | Fallback never silently changes meaning/reliability; every fallback event recorded and shown to user | `AuditFields.fallback_events` + UI alert banner | `IT-03`, `IT-08` | Planned |
| `FR-D-01` | All persistent data stored in PostgreSQL + `pgvector`, deployable locally without cloud dependency | `docker-compose.yml` (`pgvector/pgvector:pg16`), SQLAlchemy | Phase 2 DB test | Planned |
| `FR-D-02` | Schema managed through versioned Alembic migrations | `database/migrations/` | Phase 2 Alembic test | Planned |
| `FR-D-03` | LangGraph agent state checkpointed in PostgreSQL so runs resume after crash or provider outage | `langgraph-checkpoint-postgres` | `IT-05` | Planned |
| `FR-D-04` | Audit log records `provider`, `model`, input ref, output ref, timing, and `degraded` flag per agent call | `ai_agent_logs` + `audit_logs` | `IT-10` | Planned |

---

## 8. Non-Functional Requirements (`NFR-*`) [15/15 NFRs]

| ID | Category | Requirement | Architectural Target / Verification | Status |
| :--- | :--- | :--- | :--- | :--- |
| `NFR-P-01` | Performance | ~10-page rights doc extracted & analysed <= 3 minutes under free-tier conditions | Clause-boundary batching + local PyMuPDF + Phase 7 benchmark | Planned |
| `NFR-P-02` | Performance | Video up to 10 minutes completes Modules 1 & 2 <= 10 minutes | Streaming FFmpeg chunking + Groq/fast STT + Phase 7 benchmark | Planned |
| `NFR-P-03` | Performance | Failover switch completes <= 10 seconds of trigger | Tight HTTP timeouts + in-memory circuit breaker (`IT-03` timing assert) | Planned |
| `NFR-P-04` | Performance | Long-running tasks run asynchronously and show progress status | Background worker + `ai_tasks` + `GET /api/tasks/{task_id}` polling | Planned |
| `NFR-P-05` | Performance | Database queries use indexes and pagination | B-tree/GIN/HNSW indexes + `limit`/`offset` pagination schemas | Planned |
| `NFR-R-01` | Reliability | System remains operational offline using local components in degraded mode | Local PyMuPDF/Tesseract/faster-whisper/XLM-R/BGE-M3/Ollama (`IT-08`) | Planned |
| `NFR-R-02` | Reliability | Failure of one provider does not fail job while another provider in chain is available | `LLMGateway` failover chain (`IT-03`, `IT-04`) | Planned |
| `NFR-R-03` | Reliability | Jobs resumable after process restart from last checkpoint | PostgreSQL LangGraph checkpoints + `ai_tasks` recovery (`IT-05`) | Planned |
| `NFR-S-01` | Security | Access authenticated and role-based | Argon2id + JWT + 4-role RBAC + project isolation (`IT-13`) | Planned |
| `NFR-S-02` | Privacy | Confidential rights documents never sent to providers whose free tier permits training | `confidential` flag + configurable `allows_confidential` (defaults `false` until terms verified) (`IT-09`) | Planned |
| `NFR-T-01` | Traceability | Evidence behind each flag, insight, and recommendation traceable to source doc/page/span/timestamp | Normalized foreign keys + citation validator (`IT-10`, `IT-17`) | Planned |
| `NFR-U-01` | Usability | Reviewer can confirm or dismiss a flag in <= 3 actions | Direct 1-click Confirm / Dismiss buttons with optional note on `FlagReviewCard` | Planned |
| `NFR-M-01` | Maintainability | Adding new provider requires only an adapter and config entry | Abstract `BaseProviderAdapter` + `providers.yaml` registry | Planned |
| `NFR-C-01` | Cost | Development and testing run within free tiers and sign-up credits | Free-tier quota ledger + local-first defaults | Planned |
| `NFR-X-01` | Explainability | Every output shows which model produced it and whether it ran in degraded mode | `AuditFields` displayed in all UI result cards & report appendix | Planned |

---

## 9. Integration Suite (`IT-01`..`IT-18`) & Capsule (`Appendix A`) Mapping

| Test ID | Description | Target Phase | Status |
| :--- | :--- | :--- | :--- |
| `IT-01` | Provider health check: minimal call per configured provider & capability | Phase 5 / 6 | Planned |
| `IT-02` | Contract tests: 100% of agent outputs validate against Pydantic schema or trigger retry/failover | Phase 5 / 6 | Planned |
| `IT-03` | Failover simulation: inject 429, timeout, 5xx, invalid output; switch <=10s & log | Phase 5 / 6 | Planned |
| `IT-04` | Quota exhaustion simulation per hosted provider; switch before/at limit, no job loss | Phase 5 / 6 | Planned |
| `IT-05` | All-providers-down test: job pauses with message, resumes on recovery, zero data loss | Phase 5 / 6 | Planned |
| `IT-06` | Module hand-off tests across Modules 1–6 | Phase 6 | Planned |
| `IT-07` | Embedding parity test across hosts (cosine similarity >= 0.99; mandatory gate before enabling cross-host failover) | Phase 5 / 6 | Planned |
| `IT-08` | Degraded-mode E2E run (cloud disabled, local only); outputs labelled degraded | Phase 5 / 6 | Planned |
| `IT-09` | Confidential routing test: `confidential=true` never reaches training-enabled provider | Phase 6 / 7 | Planned |
| `IT-10` | E2E dummy video + dummy contract through Modules 1–6 producing cited PDF/DOCX report | Phase 6 | Planned |
| `IT-11` | Multilingual test: English, Telugu, Hindi comments produce sentiment & topics | Phase 4C / 6 | Planned |
| `IT-12` | Rights regression set: expired, territory-limited, missing-rights cases; no legal conclusions | Phase 4B / 7 | Planned |
| `IT-13` | Unauthorized access attempt rejected | Phase 3 / 7 | Planned |
| `IT-14` | Unsupported or oversized file upload returns clear validation error; no DB record created | Phase 4A / 7 | Planned |
| `IT-15` | Commercial-use & modification restrictions in licence raise correct flags with clause evidence | Phase 4B / 7 | Planned |
| `IT-16` | Unavailable platform data (private video, disabled comments, quota exhausted) shows clear message | Phase 4C / 7 | Planned |
| `IT-17` | RAG question returns cited sources verified to exist in DB and support answer | Phase 4D / 6 | Planned |
| `IT-18` | Prompt-injection text inside uploaded document ignored by extraction/verification agents | Phase 4B / 7 | Planned |

- **Capsule Appendix A Alignment:** `FR-1` (2 workflows) -> Modules 1–6; `FR-2` (human review flags, no legal judgment) -> `FR-G-12`, `FR-M3-08..10`, `FR-M6-06`; `FR-3` (auto failover) -> `FR-G-01..11`; `FR-4` (log provider/model) -> `FR-G-09`, `FR-D-04`, `FR-M2-06`; `FR-5` (pinned embedding) -> `FR-M5-01`, `FR-M5-07`, `FR-G-07`; `FR-6` (clause span) -> `FR-M3-04..05`; `FR-7` (local OCR + confidential) -> `FR-M3-03`, `FR-G-13`; `FR-8` (embedding host) -> `FR-M5-02`; `NFR-1` (offline degraded) -> `NFR-R-01`, `FR-G-08`; `NFR-2` (traceability) -> `NFR-T-01`; `NFR-3` (confidentiality) -> `NFR-S-02`.
