# MediaGuard AI release validation

This update covers the seven improvement phases. Use this guide for the current release in preference to historical status reports.

| Phase | Implemented scope | Backend / frontend tests |
| --- | --- | --- |
| 1 | Detect stale rights evidence after edits and exclude superseded results from release decisions | 94 / 50 |
| 2 | Local RapidOCR, offline sentiment fixtures and local model fallback handling | 96 / 50 |
| 3 | Media processing leases, progress, cancellation, retries and recovery | 97 / 50 |
| 4 | Audience snapshot comparisons, dated trends and engagement metrics | 97 / 51 |
| 5 | Rights timeline, expiry watch, side-by-side contracts, shared-word suggestions and multilingual report checks | 98 / 52 |
| 6 | Profile name, password recovery, summary sharing, review notes, usage estimates and audit search | 99 / 54 |
| 7 | Deployment configuration, readiness, migration replay, PostgreSQL DDL compilation and upload concurrency | 104 / 54 |

## Offline verification

Use Python 3.12 and Node 24. Install backend/requirements-dev.txt and backend/requirements-ai.txt into a virtual environment and run npm ci under frontend before disconnecting. Keep production credentials out of test settings.

From backend, run `python -m ruff check app tests` and `python -m pytest tests -q`. From frontend, run `npm test`, `npm run lint` and `npm run build`. Check for skipped optional OCR tests on installations without RapidOCR.

The accuracy fixtures cover a synthetic English scan and a small English, Hindi and Telugu sentiment set. They do not measure production accuracy. Whisper requires cached model weights. Cloud inference, live YouTube, Brevo and local speech inference were not validated. Recovery and verification need a configured Brevo key and sender. Delivery is mocked in tests.

Media processing has durable job recovery. Other operations can still occupy an HTTP request. Reviewers see only the project name, clearance, open flag count and sentiment from Profile. Each reviewer can save one note. Revocation removes that note. Contract suggestions use shared terms and require manual confirmation. Report checks cover font embedding and text preservation. Review real PDF layouts for each script before distribution. Admin token estimates use operator-entered blended rates and exclude non-token fees.

## Production rehearsal

Use a staging copy first. Back up PostgreSQL and storage together, and check restoration before upgrading an existing installation. Keep the previous application images and a matching backup for rollback.

1. Copy .env.example to .env on the deployment host. Set a unique URL-safe POSTGRES_PASSWORD, an independent random JWT_SECRET_KEY of at least 32 characters, and CORS_ORIGINS with the HTTPS frontend origin. Configure mail and approved providers. Keep these values private. Existing PostgreSQL volumes must already use the selected credentials.
2. From the project root run `docker compose -f docker-compose.yml -f docker-compose.production.yml config --quiet`, then `docker compose -f docker-compose.yml -f docker-compose.production.yml up -d --build --wait`. Builds need image and dependency access or a prepared cache. Compose runs Alembic before the API starts. For a standalone backend run `alembic -c ../database/alembic.ini upgrade head` from backend with the correct SYNC_DATABASE_URL.
3. Run `python docker/smoke.py` from the project root to check the revision, vector extension, HNSW indexes, readiness, production health response and frontend proxy. This script requires a running Docker stack. Only SQLite migration replay, dialect compilation, YAML checks and local HTTP tests ran during offline development.
4. Terminate HTTPS at a trusted reverse proxy forwarding to 127.0.0.1 on port 5173. Keep the database, Redis, model server and backend ports private. Apply request limits for auth and uploads. Check disk capacity, retention, log access, backups and dependency scans before exposing customer data.
5. Rehearse verified sign-in, code recovery, an authorized media upload, rights review, audience import, report download, summary revocation and a worker restart. Verify provider availability separately. Readiness checks storage, schema and database connectivity. The upload test uses four synthetic streams at the storage layer, three at 16 MiB and one a byte over the limit. Run full HTTP load testing against the target infrastructure before sizing production.
