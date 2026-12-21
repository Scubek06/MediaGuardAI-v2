# MediaGuardAI Frontend

React 19 + TypeScript + Vite application for the MediaGuardAI workspace.

## Development

```powershell
Set-Location C:\MediaGuard_AI_Frontend\frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5174
```

The API base URL defaults to `http://localhost:8000/api`. Override it only through
`VITE_API_BASE_URL` in a local `.env` file. Do not commit credentials or secret values.

## Checks

```powershell
npm.cmd test
npm.cmd run lint
npx.cmd tsc -b
npm.cmd run build
```

## API integration

The frontend uses the existing FastAPI contracts in `backend/app/api/routes`:

- `/auth/*` for authentication and session restoration
- `/projects/*` for project workspaces
- `/media/*` and `/reference-assets/*` for media and reference assets
- `/contracts/*` for contract extraction and review
- `/rights/*` for rights verification and conflict decisions
- `/audience/*` for audience datasets and insights
- `/kb/*` and `/ai/chat` for knowledge retrieval
- `/reports/*` for report generation and downloads
- `/admin/*` for protected administrator workflows
- `/system/health` for platform status

The frontend does not add or simulate backend endpoints. Network and HTTP errors are
displayed to the user; successful states only appear after a real API response.

## Known backend dependencies

- Project editing and project deletion require backend endpoints that are not currently implemented.
- Profile editing and account recovery require backend support that is not currently exposed.
- Media deletion requires backend support and is not offered.
- Report formats are limited to backend-supported PDF and DOCX exports.
- YouTube audience imports require the backend YouTube API configuration.
- Provider quality and availability vary by deployed provider credentials.
- Audience history currently returns the latest analysis per content item; server-side date/source
  filters, historical re-analysis trends and aggregate engagement totals are not part of the
  response contract. Current source/date filters are limited to records already loaded.
- Rights verification history returns result summaries and flags with evidence references. A
  flag decision confirms or dismisses a finding; it does not represent a legal resolution or
  publishing clearance.
- Contract clause confirmation/correction is a human review action. Extracted clauses remain
  analysis for review and must not be presented as legal validation.
- Cross-module links are shown only when the API response supplies corresponding project,
  contract, clause or media identifiers. Rich project-level relationships and activity remain
  dependent on backend history data.
- Report responses include a report ID, project ID, aggregate summary, and audit metadata, but do
  not currently identify the specific verification or audience analysis IDs included in a report.
  The report screen displays the available trace fields and documents that gap.
- Knowledge Base citations can navigate to a contract clause when contract and clause metadata
  are returned, or to an audience analysis when its `content_id` is returned. Other source types
  remain citations only until the backend exposes a stable navigable relationship.
- Media and rights screens pass selected asset IDs through project-local navigation state; this
  selects an existing asset but does not create or imply a relationship beyond the returned ID.
