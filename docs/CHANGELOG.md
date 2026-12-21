# MediaGuard AI — Changelog

All notable project planning, architecture, implementation, and verification changes are recorded here chronologically.

---

## [Phase 0 — Validation & Baseline] - 2026-12-15

- Revalidated the workspace and corrected the Phase 0 record: SRS UI proposal is Streamlit, React remains pending `DL-001`; Docker Compose CLI is installed but no Compose project file exists; provider claims remain unverified pending `OI-9`.
- Recorded actual baseline checks: backend 8 tests and Ruff passed from `backend\`; frontend lint/build passed; root-level pytest invocation has an import-path failure.

## [Phase 1 — Application Foundation] - 2026-12-15

- Applied approved architecture decisions: React/Vite frontend, PostgreSQL/pgvector, optional Redis broker with durable PostgreSQL state, SRS agent pairing, and swappable document extraction.
- Replaced the Vite starter screen with a responsive MediaGuard dashboard shell and typed backend health integration.
- Verified backend tests/Ruff and frontend lint/build; Phase 1 is complete and awaiting approval before Phase 2.

### Added
- Created authoritative Phase 0 architecture and planning suite under `docs/` (with synchronized root copies):
  - `docs/MASTER_DEVELOPMENT_PLAN.md`
  - `docs/REQUIREMENT_TRACEABILITY.md` (94 SRS requirements: 79 FRs + 15 NFRs, 18 ITs, 11 Capsule items)
  - `docs/ARCHITECTURE.md` (6-stage pipeline, `LLMGateway`, PostgreSQL+`pgvector` ERD, REST API surface, security controls)
  - `docs/IMPLEMENTATION_STATUS.md`
  - `docs/DECISION_LOG.md` (`DL-001`..`DL-011`)
  - `docs/RISK_REGISTER.md` (`R-01`..`R-13`, `TECH-01`..`TECH-05`)
  - `docs/CHANGELOG.md`

### Verified & Corrected
- Verified `docker compose version` returns `Docker Compose version v5.8.1` (when host `.docker` CLI-plugin directory is accessible).
- Verified host hardware resources (`8 CPU cores`, `15.41 GB total RAM / ~6.00 GB available RAM`, `328.85 GB free on D:\`).
- Verified `backend/.venv` (`Python 3.12.10`, foundation packages, `pip check` clean) and `frontend/` (`React 19.3.1`, `TypeScript 6.0.3`, `Vite 8.4.3`, `ESLint 10.17.0`, `npm.cmd run lint` & `npm.cmd run build` clean).
- Made provider confidentiality eligibility configurable (`allows_confidential` + terms verification metadata in `providers.yaml`) rather than hardcoded.
- Added mandatory `IT-07` BGE-M3 model compatibility & parity gate prior to enabling cross-host embedding failover.
- Classified provider costs into local free software, recurring free-tier allowances, one-time expiring credits, and out-of-scope paid usage.
- Aligned Master Directive Phases 0–8 cleanly with SRS Section 12 Phases 1–8 without duplicate phase mappings.
