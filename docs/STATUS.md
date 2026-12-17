# Status

## Current

- Milestone: **M10 — Security hardening** (next; backlog below, from the prod E2E and security check of 2026-12-16)
- Items 1–11 merged (#29–#38), item 13 in this PR. Next: item 12 (zero-downtime deploys), the last item of M10 (checkpoint).
- M7 done and deployed; DeepSeek key rotated 2026-12-16.

## Demo access (done)

Goal: friends sign in with any Google account and get 20 documents each. Decisions: Google OAuth (authorization code flow, no new deps: `google-auth` verifies the ID token, `httpx2` exchanges the code); IP limits rejected (NAT/VPN); full per-owner data isolation (user's choice), because today every logged-in user sees everything.
Stages (separate commits, user review before merge: changes module boundaries; documents now imports `identity.public`):
1. ✅ `identity`: Google login/callback, role `demo`, nullable `password_hash` + `google_sub`, quota as `users.documents_uploaded` (no separate table), `DEMO_DOCUMENT_QUOTA=20` on upload (403, duplicates free), login button + remaining counter in the dropzone. Details in ARCHITECTURE "Identity". Checked locally up to Google's account chooser; a real sign-in needs the user.
2. ✅ Isolation: `owner_id` on documents and counterparties (null = organization), visibility through `documents.public`, dedup/registry/history per owner, demo documents never exported. Details in ARCHITECTURE "Data ownership". Admins reviewing a demo document get the organization's registry in the picker; the link is kept but not learned.
3. ✅ Admin-only (403 for `demo`): export, mailboxes, Telegram, evals, extraction settings; UI hides them; analytics and SSE scoped by owner. Local test user `demo-check@example.com` (role demo) exists in the dev DB.
4. ✅ Global daily cap `DEMO_DAILY_DOCUMENT_LIMIT=200` new demo documents per UTC day (all demo users together), 429 on upload; counts documents, not LLM calls (one document = 1–2 calls). Details in ARCHITECTURE "Identity".
State: Google Cloud OAuth client is created; `GOOGLE_CLIENT_ID/SECRET` are in local `src/backend/.env` (plus `GOOGLE_REDIRECT_URI=http://localhost:5173/...`, because local `APP_BASE_URL` is `paperwise.localhost`) and in `/opt/paperwise/.env` on the VM (prod derives the redirect from `APP_BASE_URL`, compose passes `.env` through). Redirect URIs: `https://vashsait.duckdns.org/api/auth/google/callback`, `http://localhost:5173/api/auth/google/callback`. Consent screen must be set to In production (Publish app) so any account can sign in.

## Milestones

Each milestone ends with a user review checkpoint.

### M0 — Project setup ✅
- [x] Git repository, `CLAUDE.md`, `docs/ARCHITECTURE.md`, `docs/STATUS.md`

### M1 — Scaffold ✅
- [x] Backend: uv project, FastAPI app, settings, structlog, health endpoint, ruff/mypy/pytest config
- [x] Docker Compose: Postgres, Redis, SeaweedFS (S3)
- [x] SQLAlchemy async + Alembic, schema per module
- [x] Outbox + arq worker + event dispatch with idempotent consumers
- [x] Tooling: import-linter contracts (tested), pre-commit (ruff, mypy, import-linter, hygiene hooks)
- [x] Test infra: pytest, pytest-asyncio, testcontainers (per-test transaction rollback)
- [x] Frontend: Vite + React + TS, Tailwind, shadcn/ui, TanStack Query/Router, orval client, Vitest; app shell with nav and API status; light/dark/system theme; i18n en/ru (react-i18next)

### M2 — Documents ✅
- [x] Upload, S3 storage, hash dedup
- [x] List / get / file endpoints, `documents.public.get_document`
- [x] Status transition table + `change_status()` (consumers are added with each event in M3+)
- [x] SSE stream of status updates (Postgres `LISTEN/NOTIFY`)
- [x] Frontend: Inbox (upload, Ctrl+V paste + live list), Documents table

### M3 — Extraction ✅
- [x] `LLMProvider` port + DeepSeek adapter
- [x] PDF text layer / page images (PyMuPDF)
- [x] Classification + invoice schema + extraction slice
- [x] Rerun extraction (API + button in the documents table), give-up → `ExtractionFailed`, LLM cost

### M4 — Validation & counterparties ✅
- [x] Validation rules (totals, VAT, tax ID checksum, dates, duplicates, amount anomalies), `GET /api/documents/{id}/issues`
- [x] Routing decision (auto / review), per-currency auto-approval limit; minimal review module
- [x] Counterparties CRUD + fuzzy match + learn from approvals

### M5 — Review & identity ✅
- [x] Review queue, approve with corrections, reject; `GET /api/documents/{id}/extraction`
- [x] Auth: login/logout/me, JWT in httpOnly cookie; frontend Login page, route guard, sign out
- [x] Frontend: Review queue + Review screen (PDF + form + issues)
- [x] Frontend: Counterparties (registry, create/edit/delete, approved documents history)

### M6 — Export & channels ✅
- [x] Export module: targets CRUD, jobs, webhook delivery (HMAC), retry, `EXPORTED` status
- [x] Frontend: export targets settings, export jobs list with retry
- [x] XLSX/CSV download of approved invoices
- [x] Google Sheets target
- [x] Telegram bot: chat linking, intake, notifications; document page
- Mailbox polling (IMAP) deferred to M8 (user decision)

### M7 — Evals & analytics ✅
- [x] Synthetic invoice generator (Jinja2, WeasyPrint, Faker, Augraphy)
- [x] Eval CLI + results stored in DB (`python -m app.eval`, `evals` module, `GET /api/evals/runs*`)
- [x] Analytics projection + dashboard (`GET /api/analytics/summary`, `/dashboard`)
- [x] Frontend: Evals screens (`/evals` runs list, `/evals/$runId`, `/evals/compare`)

### M8 — Post-MVP
- [x] GitHub repo (public `SubochArtem/paperwise`, HTTPS remote), CI: workflow written in `.github/workflows/ci.yml` (backend, frontend, evals jobs); quick eval in CI not added (needs `DEEPSEEK_API_KEY` secret)
- [x] CD to Azure VM on merge to `main` (live at https://vashsait.duckdns.org, first deploy done): Dockerfiles, `src/deploy/docker-compose.prod.yml`, Caddyfile and `.github/workflows/deploy.yml` written; VM bootstrapped, secrets copied from the local `.env`, admin `admin@paperwise.local` created. The local bot and the server bot share one Telegram token: run only one at a time
- [x] Supplier memory (few-shot from approved documents)
- [x] More document types (act, UPD, waybill)
- [x] Contract analysis (user's choices: basic field set, rules + LLM risk flags, new `contracts` module, contract screen, review of risky contracts, invoice ↔ contract checks, expiry reminders)
  - [x] Extraction: `contract` doc type, `Contract` schema, second call with `contract-v1`
  - [x] `contracts` module: rules, `ContractAnalyzed`, routing through review (`doc_type` on approvals), registry
  - [x] Contract screen + review form (`/contracts`, contract editor in review)
  - [x] Invoice ↔ contract validation rules (`no_contract`, `contract_not_in_force`, currency, buyer, cumulative price; details in ARCHITECTURE "Validation rules")
  - [x] Expiry reminders in Telegram (daily job at 06:00 UTC, 30/7/1 days, organization's non-renewing contracts; details in ARCHITECTURE "Contracts")
  - [x] Contract eval set (generator, runner, `contract-v2` prompt)
  - [x] Invoice → contract reference: `contract_number` / `contract_date` extracted (`documents-v5`), checked against the referenced contract
  - [x] Real contract set (`src/evals/data/real-contracts`, 12 contracts) and `contract-v3`
- [x] Mailbox polling (IMAP): mailboxes managed in the UI (stored in DB), mailbox opened read-only, last processed UID tracked in DB, history not imported on first start

### M9 — Self-service for demo users
Goal (user request): non-admin users get their own dashboard without prices and with the remaining quota, link one Telegram account and one mailbox, export to their own Google Sheet; bot messages go only to the document's owner. Ends with a user review (changes ownership rules).
- [x] Dashboard: costs hidden from demo users (summary + extraction API return null), remaining-quota tile
- [x] Notifications only to owners: demo documents → their owner, organization documents → staff (`identity.public.active_staff_ids`)
- [x] Telegram for demo users: link one chat, intake owned by the user (`documents.public.receive_user_document`: quota + daily limit, reused by email); Settings visible to demo users with personal sections only
- [x] One mailbox per demo user (owner on mailboxes, quota, public host + ports 993/143, public-only IMAP connect)
- [x] One Google Sheets target per demo user (owner on targets, jobs/retry/download scoped, another owner's spreadsheet refused); Exports page visible to demo users
- [x] Personal API keys: Bearer auth on every protected route, keys in Settings for every role, Swagger at `/api/docs` (details in ARCHITECTURE "Identity")
- [x] API polish: uploads with a key have source `api`, `GET /api/quota`, `GET /api/documents?source=&updated_since=`, guide page `/developers` (en/ru) linked from API keys
- [x] Telegram: outcomes (approved/rejected) of API documents go to the key owner; per-user muted message kinds in Settings (`PUT /api/telegram/preferences`)
- [x] Fix: Google sign-in button missing on the login page right after sign-out (`clearSession` keeps public `auth/options`)

### M10 — Security hardening
Source: E2E + attack run on prod (2026-12-16) with admin and two demo API keys (`PROD_ADMIN_API_KEY`, `PROD_DEMO_API_KEY_A/B` in local `src/backend/.env`). Held up: ~170 cross-owner id probes (read and write) all 403/404; lists, filters, CSV, SSE scoped; forged JWT (`alg:none`, weak HS256) and junk Bearer rejected; HTML/SVG/GIF uploads 415, >20 MB 413; XSS filename rendered as text, file served `application/pdf` + `nosniff`; IMAP connect-time guard blocks `127.1`, `localtest.me`, `nip.io`, octal; only 22/80/443 open, SSH keys only, GlitchTip sign-up closed. Pipeline, UI review/approve, Sheets export, IMAP intake all worked end to end.
Fix, in priority order (✔ = reproduced on prod):
- [x] 1. Keys get `403 browser_session_required` on Telegram link code, export target and mailbox create/update (and key management); `/developers` updated.
- [x] 2. `EXTRACTION_MAX_ATTEMPTS=3` extraction rows per document (first run included), then `409 rerun_limit_reached` (UI says so); page text clipped to 12,000 chars. Reruns are not counted against the demo quota (the cap bounds them).
- [x] 3. Caddy `request_body { max_size 25MB }` on `/api/*`; checked locally: 30 MB → 413 (also chunked), 20 MB passes.
- [x] 4. Login throttling in Redis: 30 attempts per IP and 10 failures per email per 15 min → `429 too_many_login_attempts` before argon2 (UI says so); uvicorn takes the client IP from Caddy's `X-Forwarded-For`. Checked locally with real Redis. Not done: IPv6 /64 grouping (the VM has no public IPv6).
- [x] 5. IMAP polling is bounded per mailbox: 45 s deadline (a timer shuts the socket down), messages over 30 MB skipped by `RFC822.SIZE` before download, 40 MB per poll, every byte counted (a lying server fails only its own poll); mailboxes polled 3 at a time, no overlapping runs. Checked with a scripted IMAP server in tests (trickle, huge literal) and TLS against `imap.gmail.com`.
- [x] 6. Approve checks the linked `counterparty_id` is visible to the reviewer (422 `Counterparty not found`) through review's `CounterpartyAccess` port; counterparty history and supplier memory list only documents of the registry's owner. Checked locally against the real API.
- [x] 7. `is_public_ip` refuses `168.63.129.16` (Azure WireServer) via `BLOCKED_NETWORKS` in `shared/network.py`, also when embedded in IPv4-mapped, NAT64 (`64:ff9b::/96`, Python counts it global) or IPv4-compatible IPv6. Covers IMAP and webhooks.
- [x] 8. A demo user's spreadsheet must be owned in Drive by their Google account (`files.get?fields=owners`, 422 `spreadsheet_not_owned`), checked on create and update; saves of one spreadsheet id take an advisory lock (closes the in-use TOCTOU). Needs the Drive API enabled in the service account's GCP project (shared by dev and prod). Existing demo targets are not re-checked.
- [x] 9. Caddy security headers: HSTS, `nosniff`, `Referrer-Policy`, `Permissions-Policy`; SPA CSP with `frame-ancestors 'none'`, API `frame-ancestors 'self'` (document iframe). Checked locally through Caddy: all pages, PDF preview, SSE, no CSP violations. After deploy: check headers on prod with `curl -I`.
- [x] 10. `users.session_version` is carried in the JWT as `ver`; logout and `set-password` bump it, so every session of the user ends on all devices (decision: logout is always "everywhere", no per-device logout). Tokens without `ver` are rejected, so everyone signs in again once after deploy. Checked locally: after logout in one cookie jar, a second jar's cookie gets 401.
- [x] 11. Google sign-in links a verified email only to a `demo` account; a staff email redirects to `/login?error=google_password` (UI: sign in with your password). Accounts linked earlier keep working (prod had none: checked 2026-12-17).
- [ ] 12. Deploys are not zero-downtime (TLS EOF and 502 for a few seconds during `docker compose up`). Low priority.
- [x] 13. UX: demo users get a dashboard subtitle without cost; export targets say up front (description and delete confirm) that a target with exports can only be disabled; review queue and counterparty history format amounts with `formatAmount` (moved to `lib/format.ts`).
- Telegram flow on prod not yet checked by the user (link, intake, review notification, outcome, muted kinds).
- Leftovers of the run on prod: demo A has 3 and demo B 4 test documents (quota used), the org has an auto-approved contract `00004.pdf` and a rejected test invoice `00081.pdf`, B has a disabled target "E2E-sheet B (disabled)" on the dev test spreadsheet (one row written there).

## Decisions

- Python backend (FastAPI), React + TS frontend; no n8n.
- CI (backend tests) and Deploy (image builds) log in to Docker Hub (`DOCKERHUB_USERNAME`/`DOCKERHUB_TOKEN` repo secrets, read-only token): anonymous pulls hit the 429 rate limit on shared runners.
- API keys: opaque random keys hashed with SHA-256 (not JWT, so they can be revoked), no scopes or expiry yet; managed only from a browser session.
- Modular monolith, vertical slices, no repositories, outbox events.
- LLM: DeepSeek (V4.1 Flash, vision-capable) behind `LLMProvider`; verify exact model id in the DeepSeek console.
- Merge regular features without review; review at checkpoints.
- Python 3.14 (installed locally); backend is a flat `app/` package, not an installable lib (`tool.uv.package = false`).
- File storage: SeaweedFS instead of MinIO (MinIO images are no longer published on Docker Hub).
- Local infra credentials are dev-only defaults committed in `src/deploy`; production gets its own secrets.
- Outbox dispatch: arq cron every second → one job per consumer; idempotency via `shared.processed_events`. No ordering guarantee.
- `testcontainers[redis]` conflicts with arq (redis<6); tests start Redis via generic `DockerContainer`.
- Import contracts use wildcards over `app.modules.*`, so new modules are covered automatically; cycles are checked only for sync deps (`events` imports are excluded).
- pre-commit config lives at the repo root; hooks `cd src/backend && uv run ...`; tests are not in pre-commit (need Docker).
- Frontend: npm; TypeScript pinned to 6.0 (typescript-eslint does not support TS 7); generated `routeTree.gen.ts` and `src/api/generated/` are committed; FastAPI operation id = route function name.
- Theme via Tailwind `dark` class + shadcn variables; i18n via react-i18next with typed TS dictionaries (en default, ru); every UI string goes through `t()`.
- Intake: `receive_document()` in `documents/features/upload_document.py` is the single entry for all channels (upload, Telegram, email). Duplicate file → existing document returned, no `DUPLICATE` status. Type from magic bytes; S3 keys content-addressed by sha256. Max upload size: `MAX_UPLOAD_BYTES` (20 MB).
- S3 client: aiobotocore (aioboto3 has no type stubs). `FileStorage` port lives in `documents/ports.py`; the app opens the S3 adapter in the lifespan and creates the bucket if missing. `SettingsDep` reads settings from `app.state`.
- Module slice tests build a bare `FastAPI()` with the module router (modules must not import `app.main`).
- Document read API: `GET /api/documents` (`status` repeatable filter, `limit` ≤ 200 / `offset`, newest first, returns `items` + `total`); `GET /api/documents/{id}` includes status history; `GET /api/documents/{id}/file` streams through the backend (no presigned URLs: works behind the Vite proxy and future cookie auth), `?download=true` for attachment. Paths use the `{id:uuid}` converter so `/documents/stream` will not collide.
- Shared response model `DocumentSummary` lives in `documents/schemas.py`; slice responses extend it.
- Status transitions: explicit table `domain.ALLOWED_TRANSITIONS`; forward skips allowed (unordered delivery), backward / repeated / from terminal (`rejected`, `exported`) are ignored and logged, not raised (a retry would not help). `FAILED` reachable only before review; from `FAILED` any pipeline status except `RECEIVED` (rerun). `change_status()` in `documents/features/change_status.py` locks the row (`FOR UPDATE`), writes `status_history`, does not commit.
- Live updates: Postgres `LISTEN/NOTIFY` (transactional, no Redis client in the API), one listener connection per API process; SSE via FastAPI's native `fastapi.sse`. The stream route is excluded from OpenAPI (orval rejects the OpenAPI 3.2 `itemSchema`); the payload contract is `DocumentStatusChanged` in `documents/notifications.py`.
- uvicorn must run with `--timeout-graceful-shutdown` (open SSE streams otherwise block shutdown and `--reload` forever); the forced cancel logs a traceback, which is expected.
- Frontend live updates: one `EventSource` for the whole app (`useDocumentStatusStream` in the root route); `status` patches cached `/api/documents` lists in place and refetches them (debounced 300 ms), `ready` (every reconnect) refetches. The Vite proxy does not buffer SSE (checked, ~40 ms).
- Documents page keeps the status filter and page in URL search params (`?status=[...]&page=N`), page size 25. Domain UI lives in `src/frontend/src/documents/`; route files stay thin, tests live outside `src/routes/` (the router plugin treats files there as routes).
- LLM: model id `deepseek-flash` (DeepSeek-V4.1-Flash, text + image input). Port `extraction.ports.LLMProvider.complete_json(LLMRequest) -> LLMResponse`; value types and `LLMError(retryable)` live in `shared/llm.py` because adapters may not import modules. JSON mode (`response_format=json_object`, no schema enforcement): parsing/validation is the caller's job. Thinking disabled by default (`LLM_THINKING`). Blank output / 429 / 5xx / connection → retryable; truncation (`finish_reason=length`) and 4xx → not. SDK keeps its own 2 quick retries on top of outbox retries. Cost is not computed by the adapter (next: LLM call logging).
- PDF → LLM input: `extraction/document_content.load_document_content()` decides per page (`domain.page_mode`): text layer with ≥ 50 non-space chars and ≤ 10% U+FFFD → text (`get_text(sort=False)`, content-stream order; `sort=True` merged right-aligned header blocks with neighbours, `to_markdown` was worse and 40× slower), otherwise JPEG render (220 dpi, longest side ≤ 2000 px). Every page is prefixed with `--- Page N of M ---`; PNG/JPEG uploads pass through as one page. Unreadable / encrypted / > `EXTRACTION_MAX_PAGES` (20) → `DocumentContentError` (not retryable). PyMuPDF 2.x pulls onnxruntime + numpy (~250 MB, mandatory); mypy uses `untyped_calls_exclude = ["pymupdf"]`. PyMuPDF is AGPL — fine for an internal service, revisit if distributed.
- Extraction flow: `DocumentReceived` → `extraction.start_extraction` publishes `ExtractionStarted` (new event, approved by the user) → `extraction.extract_document` (`ExtractDocument` handler object with LLM, storage, settings; built in `worker.build_registry`) → `ExtractionCompleted` / `ExtractionFailed`. documents: Started → `EXTRACTING`, Completed → `VALIDATING` + `doc_type`/`page_count` (written even if the transition is stale), Failed → `FAILED` with reason.
- Invoice schema (`extraction/schemas.py`): all fields optional, lenient (`extra=ignore`); amounts are `Decimal` with a normalizer for `1 250,50` / `1.250,50` / `20%`; net/vat/gross per line and totals. Dates must be ISO, otherwise the extraction fails. Classification and extraction in one call, prompt version `invoice-v2` (line fields only from the line's own row).
- `extraction.extractions`: one row per attempt, unique `(document_id, attempt)`, stores tokens (in/cached/out), latency, raw response, error; `cost` is nullable until the cost feature.
- extraction declares its own `FileStorage` port (`get` only); the S3 adapter satisfies both modules' ports. Worker opens DeepSeek + S3 in `startup` (AsyncExitStack); it fails fast without `DEEPSEEK_API_KEY`.
- Outbox give-up: `Consumer(on_give_up=...)` runs after the last failed try in a fresh transaction and claims `processed_events`; the worker logs and swallows give-up errors. `extraction.extract_document` gives up by recording a failed attempt and publishing `ExtractionFailed`.
- Rerun: `POST /api/documents/{id}/extraction/rerun` → `202`, `404`, or `409` unless the document is `FAILED`. `documents.public.start_rerun()` (a write through `public.py`, owned by documents) locks the row and moves `FAILED → EXTRACTING` in the request's transaction; this prevents double reruns (checked live: parallel requests → 202 + 409). `documents.public` re-exports `DocumentStatus` / `DocumentSource` via `__all__`.
- LLM cost: `extraction.domain.llm_cost(usage, TokenPrices)`, USD per million tokens from `LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_CACHED_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK`; cost is null unless all three are set; stored also for calls whose output failed validation.
- Validation: rules in `validation/domain.py`; severity `error` → decision `review`, `warning` → informational. Tolerances: 1 cent per line, `+0.5 cent × quantity` for quantity × price (rounded unit prices), 1 cent × line count for sums; quantity × price may match the gross amount (prices incl. VAT). Tax ID checksums: INN 10/12, UNP 9 digits; other formats are not checked. Old date (> 730 days) and due-before-issue are warnings. Anomaly: gross > 3× median of the supplier's last 20 totals in the same currency (needs ≥ 3), an error.
- Validation history (duplicates, anomalies) uses validation's own `validation_runs`, latest run per other document, minus rejected documents (`review.public.rejected_documents`).
- `extraction.public`: `get_extraction()` → `ExtractionResult` with the parsed `Invoice`; re-exports `DocType`, `Invoice`, `InvoiceLine`, `Party`.
- Routing (user decision): the review module exists from M4 with one consumer `review.route_document`; `auto` = approved by the `system` user (`approved_documents` + `DocumentApproved`), `review` = pending `review_tasks` + `ReviewRequired`. documents reacts to those two events, not to `ValidationCompleted`. `field_corrections`, `assigned_to` and `DocumentRejected` come in M5.
- Auto-approval limit (user decision): per-currency JSON map `AUTO_APPROVE_MAX_AMOUNT`; rules `amount_above_limit`, `no_amount_limit` (currency missing/unlisted while limits are set). Validation consumer is a handler object `ValidateDocument(amount_limits)`.
- `approved_documents.approved_by` is a string: `"system"` or, from M5, the user id (no FK across modules).
- Tests ignore the local `.env` (`conftest.py` clears `Settings.model_config["env_file"]`).
- Counterparties (user decisions): unknown supplier, tax ID mismatch and fuzzy name match are all errors → review; the registry learns aliases and missing tax IDs only from approvals. Matching: tax ID, then `difflib` similarity ≥ 0.85 over normalized names (legal forms, punctuation, word order ignored), whole registry scanned in Python. `ValidationCompleted.counterparty_id` → `validation_runs` / `approved_documents`. `review.public.get_approved_document()` exists.
- Ruff `RUF001` (confusable Cyrillic letters) is ignored project-wide: Cyrillic strings are real data.
- Review (details in ARCHITECTURE "Review"): approve takes the full invoice, corrections are a field diff; the matched counterparty is stored on the task and kept unless the reviewer sends `counterparty_id`; approved data is not revalidated; reviewer is `"anonymous"` until auth. `assigned_to` dropped from the plan (not needed for MVP).
- Auth: stateless HS256 JWT (PyJWT) in the httpOnly cookie `paperwise_session` (`Path=/api`, `SameSite=Lax`, `Secure` in production), TTL `AUTH_TOKEN_TTL_MINUTES` (12 h), no refresh; logout only deletes the cookie. Passwords: argon2id (argon2-cffi), hashed in a thread; unknown emails still cost one verify. Every request loads the user, so deactivating (`is_active`) ends sessions at once.
- `main.py` puts all module routers except identity under `Depends(identity.public.current_user)`; public: `/api/health`, `/api/auth/login`, `/api/auth/logout`. `tests/test_auth.py` calls every OpenAPI operation (+ the SSE stream) without a cookie and expects 401. Module slice tests use bare apps and are not authenticated; review tests override `current_user`.
- `AUTH_SECRET_KEY`: unset outside production falls back to a committed dev key; production refuses to start without ≥ 32 chars.
- Users: no sign-up or user API; `uv run python -m app.modules.identity.cli create-user EMAIL [--role admin|reviewer]` / `set-password EMAIL` (password from prompt or stdin). Roles are stored and returned by `/me` but not enforced yet. Reviewer id = user id string.
- Frontend auth: `src/auth/`; root `beforeLoad` loads `['auth','me']` (null on 401) and redirects guests to `/login?redirect=...` (same-origin paths only); any 401 while logged in clears the cache and redirects (`endExpiredSession`, wired in `createQueryClient`). The SSE stream opens only inside the authenticated shell.
- All module schemas are created by the first migration; module tables set `__table_args__ = {"schema": "<module>"}`. Shared fixtures live in `src/backend/conftest.py`.

- Counterparties UI (`src/frontend/src/counterparties/`): `/counterparties` (search `?q=` + `?page=`), `/counterparties/new`, `/counterparties/$id` (form: name, tax ID, aliases one per line; delete via `window.confirm`; history of approved documents with auto/after-review mark, file opens in a new tab). History = `review.approved_documents` by `counterparty_id` (`review.public.approved_documents_for_counterparty`); counterparties now also reads `documents.public`. The review screen's counterparty name opens its page in a new tab. No live updates on these pages (refetch on mount/focus).
- Review UI (`src/frontend/src/review/`): `/review` queue (tabs pending/approved/rejected in `?status=`, pending is the default), `/review/$reviewId` workspace: PDF in an iframe (`#view=FitH&navpanes=0`) or `<img>`, issues, counterparty picker, editable invoice. Form state is strings; blank → null on submit; amounts are sent as typed strings, the backend parses them; 422 `loc` paths highlight fields. Issue paths on a group (`supplier`, `lines[0]`) highlight its first field; an edited field drops its validation highlight. After approve/reject the next pending review opens, else the queue. Counterparty: untouched → `counterparty_id` omitted (keeps the match), unlink → `null`. Completed reviews are read-only with corrections. Issue texts are translated per rule from `params` (backend message as fallback). Status SSE also refreshes `/api/reviews` lists.
- Export (details in ARCHITECTURE "Export"): one job per (document, enabled target); `EXPORTED` only when all jobs of the document succeeded; no targets → stays `APPROVED`; new targets do not backfill. Internal event `ExportRequested` per job; runs of one document are serialized by locking its jobs. Webhook HMAC over `<timestamp>.<body>`, delivery id = job id; at-least-once. Targets with jobs can only be disabled. Secrets are stored in `config` jsonb in plain text, write-only in the API. Webhook adapter uses httpx2 (now an explicit dependency).
- Export UI (`src/frontend/src/export/`): targets live on `/settings` (inline create/edit forms, enable/disable resends the target without `secret` so it is kept; blank secret on edit = keep, "remove" checkbox = null; delete `409` → "disable instead"). `/exports` (nav "Exports"): jobs table, `?status=` single filter + `?page=`, file link per job, retry for failed jobs; polls every 3 s while the page shows pending jobs (non-last jobs finish without a document status event); status SSE also refreshes `/api/exports` lists. `Pagination` moved to `components/` with top-level `pagination.*` keys.
- Download (details in ARCHITECTURE "Export"): `GET /api/exports/download`, on demand, not a target; openpyxl (+ `types-openpyxl`). New public queries: `review.public.approved_documents_between`, `counterparties.public.get_names`; `ApprovedInvoice.auto_approved`. Column headers are English only. UI: panel on `/exports` with inclusive local date range → `approved_from`/`approved_before` + browser `tz`; fetched as a blob (`apiFetch` reads bodies as text), `422` → "narrow the range".

- Google Sheets (details in ARCHITECTURE "Export"): target kind `google_sheets` (config: `spreadsheet_id`, `invoices_sheet`, optional `lines_sheet`); service account via `google-auth[requests]` (token refresh in a thread) + Sheets REST over httpx2; `GOOGLE_SERVICE_ACCOUNT_FILE` unset → sheets jobs fail with a clear error. Target config `kind` is now required in the API (discriminated union). `GET /api/export-targets/google-sheets-account` shows the email to share with. With `cryptography` installed PyJWT's key types got stricter (`key=""` for `alg=none` in tests).

- Telegram (details in ARCHITECTURE "Telegram"; user decisions): chats are linked to Paperwise users by a one-time deep link from `/settings`; review required / extraction failed / export failed go to all linked users, approved / rejected only to the sender of a Telegram document (as a reply). New module `notifications` (schema `notifications`), new process `python -m app.bot` (aiogram 3, long polling); messages are sent by the worker through `TelegramSender`. `TELEGRAM_BOT_USERNAME` may include `@`.
- IMAP intake deferred until after MVP (user decision); planned design is in the M8 item.
- Evals live in a separate uv project `src/evals` (Augraphy pulls opencv, scikit-learn, numba: ~800 MB). Generator details in ARCHITECTURE "Evals"; ground truth = printed values only.
- Eval runner lives in the backend (`python -m app.eval`), not in `src/evals`: it must use the production prompt, parsing and rules; `src/evals` only generates datasets. Details in ARCHITECTURE "Evals". New public functions: `extraction.public.extract_file()` (also used by `ExtractDocument`), `validation.public.check_document()` (no registry/history rules).
- Document page `/documents/$id` (user decision: duplicates link here): file preview, history, review link (`GET /api/documents/{id}/review`), export jobs. The documents table and upload results link to it.

- Analytics: `analytics.document_metrics` is one row per finished (approved/rejected) document, upserted by consumers of `DocumentApproved` / `DocumentRejected`; it is not backfilled, so documents finished before the migration are absent. `processing_ms` is wall time from receipt to the decision (includes the wait for a reviewer), so the dashboard shows medians separately for automatic and reviewed documents. Cost is USD, summed over all extraction attempts (`extraction.public.get_usage`). Days are local to the browser's `tz`. Top issues count all validation runs in the period (`validation.public.rule_counts`). Charts are plain CSS, no chart library.

- Evals UI (`src/frontend/src/evals/`): runs list with two checkboxes → compare (older run = baseline); details show metric tiles, by-variant table, wrong fields / missed rules counts and a samples table (default filter: samples with problems, row expands to field diffs); compare shows metric deltas (percent in pp, green/red by direction) and samples whose wrong-field count changed. Pages poll every 3 s while a run is `running`. Read-only: runs are started from the CLI.
- Email intake (details in ARCHITECTURE "Email intake"): mailboxes in `documents.mailboxes` (no new module), polled by a worker cron every minute; UI on `/settings` (`src/frontend/src/mailboxes/`). Inline attachments are skipped. Adapter checked against GreenMail (docker `greenmail/standalone`, imaps on 3993, no auth) but only with an unverified TLS context; try a real provider (Gmail needs an app password).

- Supplier memory (user decision: second pass): after the normal call, if the extracted supplier matches a counterparty with ≥ 2 approved documents (no tax ID conflict), the call is repeated with the 2 newest approved invoices as JSON in the system prompt; the second answer replaces the first. Tokens, latency and cost of both calls are summed in one `extractions` row; `prompt_version` becomes `invoice-v2+supplier`. extraction cannot import counterparties/review (cycle), so `ExtractDocument` takes a `SupplierExamples` port implemented in `app/supplier_examples.py` (composition layer, wired in `worker.build_registry`); it is switched on the Settings page (`GET/PUT /api/extraction/settings`, single row in `extraction.settings`, read on every extraction so no restart is needed); `EXTRACTION_SUPPLIER_MEMORY` is only the default while no row exists (default on; it roughly doubles cost and latency per known supplier). Evals do not use it (no history). Examples are rendered with `null` fields kept: with `exclude_none` the model invented units for templates without a unit column (exact 83% → 80%).

- Supplier memory eval: generator `--suppliers N` reuses N suppliers (stable details and template per supplier); `python -m app.eval run ... --supplier-memory` uses ground truth of the other defect-free samples of the same supplier as the history (≥ 2, 2 newest). Dataset `suppliers` (60 samples, 6 suppliers, `--seed 7 --other-rate 0 --reference-date 2026-12-08`): baseline exact 83.3% / 85.0% (two runs), unsafe auto 8 / 7; with memory exact 90.0%, unsafe auto 5, fields 99.5 → 99.7%; cost per document ×1.75 ($0.0005 → $0.0011), mean latency ×1.8. Single runs, n=60, noise about ±2 pp: a real but modest gain, with perfect supplier matching and clean history. Real-world effect depends on counterparty matching and on history that includes unreviewed auto-approvals.

- Document types: `act`, `upd`, `waybill` are classified by the same single call (prompt `documents-v1`) and extracted into the `Invoice` shape (`FINANCIAL_TYPES`); validation rules, review and export are unchanged. Duplicate check is per type (`validation_runs.doc_type`; old rows count as `invoice`), so an invoice and an act with the same number do not clash. Eval on the invoice dataset after the prompt change: exact 80%, fields 99.4%, no regression. Real-document set `src/evals/data/real` (tracked, 3 files: UPD and ТОРГ-12 samples from the web, a handmade act; expected values taken from reviewed model output, addresses of the ТОРГ-12 trimmed by hand): `python -m app.eval run ../evals/data/real`. Prompt `documents-v2` adds "в том числе НДС" → `gross_total`, `net_total` null. The set is tiny, single runs are noisy (act `vat_total` flips between runs); the generator now has act/UPD/waybill templates (`--document-types`). Dataset `doctypes` (30 samples, `--seed 5 --reference-date 2026-12-08 --other-rate 0 --defect-rate 0 --variants text,scan --document-types act=0.25,upd=0.25,waybill=0.25`): doc type 100%, fields 97.9%, exact 73% (text 100%, scans 56%: OCR-like misreads), cost $0.0004/doc.

- CD: after CI succeeds on `main`, `deploy.yml` builds `paperwise-backend` / `paperwise-web` into GHCR (tags `<sha>`, `latest`), copies compose + Caddyfile to `/opt/paperwise` on the VM over SSH and runs `compose pull && up -d --wait` (migrations run as a one-shot `migrate` service). Compose project `paperwise-prod` (must differ from the dev project `paperwise`: they share volume names otherwise). VM: `DenmarkVM4GiB` (resource group `AZUREVM`, user `artem`, the former citypulse stack was removed at the user's request), host `vashsait.duckdns.org` (DuckDNS, wildcard; moved from the 1 GiB VM at the user's request, so `busines-sites` demos on that VM no longer resolve); prod secrets live in `/opt/paperwise/.env` on the VM (template `src/deploy/.env.example`); GitHub secrets `DEPLOY_HOST/USER/SSH_KEY/KNOWN_HOSTS` (dedicated deploy key). Caddy terminates TLS (Let's Encrypt) and serves the built frontend. SeaweedFS in prod takes its credentials from `AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY`. Telegram bot runs with `COMPOSE_PROFILES=bot`. Backups are not set up yet.

- README: `README.md` (en) and `docs/README.ru.md` (ru) with screenshots in `docs/screenshots/{en,ru}`. App screens were taken on prod with synthetic invoices (24 documents uploaded there), exports, evals, settings and email were taken locally (prod has no targets, mailboxes or eval runs), Telegram on the prod bot. Retake when the UI changes noticeably.

## Known issues / environment

- Invoices without a contract reference are still checked against the supplier's most recent contract in force. Export (CSV/Sheets) has no contract columns yet: adding them changes the sheet layout users already have.

- Mailbox polling skips a run while the previous one still runs only within one worker process. Only implicit TLS or plain IMAP, no STARTTLS. A message skipped as oversized is only logged, not shown to the user.

- arq 0.28 pins redis-py <6 and calls deprecated `close()` (warning filtered in pytest).
- Dispatched outbox rows and `processed_events` are purged daily at 03:00 UTC after `OUTBOX_RETENTION_DAYS` (14).
- Worker logs every cron tick at INFO; tune if noisy.
- A running worker started before a new consumer was added marks that event processed with no handler: restart the worker after adding consumers (or reset the outbox row's `processed_at`).
- Counterparty matching loads the whole registry per validation; switch to `pg_trgm` if it grows past a few thousand entries.
- Duplicate / anomaly checks still key on the extracted supplier (`supplier_key`), not on the matched counterparty.
- Duplicate check is not race-safe: two copies validated at the same moment do not see each other. Acceptable for MVP.
- `review.approved_documents.approved_at` has no index; add one if downloads by range get slow.
- A failed Telegram send retries the whole event, so a broadcast may reach some chats twice.
- Links in Telegram use `paperwise.localhost`, a different origin from `localhost`: log in there once.
- The LLM call runs inside the consumer's DB transaction (holds a connection for its duration, ~2 s). Fine for MVP; revisit if concurrency grows.

## Notes for next session

- Monitoring is live (2026-12-11): GlitchTip at `https://errors.vashsait.duckdns.org`, project `paperwise`, `SENTRY_DSN` set on the VM, test event received. Still to do by the user: uptime monitor on `/api/health/ready` in GlitchTip, SMTP (`GLITCHTIP_EMAIL_URL`) for alert emails, an external pinger for VM outages.

- `SECRETS_ENCRYPTION_KEY` lives only in `/opt/paperwise/.env` on the VM (generated there): losing it makes stored mailbox passwords and webhook secrets unreadable.

- Contract eval set (2026-12-11): dataset `contracts` = `python -m generator --name contracts --count 40 --seed 21 --reference-date 2026-12-08 --other-rate 0 --defect-rate 0.7 --variants text,scan --document-types contract=1 --profiles ru=3,by=1` (30 with defects, 10 clean). `contract-v1`: fields 97.5%, exact 52.5%, STP 17.5% (ceiling 25%), 4 unsafe auto, issues 57/57, false alarms 27 (advance 10–30 % and "court at the defendant's location" flagged as risks, start date computed from "с момента подписания", RUB guessed without a price). `contract-v2` (two runs): fields 99.2–99.6%, exact 85–92.5%, STP 25% (= ceiling), 0 unsafe, 57/57, false alarms 6–7, all `one_sided_penalty` on defensible cases (asymmetric rates of `high_penalty` samples, supplier-only quality fine). Caveat: the "standard clauses" list in the prompt was written from this set; real contracts are not in the set yet. Cost ~$0.0006/contract.
- Real contract set (2026-12-16): `src/evals/data/real-contracts`, 12 text PDFs (5 supply, 3 services, 2 work, 2 lease; `source` in the manifest). Three are filled on both sides (`supply-tgc1` signed procurement contract, `supply-cable` with a real invalid buyer INN, `services-security-kurgan` without requisites), five are company drafts with one side filled (missing customer → `missing_field`), four are assistentus.ru samples with placeholder INNs. A 27-page subcontract with 20+ fines was dropped (scoring noise). Signatories of the seven real company documents are renamed to fictional people (PyMuPDF redaction + inserted text; the text layer now lists those names at the end of the page, the preamble reads "в лице директора ,"); party names, INNs and accounts are as published by the companies. Conventions: a mutual penalty clause is one entry per party, supplier first; a percentage of a tax or deposit is a null rate with text; a monthly rent is not `total_amount`; currency / VAT are filled when the contract names them even without a total; the lease period is the term, delivery / work dates are not; names and addresses come from the requisites block (the model sometimes takes the preamble form, e.g. `supply-taganrog` with "Россия", `supply-gaztrans-offer` "д.10" from the letterhead). Risk flags: only clear ones are expected issues; other clauses a lawyer could reasonably flag are in the truth's `risk_flags`, so they are not counted as false alarms. Scoring now aligns equal penalties before comparing (order carries no data). Final numbers (two runs each, same day, same code): real `contract-v2` fields 90.1–91.1%, exact 25–33%, issues 44/45, false alarms 7–8 (mutual penalty read as one-sided, work dates taken as the contract term, an end date 2015 "fixed" to 2016, termination for breach read as without cause) → `contract-v3` fields 97.4–97.8%, exact 58.3%, issues 45/45, false alarms 3–4 (court in the supplier's region against a far-away buyer, monthly rent in advance as prepayment). After renaming (two runs): fields 95.9–97.0%, exact 50–58%, 45/45, false alarms 3–5 (`supply-tgc1` now sometimes takes the full legal names from the preamble). Synthetic `contracts`: v2 99.4–99.5% / 87.5%, v3 99.4–99.5% / 85–87.5%, both 57/57; the 1–2 unsafe auto-approvals in both are scan misreads (`00020` bank account digit, `00027` "Нягань"), not the prompt. An intermediate v3 guessed RUB on framework contracts that name no currency; "never infer it from the country or the language" fixed it. Cost ~$0.0015/real contract.
- Real set (`src/evals/data/real`, 29 filled samples from Russian accounting sites: 8 invoices, 8 UPD, 5 TORG-12, 4 acts, 1 with real line errors; images are clean renders, not photos). Baseline `documents-v2` (2026-12-11): fields 87.2%, exact 20.7%, STP 20.7% (ceiling 34.5%), 5 unsafe auto, issues found 19/21. Annotation spot-checks held; the errors are the model's: KPP kept in `tax_id` (`1234567890/121001001`), phones kept in addresses, VAT-free line amounts put in `gross_amount` (prompt does not say net or gross), shifted UPD columns (code column read as quantity), parties swapped on a return TORG-12. Conventions: VAT-inclusive line amounts → `gross_amount`; sample INNs often fail the checksum, so `invalid_tax_id` is expected there.
- Prompt `documents-v4` (2026-12-14): INN without KPP, addresses without phones/bank details (postal code kept), unit code (ОКЕИ) and ТОРГ-12 packaging columns are not quantity, single amount column → net or gross by the totals block, final payable total → `gross_total`, no table → empty lines. Real set (4 runs each, fields / exact / STP): `documents-v3` 91.2 / 31.0 / 24.1 → v4 94.4–96.0 / 41–52 / 31–34.5 (ceiling 34.5), unsafe auto 5. Synthetic: v3 99.4 / 83 / 72, 10 unsafe → v4 99.5 / 85 / 72, 9 unsafe. First wording of the address rule ("postal address only") dropped trailing postal codes on synthetic photos (exact 81%); a line "UPD has both columns, fill both" made the real set worse (93.2%) and was reverted. Still wrong: return TORG-12 parties swapped in ~2 of 3 runs (text layer puts the labels between the wrong lines), VAT-free UPD leaves `gross_amount` empty, Latin "Ppt.ru" read as Cyrillic on images.
- Prompt `documents-v5` (2026-12-14): adds `contract_number` / `contract_date`. Real set annotated (22 of 29 samples name a contract: "Основание" in UPD/TORG-12, act titles and text, line descriptions; the date is the contract's own, not the power of attorney's). Two runs: 44/44 references right, fields 95.0%, exact 41–48%, STP 31% (same as v4). Synthetic: no references invented (templates print none; the waybill prints "Договор поставки" without a number), fields 99.5%, exact 84%. Pre-existing: 3 synthetic `other` samples (00013, 00083, 00089) classified as `contract` by v4 and v5 alike.
- Prompt `documents-v6` (2026-12-15): party labels have priority (Поставщик/Продавец/Исполнитель/Подрядчик over Грузоотправитель, Покупатель/Плательщик/Заказчик over Грузополучатель), each party field from its own label, a return document is never swapped, ТОРГ-12 detail blocks follow the label order, name without address; a table with both "без налога" and "с налогом" columns fills both also without VAT; "В том числе НДС: Без НДС" means no VAT. Targeted (6 runs each): return TORG-12 swapped 2/6 → 0/6, VAT-free UPD empty `gross_amount` 4/6 → 0/6. Real set: fields 95.5–96.0%, exact 48–52%, STP 31%, 0 unsafe (v5: 95.0 / 41–48 / 31). Synthetic: fields 99.4%, exact 81–82% (v5 84%; the diff is per-character OCR noise on scans). `torg12-alfa` annotation fixed: its `tax_id` were OKPO codes, now null. Left alone: `net_total` of VAT-free documents with "Итого" + "Всего" is ambiguous (an explicit rule only moved the error between `act-ks2-spektr` and `act-akcept-banner`; a null `net_total` only skips checks); `upd-gamma-novat` buyer address: the model "fixes" a typo in the document (Смородинова → Смородиновая, copied from the consignee).
- Contract reference eval set (2026-12-16): dataset `references` = `python -m generator --name references --count 40 --seed 31 --reference-date 2026-12-08 --profiles ru=3,by=1 --other-rate 0 --document-types act=0.15,upd=0.15,waybill=0.15 --contract-reference-rate 0.7` (27 with a reference). `documents-v6`: numbers 27/27, dates 26/27 (one photo read day and month swapped), none invented on the other 13; fields 99.3%, exact 75%, STP 80% (= ceiling). The committed `synthetic` set regenerates unchanged (references off by default).
- Eval history (synthetic, 100 samples, `deepseek-flash`): baseline `invoice-v1` fields 97.1%, exact 40%, 42 unsafe auto-approvals → after `sort=False`, `modern` template fix (supplier bank account moved into the supplier header: the old layout printed it in the buyer row) and `invoice-v2`: text exact 98%, overall exact 74%, 20 unsafe auto-approvals, STP 71% (ceiling 73%; one scan failed on a misread amount `4.064.54`, LLM noise).
  - Scans/photos: remaining errors are OCR-like misreads of random Faker text (addresses, rare words, tax-ID digits), not systematic. Render dpi 150 → 220: exact 74% → 77%, unsafe auto 20 → 17; 300 dpi gives the same as 220 (plateau), so the default is 220. One scan still fails on a misread amount (`2.362.13`). A prompt hint for noisy images was not tried (unlikely to fix per-character misreads).

- Frontend tests: `EventSource` is faked globally in `src/test/setup.ts` (`FakeEventSource.latest().emit(...)`); `stubApi()` / `makeDocument()` in `src/test/api.ts`. `DocumentStatusChanged` TS type in `documents/status-stream.ts` mirrors the backend model by hand.
- Create a local user before opening the UI: `uv run python -m app.modules.identity.cli create-user you@example.com --role admin` (from `src/backend`). Frontend tests: `stubApi` / `stubHealth` answer `/api/auth/me` with `testUser`; use `meResponse(null)` for a guest.
- Review screen API is ready: `/api/reviews*` (orval client in `src/api/generated/review/`), plus `/api/documents/{id}/issues`, `/file`, `/extraction`.
- Production run command (M8) must include `--timeout-graceful-shutdown`.
- Every documents consumer for a pipeline event calls `change_status()`.
- End-to-end check (API + worker + real DeepSeek): text and scanned synthetic Russian invoices both reached `validating` with correct fields; ~1.5–2 s per call, ~800–1600 input tokens per page.
- Module slice tests share `client` / `storage` fixtures in `documents/tests/conftest.py`; `add_document()` factory in `documents/tests/factories.py`.
- `load_document_content()` is CPU-bound: call it via `asyncio.to_thread` in the extraction consumer.
- After any backend API change run `npm run api:generate` in `src/frontend` and commit the result.
- npm blocked esbuild's postinstall script (npm allowScripts); build and tests work without it.
- Local DB: documents validated before routing existed were re-routed by resetting `processed_at` of their `ValidationCompleted` outbox rows.
- Local DB has test counterparties (Бумажный двор, Канцелярский мир, Цветочная лавка) from the end-to-end check; the new rules apply only to documents validated after this feature.
- Google Sheets dev: key at `~/.config/paperwise/google-sa.json` (`GOOGLE_SERVICE_ACCOUNT_FILE` in `.env`), test spreadsheet `1O39q-pTf5B1V_PpIRw96kodz6MA17-XzON5QgX5qWyc`; local target "Dev sheet" writes to its sheets `Счета` / `Позиции` (checked end to end). The service account cannot create spreadsheets (403): users create them and share.
- Run `uv run pre-commit install` (from `src/backend`) once per clone if the hook is not installed.
- New consumers: register in `app/worker.py` `build_registry()`.
- Local Telegram bot `@paperw1se_bot` (token in `.env`); run `uv run python -m app.bot` next to API and worker. Bot texts live in `notifications/messages.py` (en/ru by Telegram client language).
- Manual test files: `~/paperwise-test-files/` (outside the repo; README lists expected results, `make_samples.py` regenerates). `07-invoice-ru-wrong-totals.pdf` is the case M4 validation must flag.
- Extraction slice tests insert documents with raw SQL (extraction may not import documents models or test factories).
- `FakeLLMProvider` and `InMemoryFileStorage` in `extraction/tests/fakes.py`. Adapter tests use `httpx2.MockTransport` (openai SDK 3.x is built on `httpx2`). Smoke-tested against the real API (text + image, ~1 s per call).
