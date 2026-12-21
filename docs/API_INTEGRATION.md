# Frontend API Integration Notes

## Traceability contracts

### Reports

`POST /api/reports/generate`, `GET /api/reports`, and
`GET /api/reports/{report_id}` use the same `ReportResponse`. It includes:

- `project_id`, `id`, `task_id`, `task_ids`, and `status`
- source media, contract, rights verification result/request, and audience analysis IDs
- `rag_source_ids` and `rag_sources` with chunk, source, content, and clause IDs

The report's `summary_json.traceability` is a persisted snapshot assembled from rows
belonging to the requested project. RAG references are included only when their cited chunk
still exists in that project. Existing reports without the snapshot serialize with empty
reference arrays and a completed status.

Report generation remains an HTTP request that completes synchronously. A
`report_generation` task is persisted before file generation; successful reports return its
ID. If generation fails, the task is marked failed and is available through project history
or `GET /api/tasks/{task_id}`, while no report is presented as completed.

### Task polling

`GET /api/tasks/{task_id}` and task entries in `GET /api/projects/{project_id}/history`
retain the persisted `status` and add a normalized `workflow_status`:

`pending`, `processing`, `completed`, `failed`, `degraded`, or `requires_human_review`.

The task response also exposes project-scoped source identifiers (`source_asset_id`,
`contract_id`, `content_id`, `verification_id`, `analysis_id`, `report_id`, `source_ids`, and
`source_references`). `result_payload` is restricted to public status and reference fields;
task input, prompts, and arbitrary internal result data are not returned.

### RAG citations

Each cited source retains its `chunk_id`, `source_type`, `source_id`, `content_id`, and
metadata, and adds `project_id` plus a `source_reference` object. Contract-clause citations
include `clause_id` when the indexed chunk contains that source metadata. Citation IDs are
selected from retrieved KB chunks; the API does not construct citations from model-generated
identifiers.

## CORS

The default allowlist includes `http://localhost:5173`, `http://127.0.0.1:5173`,
`http://localhost:5174`, and `http://127.0.0.1:5174`. `CORS_ORIGINS` may override the list
using either a JSON array or comma-separated origins. Wildcard origins are rejected because
credentialed requests are enabled.

## Confirmed remaining backend dependencies

- Project and media listing/detail/upload/processing routes exist, but project/media
  deletion and media metadata editing routes are not present.
- `GET /api/kb/chunks` and `POST /api/kb/index` exist. There is no separate asynchronous
  indexing task lifecycle or cancellation endpoint; contract/media/audience indexing is
  invoked by their existing workflows.
- Audience list/detail routes return the latest insight per content item. A historical
  analysis query/filter API and a complete persisted historical-analysis ingestion workflow
  are still needed for trend history.
- Report list/detail/download routes exist, but report type/status filtering is not
  supported. Generation is synchronous; the task record is primarily traceability and
  failure/status visibility.
- `/api/auth/me` is read-only. Profile updates and account recovery/password-reset APIs are
  not present.
- Admin audit logs support `limit`/`offset`; action, resource, user, and date filters are
  not supported.
- Task progress is persisted and pollable, but task cancellation is not available. Current
  task `status` values remain unchanged for compatibility; clients should use
  `workflow_status` for the common workflow state.
- KB indexing currently covers reviewed contract clauses, media transcripts, and audience
  insights. Rights-verification evidence is not automatically indexed as a separate source
  category.

Core project/media/contract/verification/audience relationships continue to use existing
database records. Report source identifiers are a validated JSON snapshot rather than
foreign-key rows, avoiding a duplicate relationship table while preserving the report's
generation-time provenance.

The `0005_project_audience_traceability` migration adds the pending audience-history table
and project/contract columns already represented in the ORM. Report provenance itself uses
the existing JSON report summary and requires no additional relation table.
