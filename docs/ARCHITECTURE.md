# Architecture

## Goal

Mid-size companies receive invoices, acts and contracts by email, messengers and paper, and staff retype them into accounting systems. Paperwise extracts the data with an LLM, validates it with deterministic rules, sends only doubtful documents to a human, and exports approved data.

Key business metric: **straight-through processing (STP) rate** — share of documents approved without a human.

## Stack

| Area | Choice |
|---|---|
| Backend | Python 3.14, FastAPI, Pydantic v2, pydantic-settings |
| Data | PostgreSQL, SQLAlchemy 2.0 async, asyncpg, Alembic |
| Files | SeaweedFS (S3-compatible) via aiobotocore (typed with types-aiobotocore) |
| Background jobs | arq + Redis, outbox in Postgres, tenacity for retries |
| LLM | DeepSeek via `openai` SDK (OpenAI-compatible) behind `LLMProvider` |
| Documents | PyMuPDF; Tesseract as optional OCR fallback |
| Matching | RapidFuzz |
| Channels | aiogram (Telegram), imap-tools (email), Sheets REST via httpx2 + google-auth, openpyxl (XLSX) |
| Observability | structlog; GlitchTip (self-hosted, Sentry protocol) via sentry-sdk; own `llm_calls` logging |
| Frontend | React, TypeScript, Vite, Tailwind, shadcn/ui, TanStack Query/Router/Table, React Hook Form + Zod, react-pdf, Recharts, orval |
| Evals | Jinja2, WeasyPrint, Faker, Augraphy, Typer CLI |
| Quality | pytest, pytest-asyncio, testcontainers, polyfactory, ruff, mypy, import-linter, pre-commit |
| Infra | Docker Compose, Caddy, GitHub Actions, Azure VM |

Deliberately not used: LangChain/LlamaIndex (one structured call does not need a framework), Celery, SQLModel, message brokers.

## Monitoring

- Errors: `shared/monitoring.py` initializes sentry-sdk in api, worker and bot when `SENTRY_DSN` is set (release = image tag, tag `component`). structlog does not go through `logging`, so the `report_errors` processor turns `error`/`exception` log calls into GlitchTip events (log fields as context, secret-named fields filtered). Not sent: request bodies, cookies, user info, LLM inputs/outputs, SQL parameters; stack-frame locals and headers use a secret-term denylist. No tracing.
- `GET /api/health` is liveness (container healthcheck). `GET /api/health/ready` (public) reports DB reachability and outbox backlog (`pending`, `failing` = pending with failed dispatch attempts, oldest pending age) and returns 503 when the DB fails or the oldest pending event is older than `OUTBOX_MAX_LAG_SECONDS` (300): the worker dispatches every second, so lag means the worker is down. GlitchTip's uptime monitor polls it.
- GlitchTip runs in the prod compose (`glitchtip`, all-in-one role, no Valkey, own `glitchtip-postgres` so it survives an app DB failure) at `https://errors.<SITE_ADDRESS>`. It shares the VM, so a VM outage is not detected; an external pinger would cover that.

## Repository layout

The root holds only `README.md`, `CLAUDE.md`, `docs/`, `src/` and unavoidable dotfiles.

```
docs/              architecture, status
src/backend/       FastAPI app, modules, worker, bot
src/frontend/      React app
src/evals/         datasets, generator, eval runs
src/deploy/        docker-compose, caddy/Caddyfile, deploy.sh
```

## Processes

All backend processes run from the same codebase with different entrypoints.

```
api        FastAPI: REST + SSE
worker     arq: outbox dispatch, pipeline steps, mailbox polling, exports
bot        aiogram: Telegram chat linking and intake (notifications are sent by the worker)
caddy      TLS, reverse proxy to api, serves the frontend from the web-dist volume
web        one-shot: publishes the frontend build into web-dist
postgres · redis · s3 (SeaweedFS)
```

## Modules

| Module | Responsibility |
|---|---|
| `documents` | intake (upload, email, Telegram), file storage, dedup, **document status** |
| `extraction` | classification, LLM calls, prompt versions, raw responses |
| `validation` | validation rules, auto/review decision |
| `review` | review queue, corrections, **final approved data** |
| `counterparties` | counterparty registry, matching, aliases |
| `contracts` | contract analysis (rules + LLM risk flags), registry of approved contracts |
| `export` | Google Sheets, XLSX/CSV, webhook |
| `notifications` | Telegram: chat linking, bot intake (through `documents.public`), notifications |
| `analytics` | metrics projection for the dashboard |
| `evals` | storing and serving eval run results |
| `identity` | users, login, roles |
| `billing` | document packages, orders, payments, purchased-document balance |

### Boundary rules

- Each module owns a Postgres schema (`documents.*`, `extraction.*`, ...) and writes only to it.
- No foreign keys across modules; references are plain UUIDs.
- Cross-module access only via the other module's `public.py` (sync queries) or events (async).
- Only `documents` changes document status, in reaction to events.
- Every approval goes through `review` (auto-approval is done by the `system` user), so approved data lives in one place.
- Enforced by `import-linter` (contracts in `src/backend/pyproject.toml`, covered by `tests/test_architecture.py`):
  - a module may import only `public.py` and `events.py` of other modules;
  - no cycles between modules through `public.py` (event subscriptions may go both ways);
  - `shared` imports no modules, adapters or entrypoints (`main`, `worker`, `db_models`); adapters import no modules.

### Module layout

```
src/backend/app/modules/<module>/
  public.py        contract for other modules
  events.py        events published by the module
  models.py        ORM models (module schema only)
  domain.py        pure business logic, no DB or I/O
  ports.py         interfaces for external dependencies (if any)
  router.py        collects slice routes
  features/        one file per slice: request/response schemas, handler, route or event consumer
  tests/
src/backend/app/infrastructure/   adapters: deepseek, s3, telegram, sheets, ...
src/backend/app/shared/           settings, db session, outbox, events, logging
```

### Data access

No repository pattern. Handlers use `AsyncSession` directly (it already is unit of work + identity map). Business rules are pure functions in `domain.py`; handlers load data, call domain functions, persist results and publish events in the same transaction.

## Document lifecycle

```
RECEIVED → EXTRACTING → VALIDATING ─┬─► APPROVED ─► EXPORTED
                                    │      ▲
                                    └─► NEEDS_REVIEW ──► REJECTED
FAILED     (after retries are exhausted; can be rerun)
```

Allowed transitions are an explicit table in `documents/domain.py`. Forward skips are allowed because events can arrive out of order; stale, repeated or backward transitions are ignored. Every change is appended to `status_history`.

Duplicates are detected at intake by the file's sha256: no new document is created, the existing one is returned (`200` with `duplicate: true` instead of `201`).

Files are stored content-addressed under `documents/<sha256[:2]>/<sha256>`; the type is detected from magic bytes (PDF, PNG, JPEG), not from the client's content type.

### Deletion

- `DELETE /api/documents/{id}` (anyone who can see the document) hard-deletes the row and its `status_history` and publishes `DocumentDeleted` in the same transaction; `409` while the document is `received` / `extracting` / `validating` (the pipeline still writes rows then). Approved and exported documents may be deleted; data already delivered to export targets stays there. The demo quota and the demo daily limit are not given back.
- Each module purges its own rows on `DocumentDeleted` (`<module>.purge_document`): extractions, validation runs, review tasks and approvals, contract analyses / registry / reminders, export jobs, metrics. Validation runs of other invoices keep the id of a deleted contract they were checked against.
- `documents.delete_file` removes the S3 object only if no other document (another owner's copy) has the same key; it and intake take a transaction advisory lock on the key, so a concurrent upload of the same file cannot lose its object.
- Consumers that write rows after a document settles (export queue, contract registry, counterparty learning, metrics) and review approve/reject take `documents.public.lock_document` (`FOR KEY SHARE`): it returns None for a deleted document, so they skip, and it blocks a deletion until they commit, so the purge sees their rows. `change_status` ignores events of a deleted document.

## Events

Published through the transactional outbox; consumers are idempotent (`processed_events`).

- `publish(session, event)` adds a row to `shared.outbox` in the caller's transaction.
- The worker's cron job (every second) locks pending rows (`FOR UPDATE SKIP LOCKED`) and enqueues one arq job per consumer with job id `event:<event_id>:<consumer>`.
- A consumer job inserts `(consumer, event_id)` into `processed_events` and runs the handler in the same transaction; a duplicate delivery finds the row and is skipped. Failures retry with exponential backoff (max 8 tries).
- A consumer may declare `on_give_up(session, event, error)`: after the last failed try it runs in a fresh transaction (and claims `processed_events`), so the pipeline can publish a failure event instead of leaving the document stuck.
- Consumers are registered in `app/worker.py` (`build_registry`) as `Consumer(name, EventClass, handler)`; names are `<module>.<handler>`. Events subclass `app.shared.events.Event` with a stable `event_type`.
- Delivery order between events is not guaranteed; consumers must tolerate out-of-order events.

| Event | Publisher | Consumers |
|---|---|---|
| `DocumentReceived` | documents | extraction |
| `DocumentDeleted` (`file_key`) | documents | documents, extraction, validation, review, contracts, export, analytics |
| `ExtractionStarted` | extraction | extraction, documents |
| `ExtractionCompleted` (`doc_type`, `page_count`) | extraction | validation, contracts, documents |
| `ExtractionFailed` | extraction | documents, notifications |
| `ValidationCompleted` (decision `auto`/`review`, `counterparty_id`) | validation | review, documents |
| `ContractAnalyzed` (decision `auto`/`review`) | contracts | review |
| `ContractExpiring` (`number`, `supplier_name`, `end_date`, `days_left`) | contracts | notifications |
| `ReviewRequired` | review | documents, notifications |
| `DocumentApproved` (by `system`/user, `doc_type`, `counterparty_id`) | review | export, documents, counterparties, contracts, notifications, analytics |
| `DocumentRejected` (`rejected_by`, `reason`) | review | documents, notifications, analytics |
| `ExportRequested` (`job_id`, internal) | export | export |
| `ExportCompleted` (all jobs of the document succeeded) | export | documents |
| `ExportFailed` (`job_id`, `target_id`, `error`) | export | notifications |

## Pipeline

```
POST /api/documents
  documents:   store file in S3, check hash → insert + DocumentReceived
  extraction:  DocumentReceived → ExtractionStarted (documents: EXTRACTING)
               ExtractionStarted → PDF → text or page images → LLM → Invoice
                 → insert extraction + ExtractionCompleted / ExtractionFailed
  validation:  counterparties.public.match(...), contracts.public.supplier_contracts(...) → rules → decision → ValidationCompleted
  review:      auto   → approved_documents + DocumentApproved
               review → review_task + ReviewRequired → human → DocumentApproved
  export:      DocumentApproved → one job per enabled target → ExportRequested per job
               → deliver (webhook / Sheets) → ExportCompleted once all jobs succeeded
```

`documents` updates the status on each event and pushes changes to the frontend via SSE.

### Live status updates

- Intake and `change_status()` call `pg_notify('documents_status', …)` in the same transaction, so a notification is delivered only after commit; the worker's changes reach the API process this way.
- Each API process holds one `LISTEN` connection (`shared/pg_notify.PgListener`) and fans notifications out to SSE subscribers in memory.
- `GET /api/documents/stream` sends `ready` once subscribed, then `status` events (`DocumentStatusChanged`: `document_id`, `status`, `previous_status`). Nothing is replayed: on `ready` the client reloads its data. The stream is closed when a subscriber falls behind or the listener reconnects, and the browser reconnects by itself.

## Extraction

- PDF with a text layer → send text (cheaper, more accurate). Scans → page images to the vision model. Optional OCR fallback.
- All pages of a document go in one request.
- Extraction is two outbox steps: `ExtractionStarted` is published first, so `EXTRACTING` is committed and visible before the slow LLM call.
- Supplier memory: for a known supplier (≥ 2 approved documents) a second LLM call adds that supplier's latest approved invoices to the prompt (`SupplierExamples` port, adapter in `app/supplier_examples.py`); switchable on the Settings page (`extraction.settings`).
- Rerun (`POST /api/documents/{id}/extraction/rerun`, failed documents only): `documents.public.start_rerun()` locks the document and moves it `FAILED → EXTRACTING`, and extraction publishes `ExtractionStarted` in the same transaction; a concurrent second rerun gets `409`. A document gets `EXTRACTION_MAX_ATTEMPTS` (3) rows in `extraction.extractions` in total, the first run included; a rerun beyond that gets `409 rerun_limit_reached` (a document failing after the paid call would otherwise burn money per rerun). Page text is clipped to 12,000 characters (`domain.MAX_PAGE_TEXT_CHARS`).
- One LLM call classifies the document (`invoice` / `act` / `upd` / `waybill` / `contract` / `other`) and extracts it into the common `Invoice` shape (null for `contract` and `other`), including the contract it refers to (`contract_number`, `contract_date` from "Основание", the title, the text or a line). A contract gets a second call with its own prompt (`contract-v1`) into the `Contract` shape: parties (supplier = the side that is paid), subject, price and VAT, term, auto-renewal, payment terms, penalties, jurisdiction, termination, and LLM `risk_flags` (category, side it works against, quote, note). Unknown categories and kinds become `other`. `extractions.data` holds either shape, told apart by `doc_type`. Every attempt is a row in `extractions` (`attempt` = 1, 2, …), failed ones included.
- Retryable LLM errors are raised so the outbox retries; unreadable files, invalid model output and non-retryable LLM errors publish `ExtractionFailed`. When retries are exhausted, the give-up handler records a failed attempt and publishes `ExtractionFailed`.
- Structured output validated by Pydantic; one schema per document type.
- Every call is stored with model, prompt version, tokens, cost and latency. Cost = tokens × prices per million tokens from settings (`LLM_PRICE_*_PER_MTOK`; cached input billed separately); null when prices are not configured.
- The model's self-reported confidence is not trusted; routing is based on validation results.

## Validation rules

- Line totals: `quantity × unit_price = total`; sum of lines = subtotal; subtotal + VAT = total.
- VAT amounts match rates.
- Tax ID (INN/UNP/VAT ID) checksum.
- Dates: not in the future, not unreasonably old.
- Counterparty found in the registry (fuzzy match by name and tax ID).
- Duplicate: same supplier + number + total already exists.
- Amount anomaly relative to the supplier's history; amounts above a threshold always go to review.

Implementation:

- Rules are pure functions in `validation/domain.py`; each finding is an issue (`rule_code`, `severity`, `field_path`, English `message`, string `params` for UI translation).
- Severity `error` blocks auto-approval (decision `review`), `warning` is only shown to the reviewer. A non-invoice document gets a `not_invoice` error.
- Validation reads the extraction via `extraction.public.get_extraction()`. Every `ExtractionCompleted` (reruns included) creates a new run; the latest run per document is current.
- Duplicate and anomaly checks compare against the latest runs of other documents, using the normalized key stored on each run (`supplier_key` = tax ID or normalized name, `number_key`, `currency`, `gross_total`).
- Invoice ↔ contract (only when the owner has at least one approved contract; reads `contracts.public.supplier_contracts()`, matched by supplier tax ID, or by name when either side has none): `no_contract` (warning: many purchases need none), `contract_reference_unknown` (error: the invoice names a contract number that none of the supplier's contracts has; the other contract rules are skipped then), `contract_not_in_force` (error: the chosen contract does not cover the issue date; a renewing or open-ended contract stays in force), `contract_currency_mismatch` (error), `contract_buyer_mismatch` (warning: buyer tax ID differs from the contract's customer), `contract_amount_exceeded` (error: this invoice plus the latest runs of other non-rejected documents linked to the same contract exceed its price; gross unless the price excludes VAT, then net). The contract an invoice is checked against (`invoice_contract()`): the one it refers to (`contract_number` matched by normalized number, `contract_date` narrows contracts with the same number or identifies one when there is no number), otherwise the most recent contract in force. It is stored on the run as `contract_document_id` together with `net_total`. Invoices are not re-validated when a contract is approved later. `check_document()` (evals) runs no contract rules.
- Auto-approval limit: `AUTO_APPROVE_MAX_AMOUNT` maps a currency to the largest gross total approved without review (JSON, e.g. `{"RUB": 500000}`). Above it → `amount_above_limit`; when limits are set but the currency is missing or not listed → `no_amount_limit`; both are errors. Empty map = no limit.

## Contracts

- `contracts.analyze_contract` consumes `ExtractionCompleted` with `doc_type = contract` (validation skips those) and runs the rules in `contracts/domain.py` on the extracted `Contract`. Errors (missing data): `missing_field` (party names and tax IDs; number, date and subject are warnings), `invalid_tax_id`, `contract_expired` (end date passed and no auto-renewal), `end_before_start`. Warnings (risks): `missing_bank_account` (supplier), `no_end_date`, `auto_renewal`, `long_payment_term` (> 30 days), `high_prepayment` (≥ 50 %), `high_penalty` (> 0.1 % per day), `one_sided_penalty`, `one_sided_termination`, and `risk_flag` for each LLM flag whose category no rule already reported (params carry `category`, `against`, `quote`, `note`). Risks carry `against` (the side the clause works against): the system does not know which side is the organization.
- Any finding → decision `review`; a clean contract is auto-approved. Each extraction gives one `analyses` row with its `issues`; the latest per document is current. `ContractAnalyzed` is routed by `review.route_contract` exactly like `ValidationCompleted` (the task stores `contract_analysis_id` instead of `validation_run_id`).
- Review approves a contract with `{"contract": ...}` instead of `{"invoice": ...}` (the wrong one → 422); corrections are diffed the same way. `approved_documents.doc_type` tells the two shapes apart; `review.public` invoice readers (`get_approved_document`, `approved_documents_between`, `approved_documents_for_counterparty`) never return contracts, `get_approved_contract` returns them. `DocumentApproved.doc_type` lets export and counterparty learning skip contracts (a contract's supplier may be the organization itself).
- Registry: `contracts.register_contract` (on `DocumentApproved` of a contract) upserts `contracts.contracts` from the approved values, with normalized `supplier_tax_key` / `supplier_name_key` (counterparties' `tax_id_key` / `name_key`) for invoice ↔ contract checks. State (`contract_state`): `open_ended` (no end date), `expired`, `expiring` (≤ 30 days), `active` (also an expired auto-renewing contract). API: `GET /api/contracts` (ending soonest first), `GET /api/contracts/{document_id}` (analysis, extracted and approved contract, state). UI: `/contracts`, `/contracts/$documentId`; the review screen switches to a contract editor (penalties and risk flags are shown, not edited).
- Expiry reminders: a daily worker job (06:00 UTC, also at worker start) runs `contracts.remind_expiring`, which publishes `ContractExpiring` for the organization's contracts that reached a threshold: 30, 7 and 1 days before `end_date` (`reminder_due` in `domain.py`; only the closest threshold reached is sent, so a contract registered with 5 days left gets one reminder, not three). Sent thresholds are recorded in `contracts.reminders` (claimed with `ON CONFLICT DO NOTHING`, so repeated runs send nothing twice). Auto-renewing, open-ended and demo users' contracts get none. `notifications` broadcasts it to every linked active user with a link to the contract page.

## Counterparties

- Registry entry: `name`, optional `tax_id` (unique after normalization: spaces, dots and dashes removed, upper case), `aliases`. `name_keys` holds the normalized name and aliases (case, `ё`, punctuation, legal forms such as `ООО` / `LLC` and word order ignored) and is recomputed on every write.
- `counterparties.public.match(name, tax_id)`: exact tax ID first; otherwise the best name similarity (`difflib` ratio over `name_keys`, threshold 0.85). A name match is `name` (exact key) or `fuzzy_name`; it carries `tax_id_conflict` when the registry has another tax ID for that entry. Matching scans the whole registry in Python: fine up to a few thousand entries, then move to `pg_trgm`.
- Validation rules (all errors, user decision): `unknown_counterparty` (supplier has a name or tax ID but no match), `counterparty_tax_id_mismatch`, `counterparty_fuzzy_match`. The matched id is stored on the validation run, published in `ValidationCompleted` and kept on `approved_documents`.
- Learning (`counterparties.learn_from_approval` on `DocumentApproved`, reads `review.public.get_approved_document()`): the entry is found by tax ID, else the one matched during validation (unless its tax ID differs), else by name without a conflict. A new spelling becomes an alias and a missing tax ID is filled in; no entry → a new one is registered (only if the supplier has a name). An advisory lock per supplier key keeps parallel approvals from creating two entries.

## Routing

- `review.route_document` consumes `ValidationCompleted`. `auto` → `approved_documents` row with the extracted invoice, `approved_by = "system"`, then `DocumentApproved`. `review` → pending `review_tasks` row, then `ReviewRequired`.
- `documents` moves the document to `NEEDS_REVIEW` on `ReviewRequired` and to `APPROVED` on `DocumentApproved`; it does not consume `ValidationCompleted`.
- A document is routed once: an event for a document that is already approved or has a pending task is ignored (validation runs again only after a rerun, which is possible only before review). A partial unique index allows one pending task per document.

## Review

- Queue: `GET /api/reviews?status=pending` (oldest first; approved/rejected newest first) returns summaries (filename, supplier, number, total — approved values once approved). `GET /api/reviews/{id}` adds the extracted and approved invoice, corrections and the matched `counterparty_id`; issues come from `GET /api/documents/{id}/issues`.
- Approve (`POST /api/reviews/{id}/approve`, body: full `invoice` + optional `counterparty_id`): the task row is locked, a completed task gives `409`. Submitted strings are trimmed, blank → null. Corrections = field-level diff between extracted and approved invoice (`supplier.name`, `lines[0].quantity`, ...; equal amounts like `1.0` / `1.00` are not corrections); a changed counterparty is recorded as `counterparty_id`. Omitted `counterparty_id` keeps the one matched during validation (stored on the task at routing). Writes `approved_documents` + `field_corrections`, publishes `DocumentApproved`. Approved data is not validated again.
- Reject (`POST /api/reviews/{id}/reject`, required `reason` ≤ 500 chars) → `DocumentRejected`; documents moves the document to `REJECTED` with the reason in its history. Rejected documents are excluded from validation's duplicate and anomaly history.
- The reviewer is `current_reviewer()` in `review/dependencies.py`: the logged-in user's id (from `identity.public.current_user`).

## Export

- Targets (`export_targets`): `name`, `kind`, `enabled`, kind-specific `config` (jsonb). CRUD at `/api/export-targets`; secrets in `config` are write-only (the API returns `has_secret`; omitted on update = keep, null/blank = remove). A target with jobs cannot be deleted (`409`), only disabled.
- `export.queue_exports` (on `DocumentApproved`) creates one `export_jobs` row per enabled target (unique `(document_id, target_id)`) and publishes `ExportRequested` per job. No enabled targets → the document stays `APPROVED`; targets added later do not pick up earlier documents.
- `export.run_export` (on `ExportRequested`) locks all jobs of the document (serializes their runs, so exactly one run sees the last success), skips non-pending jobs, delivers, and publishes `ExportCompleted` when every job of the document has succeeded; `documents` then moves it to `EXPORTED`.
- Outcomes: 2xx → succeeded; 408/425/429/5xx and connection errors → raised, retried by the outbox; other statuses (incl. redirects, not followed) → failed + `ExportFailed`. After the last retry the give-up handler marks the job failed. The last response status and body (truncated) are stored.
- `attempts` counts delivery rounds (first + manual retries), not transient retries. `POST /api/exports/{id}/retry` (failed jobs only, else `409`) sets the job back to pending and publishes `ExportRequested`. `GET /api/exports` lists jobs (`status` repeatable, `document_id`, paging, newest first).
- Delivery is at-least-once (the request may succeed and the commit fail): receivers dedupe by `X-Paperwise-Delivery` (the job id, stable across retries).
- Webhook: `POST` JSON `{event: "document.approved", delivery_id, document {id, filename, source}, approved_by, approved_at, counterparty_id, invoice}` (amounts as strings). Headers `X-Paperwise-Event`, `X-Paperwise-Delivery`, `X-Paperwise-Timestamp` (unix seconds) and, if a secret is set, `X-Paperwise-Signature: sha256=<hex HMAC-SHA256 of "<timestamp>.<body>">`. Adapter: `infrastructure/webhook.py` (httpx2, 15 s timeout, response body read up to 64 KB) behind `export.ports.WebhookClient`. SSRF guard: saving a target rejects private IP literals and local names (`localhost`, `*.local`, `*.internal`, single-label hosts) with 422 `webhook_url_not_public`; at send time the adapter's network backend resolves the host, refuses if any address is not global or is a blocked cloud host (`shared/network.py`: Azure WireServer `168.63.129.16`, also inside IPv4-mapped, NAT64 and IPv4-compatible IPv6) (`WebhookBlockedError`, job fails without retry) and connects to the checked IP, so DNS rebinding cannot swap it. `WEBHOOK_ALLOW_PRIVATE_NETWORKS=true` lifts both checks (local development).
- Google Sheets target (`kind = google_sheets`, config `spreadsheet_id` (a link is accepted, the id is stored), `invoices_sheet` (default `Invoices`), optional `lines_sheet`): appends one row per invoice and, if set, one row per line, with the same columns as the download (`export/tables.py`); approval time in the spreadsheet's time zone. Values are written `RAW` (text is never a formula; amounts are numbers, dates ISO text). A missing sheet is created with a header row and a frozen first row; an empty sheet gets the header. A document whose id is already in the sheet's column A is skipped, so repeated deliveries do not duplicate rows. Deliveries to one target are serialized with a Postgres advisory lock. Errors: 408/425/429/5xx, connection and token errors → retried; others fail the job (403/404 add "share with <service account> as Editor"). Auth: one service account (`GOOGLE_SERVICE_ACCOUNT_FILE`), `google-auth` signs and refreshes the token (in a thread), the Sheets REST API is called with httpx2 (`infrastructure/google_sheets.py` behind `export.ports.SheetsClient`). The account cannot create spreadsheets: users create one and share it; `GET /api/export-targets/google-sheets-account` returns the email (null when not configured).
- Download (`GET /api/exports/download`): approved invoices on demand, independent of targets and jobs. `approved_from` (inclusive) / `approved_before` (exclusive) are aware datetimes, `tz` (IANA) sets the zone of approval timestamps in the file. XLSX (openpyxl, write-only) has sheets `Invoices` (one row per document) and `Lines`; CSV (`format=csv`, UTF-8 with BOM, comma) holds one of them (`rows=invoices|lines`). Amounts are numbers in XLSX and plain decimal strings in CSV. Extracted text is never a formula: XLSX cells are forced to strings, CSV cells starting with `= + - @` get a `'` prefix. More than 5000 documents → `422`. Built in `export/tables.py` (pure).

## Telegram

- Linking: `POST /api/telegram/link-code` returns a one-time deep link `https://t.me/<bot>?start=<code>` (15 min, a new code replaces the user's previous one). The bot's `/start <code>` deletes the code (claiming it) and stores `telegram_links` (one chat per user, one user per chat; older links of either are replaced). The chat's language (`ru` for ru/be/uk Telegram clients, else `en`) is stored for bot texts. `GET /api/telegram` shows the link, `DELETE /api/telegram/link` removes it. Deactivated users are ignored everywhere.
- Every user can link a chat, demo users included. Bot process (`python -m app.bot`, aiogram long polling, private chats only): files and photos from linked chats go through `documents.public.receive_user_document` (owned by the chat's user, counted against the demo quota and daily limit like an upload; the bot replies when a limit is reached) with `source = telegram`, `source_ref = "<chat_id>:<message_id>"`; the reply says received / duplicate with current status and a link to the original / unsupported / too large (`MAX_UPLOAD_BYTES`, Bot API downloads are capped at 20 MB). Unlinked chats get instructions.
- Notifications (worker consumers in `notifications/features/notify.py`, sent through `notifications.ports.TelegramSender`, adapter `infrastructure/telegram.py`): messages about a document go only to its owner: a demo user's document to that user, an organization's document to staff (demo users excluded). `ReviewRequired`, `ExtractionFailed`, `ExportFailed`, `ContractExpiring` go to every such linked active user; `DocumentApproved` (auto / after review) and `DocumentRejected` go only to whoever sent the document: the Telegram chat, or the linked chat of the user whose API key uploaded it (`source = api`, `source_ref` = user id, exposed as `DocumentInfo.api_uploader_id`); web and email uploads get no outcome messages. Each link stores `muted` kinds (`NotificationKind`, empty = all on, so new kinds start enabled), set with `PUT /api/telegram/preferences`. The sender of a Telegram document always gets messages as a reply to their file. HTML messages, values escaped, reasons shortened to 300 chars; every message ends with an `<a>` link (review screen, document page or failed exports) built from `APP_BASE_URL`. Telegram silently drops links to `localhost`, so the local default is `http://paperwise.localhost:5173` (browsers resolve `*.localhost` to this machine, Vite accepts the host).
- Errors: blocked bot / chat not found → skipped and logged; other send errors → raised and retried by the outbox for the whole event, so a broadcast may reach some chats twice. Without `TELEGRAM_BOT_TOKEN` the consumers do nothing and the API reports the bot as not configured.

## Data model

- Secrets stored in the DB (mailbox passwords, webhook target secrets) are Fernet-encrypted with `SECRETS_ENCRYPTION_KEY` (`shared/crypto.py`): mailbox passwords through the `EncryptedText` column type, webhook secrets explicitly in `WebhookConfigIn.to_stored()` / `run_export`. The key list is comma-separated: the first key encrypts, all decrypt, so a new key is prepended and the old one dropped once values are re-encrypted. Required in production; elsewhere a committed dev key is used. Losing the key makes the stored secrets unreadable (re-enter them in the UI).

**documents** — `mailboxes` (see "Email intake"); `documents` (id, file_key, file_hash unique, filename, mime_type, size_bytes, page_count, source, source_ref, doc_type, counterparty_id, status, created_at, updated_at; `counterparty_id` is a copy for list filtering: set from `ValidationCompleted` unless the document is already approved, then from `DocumentApproved`, which is final); `status_history` (document_id, from_status, to_status, reason, at)

**extraction** — `extractions` (id, document_id, attempt, model, prompt_version, input_mode, data jsonb, raw_response jsonb, tokens_in, tokens_out, cost, latency_ms, error, created_at)

**validation** — `validation_runs` (id, document_id, extraction_id unique, decision, counterparty_id, supplier_key, number_key, currency, gross_total, net_total, contract_document_id, created_at); `validation_issues` (run_id, rule_code, field_path, severity, message, params jsonb)

**review** — `review_tasks` (id, document_id, extraction_id, validation_run_id, counterparty_id, status, created_at, completed_at, completed_by, rejection_reason); `field_corrections` (task_id, field_path, old_value, new_value); `approved_documents` (document_id, data jsonb, counterparty_id, approved_by, approved_at)

**contracts** — `analyses` (id, document_id, extraction_id unique, decision, created_at); `issues` (analysis_id, rule_code, severity, field_path, message, params jsonb); `contracts` (document_id pk, approved values, supplier/customer keys, end_date, auto_renewal, approved_at); `reminders` (document_id + days_before pk, sent_at)

**counterparties** — `counterparties` (id, name, tax_id, tax_id_key unique, aliases text[], name_keys text[], created_at, updated_at)

**export** — `export_targets` (id, name, kind, config jsonb, enabled, created_at, updated_at); `export_jobs` (id, document_id, target_id, status, attempts, response_status, response, error, created_at, completed_at)

**notifications** — `telegram_links` (user_id pk, chat_id unique, username, language, linked_at); `telegram_link_codes` (code pk, user_id, expires_at)

**analytics** — `document_metrics` (document_id pk, outcome `approved`/`rejected`, auto_approved, received_at, finished_at, processing_ms, corrections_count, cost) — one row per finished document, upserted by consumers of `DocumentApproved` / `DocumentRejected`; data from other modules comes through `documents.public`, `extraction.public.get_usage`, `review.public.corrections_count`

**evals** — `eval_runs` (id, dataset, dataset_options jsonb, model, prompt_version, label, status, sample_count, summary jsonb, error, started_at, finished_at); `eval_results` (run_id, sample_id unique per run, file, attributes jsonb, expected/actual doc_type, fields_total, field_accuracy, exact_match, field_errors jsonb, expected_issues, issues, missed_issues, decision, expected_decision, data jsonb, model, tokens, cost, latency_ms, error)

**identity** — `users` (id, email unique normalized, password_hash, role, is_active, created_at)

**billing** — `balances` (user_id pk, documents ≥ 0); `orders` (id, user_id, package, price_usd, documents, status, paid_usd, provider, provider_invoice_id, payment_url, created_at, paid_at); `ledger_entries` (id, user_id, documents ±, reason, order_id unique, document_id unique, created_at)

**shared** — `outbox` (id, event_type, payload jsonb, created_at, processed_at, attempts, last_error); `processed_events` (consumer, event_id)

## Email intake

- Mailboxes live in `documents.mailboxes` (name, host, port, use_ssl, username, password (encrypted, write-only in the API), folder, enabled, `last_uid`, `uid_validity`, `last_polled_at`, `last_error`); CRUD at `/api/mailboxes` (`documents/features/mailboxes.py`). Changing host, username or folder resets the position. `owner_id` (null = organization) scopes the API like documents: staff manage the organization's mailboxes, a demo user only their own, at most one (partial unique index, 409 `mailbox_exists`). A demo user's server must be a public host (422 `mailbox_host_not_public`) on port 993 or 143 (422 `mailbox_port_not_allowed`), and the IMAP adapter connects to such mailboxes only after resolving the host to public addresses, to the checked IP itself (`MailboxLocation.public_only`).
- The worker cron `poll_mailboxes_job` runs every minute (`documents/features/poll_mailboxes.py`, `PollMailboxes`). The first poll of a mailbox only stores the current position (`UIDNEXT - 1`): history is never imported. Later polls read messages with UID > `last_uid` (20 per poll); a changed `UIDVALIDITY` resets the position the same way.
- The folder is selected read-only and bodies are fetched with `BODY.PEEK`: nothing is marked seen or changed on the server. Attachments (not `inline`, so signature logos are skipped; at most `MAX_UPLOAD_BYTES`) go through `receive_document` with `source = email`, `source_ref = "<sender>: <subject>"`; unsupported types are skipped. A demo user's mailbox goes through `receive_user_document` (owned, quota, daily limit); a reached limit stops the poll before that message (it is read again next time) and is shown as `last_error`; mailboxes of deactivated owners are skipped. `last_uid` moves after each message together with its documents, so a crash re-reads at most one message and hash dedup absorbs the repeat.
- Errors (login, network, TLS) are stored in `last_error` and shown in the UI; the position is kept and the next tick retries. Adapter: `infrastructure/imap.py` (imap-tools in a thread, explicit UID lists instead of `SEARCH`) behind `documents.ports.MailboxClient`; its value types live in `shared/mail.py`. Checked against GreenMail.
- A mail server is untrusted (a demo user's own): each mailbox poll has a 45 s deadline, enforced by a timer that shuts the socket down (a thread cannot be cancelled, and a server trickling bytes under the 30 s socket timeout would keep every read alive). The adapter first fetches `RFC822.SIZE` for the UID window: messages over 30 MB are not downloaded (returned with `oversized_bytes`, logged and passed), and bodies are fetched one by one until 40 MB per poll. Every byte read is counted, and a literal announced beyond that budget is refused before reading, so a server lying about sizes only fails its own poll. Mailboxes are polled concurrently (3 at a time, separate sessions), and a poll does not start while the previous one still runs.

## API

| Module | Endpoints |
|---|---|
| documents | `GET`/`POST /api/mailboxes`, `PUT`/`DELETE /api/mailboxes/{id}`, `POST /api/documents`, `GET /api/documents`, `GET /api/documents/{id}`, `GET /api/documents/{id}/file`, `GET /api/documents/stream` (SSE) |
| extraction | `GET /api/documents/{id}/extraction`, `POST /api/documents/{id}/extraction/rerun` |
| validation | `GET /api/documents/{id}/issues` |
| review | `GET /api/reviews`, `GET /api/reviews/{id}`, `GET /api/documents/{id}/review` (latest task, `404` if none), `POST /api/reviews/{id}/approve`, `POST /api/reviews/{id}/reject` |
| counterparties | `GET /api/counterparties` (`q` search, `limit`/`offset`), `POST`, `GET`/`PUT`/`DELETE /api/counterparties/{id}` (`409` on a taken tax ID), `GET /api/counterparties/{id}/documents` (approved documents, newest first, via `review.public` + `documents.public`) |
| export | `GET /api/exports` (`status`, `document_id`, paging), `POST /api/exports/{id}/retry`, `GET`/`POST /api/export-targets`, `PUT`/`DELETE /api/export-targets/{id}`, `GET /api/export-targets/google-sheets-account`; `GET /api/exports/download` (XLSX/CSV) |
| notifications | `GET /api/telegram`, `POST /api/telegram/link-code`, `DELETE /api/telegram/link` |
| analytics | `GET /api/analytics/summary` (`days` 1–365, `tz` IANA name; totals, per-day volume, top validation issues via `validation.public.rule_counts`) |
| evals | `GET /api/evals/runs` (`limit`/`offset`, newest first), `GET /api/evals/runs/{id}` (with per-sample results) |
| billing | `GET /api/quota`, `GET /api/billing/packages`, `GET`/`POST /api/billing/orders`, `POST /api/billing/webhook` (public, signed by the payment provider) |
| identity | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` |

## Frontend

- `src/frontend`: Vite + React + TS (strict), Tailwind v4, shadcn/ui (`radix-nova` preset, components in `src/components/ui`), npm.
- Routing: TanStack Router, file-based (`src/routes/`); the Vite plugin generates `src/routeTree.gen.ts` (committed).
- Server state: TanStack Query only; no global client-state store.
- API client: orval generates React Query hooks into `src/api/generated/` (committed) from `openapi.json`, which is exported by `python -m app.openapi`. Backend operation ids are route function names, so they become hook names (`health` → `useHealth`). Regenerate with `npm run api:generate` after any API change.
- All requests go through the `apiFetch` mutator (`src/api/client.ts`): same-origin `/api`, cookies included, non-2xx throws `ApiError`.
- Dev: Vite proxies `/api` to `localhost:8000`; in production Caddy serves the build and proxies `/api`, rejecting request bodies over 25 MB with 413 (FastAPI parses a body before auth runs). Caddy also sets security headers on every response (HSTS, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, no `Server`); the SPA gets a strict CSP (`script-src 'self'`, so the pre-paint theme script is the file `public/theme-init.js`; `style-src` allows inline styles for Radix) with `frame-ancestors 'none'` + `X-Frame-Options: DENY`, while `/api/*` gets only `frame-ancestors 'self'` + `SAMEORIGIN`, because the review screen frames document files and Swagger UI loads from a CDN.
- Theme: light / dark / system. Tailwind `dark:` variant + shadcn CSS variables, toggled by the `.dark` class on `<html>`. Choice stored in `localStorage` (`paperwise-theme`); an inline script in `index.html` applies it before first paint. Code in `src/theme/`.
- i18n: react-i18next, languages `en` (default, fallback) and `ru`. Dictionaries are typed TS objects in `src/i18n/locales/`; `ru` must match the `en` shape and keys are type-checked in `t()`. Detection: `localStorage` (`paperwise-language`), then browser language. All UI strings go through `t()`; document data is shown as extracted, not translated.
- Tests: Vitest + Testing Library (jsdom); `fetch` is stubbed, routes rendered with memory history (`src/test/render.tsx`).
- TypeScript is pinned to 6.0 because typescript-eslint does not support TS 7 yet.

### Screens

1. Inbox — drag-and-drop, file picker or Ctrl+V paste (anywhere on the page; only clipboard files, text is ignored), live feed of statuses.
2. Documents — filterable table; a row opens the document page (`/documents/$id`: file preview, status history, link to the review, export jobs, download). Duplicates (upload, Telegram) link to the original's page.
3. Review — PDF on the left, fields and line items on the right, validation issues highlighted, approve/reject, keyboard shortcuts.
4. Counterparties — registry and document history.
5. Dashboard — volume, STP rate, cost and time per document, frequent issues.
6. Evals — runs and model/prompt comparison.
7. Settings — intake channels, export targets, auto-approval thresholds.

## Evals

- `src/evals` is a separate uv project (heavy dependencies stay out of the backend image).
- Synthetic generator (`python -m generator`): Faker data per country profile (`ru`, `by`, `en`, `de`: language, currency, VAT rates, tax IDs with valid INN/UNP checksums, number and date formats) → Jinja2 HTML templates (`classic`, `modern`, `minimal`, plus `other` for non-invoices) → WeasyPrint PDF. Variants: `text` (born-digital), `scan` (image-only PDF: Augraphy ink/paper noise, slight rotation), `photo` (one JPEG: perspective, background, lighting; multi-page documents fall back to `scan`). Rotation and perspective are done with OpenCV, because Augraphy's `Geometric` distorts text unevenly.
- Document types: `--document-types act=0.1,upd=0.1,waybill=0.1` replaces that share of Russian-language (`ru`, `by`) samples with an act, UPD or waybill (templates `act`, `upd`, `waybill` extend `_document.html.j2`; `doc_type` in the ground truth). They print no due date or bank details, so those truth fields are null and `due_before_issue` is not injected. Default is invoices only; the option does not change the random stream of existing datasets.
- Contract references: `--contract-reference-rate 0.7` makes that share of Russian-language financial documents name the contract they are issued under (`contract_number` / `contract_date` in the truth, null otherwise). The reference is printed in an "Основание" row ("Основание передачи (сдачи) / получения (приемки)" on UPDs), the title ("… по договору № 12/24 от 01.09.2025") or a sentence of the text, with varied number formats, "№"/"N" and date styles. It uses its own random stream, so turning it on changes nothing else in a sample. Default 0.
- Output in `data/generated/<name>/` (git-ignored): `samples/`, `manifest.jsonl` (ground truth, one sample per line), `dataset.json` (options). Every sample has its own seed derived from the dataset seed and index, so ground truth is reproducible and does not depend on the dataset size; `--reference-date` pins issue dates.
- Ground truth is what a perfect reader extracts, in the backend `Invoice` shape (amounts as strings): line fields whose column the template does not print are null; `vat_total` is null for VAT-exempt invoices.
- Defects (default 25% of invoices, one each): `wrong_gross_total`, `wrong_line_net`, `invalid_tax_id` (INN/UNP profiles only), `due_before_issue`; `expected_issues` lists the validation rules that must fire (others, such as `unknown_counterparty`, may also appear). Non-invoices expect `not_invoice`.
- Contracts: `--document-types contract=1 --profiles ru=3,by=1` generates Russian-language contracts (`contract.html.j2`: supply, services, work; preamble, numbered sections, requisites with KPP and bank details). `--defect-rate` is the share of contracts with 1–3 defects: risky clauses the rules read (`auto_renewal`, `no_end_date`, `long_payment_term`, `high_prepayment`, `high_penalty`, `one_sided_penalty`, `one_sided_termination`), clauses only the model's risk flags can find (`price_change`, `unlimited_liability`, expected as `risk_flag:<category>`) and data errors (`invalid_tax_id`, `expired`, `missing_bank_account`). Clean contracts have symmetric penalties ≤ 0.1 %/day, payment ≤ 30 days and an advance < 50 %. Ground truth is the backend `Contract` shape; a term "с момента подписания" has a null `start_date`, a contract without a price has a null currency.
- Dataset: synthetic invoices (templates + Faker + scan noise), public datasets (FATURA, SROIE, CORD), a few anonymized real documents; target 100–200 samples with ground truth.
- Runner: backend entrypoint `python -m app.eval run <dataset dir>` (the backend owns prompts, parsing and rules, so evals measure the production code). Per sample: `extraction.public.extract_file()` (same function the pipeline uses, no documents or outbox involved) → `validation.public.check_document()` → score → one committed `eval_results` row; LLM calls run concurrently (`--concurrency`, default 4), retryable LLM errors are retried 3 times, then the sample counts as failed. The run gets a `summary` at the end; an aborted run stays `failed` with its partial results.
- `check_document()` runs the rules that need no stored data: counterparty, duplicate and anomaly rules are skipped (the supplier is treated as known), no amount limits. "Today" is the dataset's `reference_date`. The expected decision is the same check applied to the ground truth.
- Contracts are checked by `contracts.public.check_contract()` (the pipeline's analysis); each risk flag becomes the issue `risk_flag:<category>`. Contract fields are scored like invoice fields (penalties by position), except free text (`subject`, `payment_terms`, `jurisdiction`, `role`, penalty `text`, `risk_flags`); `auto_renewal: false` and `unilateral_termination: none` count as null, as the rules treat them. The runner warns (`eval_truth_mismatch`) when a sample's expected issues are not raised on its own ground truth.
- Scoring (`evals/domain.py`): fields are flattened to paths (`supplier.name`, `lines[0].net_amount`), lines compared by position; a field counts when it is non-null on either side; amounts compare by value, text after NFKC, quote, whitespace and case normalization. Invoice data of documents classified as `other` is ignored.
- Metrics: doc type accuracy, field accuracy (micro over the run), exact match rate, STP rate and its ceiling (`expected_stp_rate`), unsafe auto-approvals (auto with wrong data), expected issue recall and missed rules, unexpected issues (raised on the extracted data but not on the ground truth: false alarms), wrong fields by path, cost and latency (mean, p95), and a breakdown by variant.
- Results are stored in the `evals` schema (`python -m app.eval list` or `GET /api/evals/runs`) and compared across models (`--model`) and prompt versions.

## Identity

- Session: HS256 JWT (`sub` = user id, `ver` = `users.session_version`, `exp`) in an httpOnly cookie `paperwise_session`, `Path=/api`, `SameSite=Lax` (CSRF protection for the same-origin SPA), `Secure` in production. The user row is loaded on every request, so a deactivated user loses access immediately, and a token whose `ver` differs from the row is rejected. Logout and a password change (CLI `set-password`) increment the version, which revokes every session of the user on all devices (no per-device logout; API keys are separate and unaffected).
- Every API route except health, login and logout requires a user (`main.py` wraps module routers with `Depends(identity.public.current_user)`; checked by `tests/test_auth.py`).
- Deploys (`src/deploy/deploy.sh`, run on the VM by `deploy.yml`) have no downtime: Caddy is a long-lived `caddy` image container that only reloads its config (`caddy reload`), so open connections and TLS survive; the one-shot `web` container copies the build into the `web-dist` volume (`src/frontend/publish.sh`: assets first, `index.html` last and atomically) and keeps hashed assets referenced by the last 5 builds, because routes are code-split and an open tab still lazy-loads chunks of its own build (assets are `immutable`, everything else `no-cache`). The API rolls: a new container starts next to the old one (`--scale api=N+1 --no-recreate`), the old one is stopped once the new one is healthy, and a new container that is not healthy within 2 minutes is removed, leaving the old one serving and failing the deploy. Caddy resolves `api` per connection and retries for up to 30 s (failed connections always, GETs on any transport error), so the swap and a single restart produce no 502; SSE streams reconnect. Worker and bot are recreated in place. Migrations run (`migrate`) while the previous API and worker still serve, so a migration must stay compatible with the previous release (expand first, drop in a later release). Never run plain `docker compose up` for `api` on the VM: it recreates it with downtime.
- Login throttling (`identity/features/login.py`, `RateLimiter` port, adapter `infrastructure/redis_rate_limiter.py`: Redis `INCR` + `EXPIRE NX`, a fixed window started by the first hit): every password login counts against the client IP, failed ones against the email; over `LOGIN_MAX_ATTEMPTS_PER_IP` (30) or at `LOGIN_MAX_FAILURES_PER_EMAIL` (10) per `LOGIN_WINDOW_SECONDS` (900) the login gets `429 too_many_login_attempts` with `Retry-After` before argon2 runs; a success resets the email's count. The email limit lets anyone lock an account's password login for one window (accepted: bounded, and it stops distributed brute force). The client IP comes from `X-Forwarded-For`: uvicorn trusts it (`--forwarded-allow-ips *` in the image) because only Caddy reaches the API and Caddy replaces client-sent values. Concurrent argon2 checks are bounded by the default thread pool, so memory is bounded too.
- Users are created with a CLI (`python -m app.modules.identity.cli`); roles `admin` / `reviewer` / `demo` are not enforced yet.
- Google sign-in (authorization code flow): `GET /api/auth/google/login?redirect=` sets a short-lived `paperwise_oauth_state` cookie (`<state>:<path>`, `Path=/api/auth/google/callback`) and redirects to Google; the callback checks the state, exchanges the code and verifies the ID token (`GoogleSignIn` port, adapter `infrastructure/google_sign_in.py`, google-auth + httpx2), then sets the normal session cookie. Users are found by `google_sub`, else by a verified email (links only a `demo` account; a staff account with that email is refused with `/login?error=google_password`, so whoever controls the address at Google cannot take it over), else created with role `demo` and no password. Any other failure redirects to `/login?error=google`. `GET /api/auth/options` tells the UI whether Google is configured (`GOOGLE_CLIENT_ID/SECRET`); the redirect URI is `GOOGLE_REDIRECT_URI` or `APP_BASE_URL` + `/api/auth/google/callback`.
- API keys: a user creates personal keys (`identity.api_keys`, at most 10) and calls the API with `Authorization: Bearer pw_<32 random bytes>`. `load_current_user` takes the Bearer key when present, else the session cookie, so every protected route accepts both; a key acts as its owner (role, quota, data scope). Only the SHA-256 hash and a short hint are stored; the key is returned once. `last_used_at` is written at most every 5 minutes. Actions that would outlive a key's revocation accept only the session cookie and answer `403 browser_session_required` to a key: key management (`/api/api-keys`, `SessionUserDep`), `POST /api/telegram/link-code`, creating/updating export targets and mailboxes (`identity.public.SessionCurrentUserDep`); revoking deletes the row. OpenAPI and Swagger UI are served at `/api/openapi.json` and `/api/docs` so they pass the reverse proxy; the frontend's guide lives at `/developers` (not `/api-*`: the dev proxy matches `/api` as a prefix). An upload authenticated with a key gets source `api` (`identity.public.ApiKeyRequestDep`); `GET /api/quota` reports the caller's document quota.
- Demo quota: `users.documents_uploaded` is incremented by `identity.public.use_document_quota()` inside the upload transaction, only for new files (duplicates are free) and only for `demo` users (atomic `UPDATE ... WHERE documents_uploaded < limit`); at `DEMO_DOCUMENT_QUOTA` the upload gets 403. `/api/auth/me` and login return `document_quota` (null for unlimited users).
- Demo daily limit (bounds LLM spend): new demo documents across all demo users per UTC day are capped by `DEMO_DAILY_DOCUMENT_LIMIT` (default 200, about $0.2/day); the upload slice keeps a per-day counter (`documents.demo_daily_intake`, so deleting a document does not free its place), checked and incremented under a transaction advisory lock, and answers 429. Staff uploads, duplicates and reruns are not counted (reruns are possible only after a failure). Staff see today's usage in the analytics summary (`demo_daily`: limit, used, remaining, `resets_at`; null for demo users) through `documents.public.demo_documents_accepted_today`, the same count the limit uses.

## Billing

- One-time document packages, no subscription (crypto has no recurring charge); packages are constants in `billing/domain.py`, an order copies price and size. One unit = one new document; duplicates and reruns are free, purchased documents do not expire.
- Intake (`receive_user_document`) first uses the free quota and the shared daily limit inside a savepoint; when either is used up it charges `billing.public.spend_purchased_document` in the same transaction as the document. So purchased documents neither take places of the daily limit nor are stopped by it.
- `ledger_entries` records every credit and charge; `balances` is their sum, kept for an atomic `UPDATE ... WHERE documents > 0`.
- Payments go through the `PaymentProvider` port (value types in `shared/payments.py`): an order is committed first, then the invoice is created; the provider confirms with a signed webhook. The order row is locked and `paid` is the only final status, so repeated, concurrent or late webhooks credit once, and an underpaid or expired order is credited once the full amount arrives.
- `PAYMENT_PROVIDER` unset disables purchases; `fake` (`infrastructure/fake_payments.py`) takes no money and is refused in production.
- `nowpayments` (`infrastructure/nowpayments.py`): hosted invoice priced in USD, the payer picks the coin. The webhook (IPN) signature is HMAC-SHA512 over the body with sorted keys and numbers exactly as sent. `finished` counts as the full price from 99 % of the amount, `partially_paid` never does. Repeated and wrong-asset deposits (`parent_payment_id`) are logged as `payment_needs_manual_check` and not credited, and NOWPayments sends nothing about money that arrives after a payment expired; after checking the NOWPayments dashboard such an order is credited by hand with `python -m app.modules.billing.cli settle <order id>`. The sandbox (`NOWPAYMENTS_SANDBOX`) simulates payments with nothing actually paid, so there `finished` alone is trusted; it is refused in production.
- `BILLING_TEST_PACKAGE=true` adds a package of 10 documents for $0.10 for checking live payments; every buyer sees it, so it is on only during a check.
- Staff have no limit and cannot order (409); ordering needs a browser session, at most 10 orders per hour.

## Data ownership (demo isolation)

- `documents.owner_id` and `counterparties.owner_id` hold the demo user's id; null is the organization (all staff share it). `identity.public.owner_scope(user)` gives the owner of new data, `sees_all_data(user)` is true for staff.
- Visibility: staff see every document, a demo user only their own; someone else's document is a 404. Other modules check through `documents.public.get_visible_document()` and filter lists with `documents.public.visible_document_ids(user)` (a subquery, None = all), so no module copies the owner.
- Duplicates are unique per `(owner_id, file_hash)` (`NULLS NOT DISTINCT`). Counterparty matching, registry learning, supplier memory and validation history (duplicates, anomalies) work within the owner of the document being processed (`documents.public.document_ids_owned_by(owner_id)`); a tax ID is unique per registry.
- Counterparties API: staff list the organization's registry, a demo user their own; get/edit by id is allowed for staff on any registry. Approve accepts only a `counterparty_id` the reviewer can see (422 otherwise); review asks through its `CounterpartyAccess` port (adapter `app/counterparty_access.py`, because counterparties already depends on review). An approval that links an entry of another registry (staff reviewing a demo document) does not teach it, and a counterparty's approved history (the Counterparties page and supplier memory) lists only documents of the registry's owner.
- Export targets have `owner_id` (null = organization): `export.queue_exports` sends a document only to enabled targets of its own owner, so a demo user's documents go only to their own target. Target CRUD, jobs list, retry and download are scoped the same way (`export.queries.owned_by`). A demo user may have one target (partial unique index, 409 `target_exists`), Google Sheets only (422 `target_kind_not_allowed`), whose Drive owner is their own Google account (`files.get?fields=owners` through `SheetsClient.get_owner_emails`, scope `drive.metadata.readonly`, case-insensitive email match; else 422 `spreadsheet_not_owned`, Drive 404 → 422 `spreadsheet_not_shared`, other Drive errors or no service account → 503 `spreadsheet_check_failed`), and not one already used by another owner (422 `spreadsheet_in_use`), because the shared service account can write to every spreadsheet shared with it. The owner is checked on create and update; saves of one spreadsheet id are serialized with a transaction advisory lock, so two owners cannot both pass the in-use check. The Drive API must be enabled in the service account's GCP project.
- Administration is staff-only: `identity.public.require_staff` (403 for `demo`, documented as `STAFF_ONLY`) guards evals and extraction settings; `tests/test_demo_access.py` checks that exactly these routes are guarded. The UI hides Evals for demo users and redirects that path to `/`; Settings shows them only their own connections (Telegram, mailbox, Google Sheet), Exports only their own jobs.
- Analytics covers the user's own scope (`owner_scope`: a demo user's documents, the organization's for staff). LLM costs are staff-only: the analytics summary and the extraction endpoint return them as null to demo users; the dashboard shows a demo user's remaining quota instead. The status SSE payload carries `owner_id`; a demo user's stream skips other owners' events.


- Secrets only in `.env` (git-ignored); `.env.example` lists names. Key files (the Google service account key) live in `/opt/paperwise/secrets/` on the VM, mounted read-only into backend containers at `/run/secrets/paperwise/` (owned by uid 1000, the container user).
- Synthetic data only for the public demo. For real clients: masking, self-hosted model option, retention policy.
