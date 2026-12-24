<p align="center">
  <img src="docs/screenshots/en/01-inbox.png" alt="Paperwise inbox" width="800">
</p>

<h1 align="center">Paperwise</h1>

<p align="center">AI-powered processing of incoming business documents: an LLM extracts the data, rules check it, people review only what looks wrong.</p>

<p align="center"><b>English</b> · <a href="docs/README.ru.md">Русский</a></p>

[![CI](https://github.com/SubochArtem/Paperwise/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SubochArtem/Paperwise/actions/workflows/ci.yml)
[![Deploy](https://github.com/SubochArtem/Paperwise/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/SubochArtem/Paperwise/actions/workflows/deploy.yml)
[![Live demo](https://img.shields.io/website?url=https%3A%2F%2Fvashsait.duckdns.org&label=demo&up_message=online&down_message=offline)](https://vashsait.duckdns.org)
[![Last commit](https://img.shields.io/github/last-commit/SubochArtem/Paperwise/main)](https://github.com/SubochArtem/Paperwise/commits/main)

[![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](#tech-stack)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](#tech-stack)
[![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)](#tech-stack)
[![React 19](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)](#tech-stack)
[![TypeScript 6](https://img.shields.io/badge/TypeScript-6-3178C6?logo=typescript&logoColor=white)](#tech-stack)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](#cicd-and-deployment)

Invoices, acts, UPDs, waybills and contracts arrive by upload, email, Telegram or API. An LLM extracts the data, rule-based checks validate it, and a person reviews only the doubtful documents. Approved documents are exported to a spreadsheet, a webhook or Google Sheets; contracts are checked for risky clauses and kept in a registry.

**Live demo:** https://vashsait.duckdns.org. Sign in with any Google account to get 20 demo documents. Demo data is visible only to you.

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [Testing](#testing)
- [CI/CD and deployment](#cicd-and-deployment)
- [Project structure](#project-structure)

## Features

- **Four ways in:** drag and drop, an IMAP mailbox, a Telegram bot and an API with personal keys. Repeated files are recognized by their hash.
- **LLM extraction** from the PDF text layer or page images, with tokens, cost and prompt version recorded for every document.
- **Rule-based validation:** totals, VAT, tax IDs, dates, duplicates, amount anomalies and the counterparty registry.
- **Human review only when needed:** the original next to the extracted fields, with problems highlighted. Clean documents are approved automatically.
- **Contracts:** term, payment, penalty and termination checks, LLM risk flags with exact quotes, a registry with expiry reminders, and invoices checked against it.
- **Export** to a signed webhook, Google Sheets, XLSX or CSV, with retries.
- **Live statuses and a dashboard:** straight-through rate, LLM cost per document, processing time and the most common issues.
- **Measured quality:** evals on synthetic and real documents, with side-by-side comparison of runs.
- **Paid document packages:** one-time crypto payments through NOWPayments, with a balance and order history.
- **Isolated demo accounts** with Google sign-in, English and Russian UI, light and dark themes.

<details>
<summary><b>Detailed feature guide with screenshots</b></summary>

#### Sign-in

Staff sign in with a password. Anyone can try the demo with Google. Demo users get a document quota and see only their own data. They can connect their own Telegram chat, mailbox and Google Sheet, but cannot reach the administration pages.

![Login](docs/screenshots/en/00-login.png)

#### Inbox and documents

Drop PDF, PNG or JPEG files, or paste them with Ctrl+V. Statuses update live (server-sent events). A file uploaded twice is recognized by its hash and does not create a second document. The documents list can be searched by file name and filtered by status, source, document type, counterparty and receipt date; the filters live in the URL, so a filtered view can be bookmarked or shared.

A document can be deleted from its page once processing is over: the file, the extracted data, the review and the export history go with it. Data already sent to export targets stays there, and deleting does not give back demo quota.

![Documents](docs/screenshots/en/02-documents.png)

The document page shows the file, its metadata, validation issues, the full status history, the export jobs, and the latest extraction: prompt, model, tokens, cost and the extracted fields with problem fields highlighted.

![Document](docs/screenshots/en/03-document.png)

#### Review

Documents with validation errors go to the review queue.

![Review queue](docs/screenshots/en/04-review-queue.png)

The review screen puts the original next to the extracted data. Issues are highlighted on the fields they refer to. The reviewer fixes the values, links the counterparty, then approves or rejects. Corrections are stored as a field diff.

![Review](docs/screenshots/en/05-review.png)

#### Contracts

A contract gets its own extraction: parties with requisites, subject, price and VAT, term, auto-renewal, prepayment and payment terms, penalties, jurisdiction and termination. Rules check for missing parties or tax IDs, expiry, auto-renewal, payment later than 30 days, penalties above 0.1 % per day, and penalties or termination rights for one side only. The LLM adds clauses that deserve a lawyer's look, each with the exact quote and the side it works against. A contract with any finding goes to review, where the reviewer can correct every field.

![Contract review](docs/screenshots/en/18-contract-review.png)

Approved contracts form a registry sorted by end date, with their state: active, expiring soon, expired or open-ended. Invoices are then checked against the supplier's contracts. The contract an invoice names ("Основание: договор № 15 от 13.02.2023", also in UPD and TORG-12 forms and acts) is matched by number, otherwise the most recent contract in force is used; an invoice naming a contract missing from the registry, dated outside the contract's term, in another currency or pushing the total invoiced under a contract above its price goes to review; a supplier without a contract and a buyer other than the contract's customer are flagged as warnings.

![Contracts](docs/screenshots/en/19-contracts.png)

#### Counterparties

The registry of suppliers learns from approvals: new suppliers, aliases and missing tax IDs. Incoming documents are matched by tax ID, then by fuzzy name. An unknown supplier or a tax ID mismatch sends the document to review.

![Counterparties](docs/screenshots/en/06-counterparties.png)

![Counterparty](docs/screenshots/en/07-counterparty.png)

#### Exports

Every approved document is delivered to each enabled target: an HMAC-signed webhook or Google Sheets. Delivery is retried, and failed jobs can be resent by hand. Approved invoices can also be downloaded as XLSX or CSV for a date range.

![Exports](docs/screenshots/en/08-exports.png)

#### Dashboard

The dashboard shows volume, straight-through rate, LLM cost per document, median processing time and the most frequent validation issues. Demo users see the same statistics for their own documents, without LLM costs, plus how many demo documents they have left. Staff also see how much of the shared daily demo limit is left today: all demo users together can add 200 new documents per UTC day (`DEMO_DAILY_DOCUMENT_LIMIT`), after which uploads get 429 until midnight UTC.

![Dashboard](docs/screenshots/en/09-dashboard.png)

#### Email intake

Point Paperwise at any IMAP mailbox, such as a shared `invoices@` address. For Gmail, use an app password. Mailboxes are added on the Settings page, polled every minute and opened read-only, so nothing is marked as read or deleted. Messages already in the folder when the mailbox is added are skipped. Only new mail is processed. Demo users can connect one mailbox of their own (public IMAP servers on ports 993 and 143 only); its documents are theirs and count against their quota.

![Add a mailbox](docs/screenshots/en/16-mailbox-form.png)

A supplier sends an invoice as usual:

![Invoice email in Gmail](docs/screenshots/gmail-invoice-email.png)

Every PDF, PNG or JPEG attached to a new email becomes a document with the source "Email". It then goes through the same extraction, validation and review as an upload.

![Document received by email](docs/screenshots/en/15-email-document.png)

#### Google Sheets export

Create a spreadsheet, share it with the service account shown in the form, then add it as an export target. Each approved invoice is appended as one row to the invoices sheet. Its line items go to an optional second sheet. Missing sheets are created with a header row. Demo users can connect one spreadsheet owned by the Google account they signed in with and get only their invoices there; they also see their own export jobs and can download their approved invoices.

![Google Sheets target](docs/screenshots/en/17-google-sheets-target.png)

Invoices sheet: document, file, approval time, number, dates, currency, supplier, buyer and totals.

![Invoices in Google Sheets](docs/screenshots/google-sheets-invoices.png)

Line items sheet: one row per invoice line with quantity, unit, price, net, VAT and gross amounts.

![Line items in Google Sheets](docs/screenshots/google-sheets-lines.png)

#### Telegram bot

Link a chat from Settings with a one-time link, then send invoices to the bot as files or photos. The bot replies to each document with its outcome. It also notifies linked users when a document needs review or fails to process, and reminds them 30, 7 and 1 days before a contract ends (renewing contracts excluded). Messages go only to the document's owner: demo users hear about their own documents, staff about the organization's. Documents sent with an API key get their outcome in Telegram too. Settings let each user choose which messages to receive. Demo users can link their own chat too; documents sent to the bot count against their quota.

![Telegram bot](docs/screenshots/telegram-bot.png)

#### Billing

When the free documents run out, a user can buy a package: 400 documents for $5, 2,000 for $20 or 6,000 for $50. It is a one-time payment in cryptocurrency on the NOWPayments page, without a subscription. Documents are credited once the payment is confirmed, do not expire and are not stopped by the shared daily demo limit. The $5 package cannot be paid in USDT TRC20, whose minimum payment is higher. The page shows the balance and the orders; the upload area, the dashboard and the Telegram bot link to it.

![Billing](docs/screenshots/en/21-billing.png)

The upload area shows how many documents are left and how many of them are purchased.

![Balance in the inbox](docs/screenshots/en/22-inbox-balance.png)

```mermaid
sequenceDiagram
    actor U as User
    participant P as Paperwise
    participant N as NOWPayments
    U->>P: Choose a package
    P->>N: Create an invoice in USD
    P-->>U: Redirect to the payment page
    U->>N: Pay in a chosen coin
    N-)P: Signed webhook
    P->>P: Check signature and amount, credit once
```

Money that comes short or as a second transfer is not credited automatically: an administrator checks it and runs `uv run python -m app.modules.billing.cli settle <order id>`.

Settings in `.env` (purchases are off until `PAYMENT_PROVIDER` is set):

| Variable | Purpose |
| --- | --- |
| `PAYMENT_PROVIDER` | `nowpayments`, or `fake` for local development |
| `NOWPAYMENTS_API_KEY`, `NOWPAYMENTS_IPN_SECRET` | Keys from the NOWPayments account |
| `NOWPAYMENTS_SANDBOX` | `true` for test payments without real money; refused in production |
| `BILLING_TEST_PACKAGE` | `true` also sells 10 documents for $0.10, to check live payments |
| `SUPPORT_EMAIL` | Contact shown to buyers |

#### API access

Connect your own systems and scripts: create a personal API key in Settings → API keys and send it as `Authorization: Bearer pw_...`. A key acts as its owner, with the same access, data and document quota; it is shown once, can be revoked at any time, and cannot create other keys, link Telegram or set up export targets and mailboxes (these need a browser sign-in, so a leaked key leaves nothing behind once revoked). A failed document can be rerun; each document gets 3 extraction attempts in total. Documents sent with a key get the source `api`. `GET /api/quota` returns the remaining document quota (free and purchased), and `GET /api/documents` filters by `source`, `status` and `updated_since` for polling (and by `q`, `doc_type`, `counterparty_id`, `received_from` / `received_before`). A short guide with ready-to-run examples is at `/developers` (linked from the API keys section); the full interactive reference is at `/api/docs`.

```bash
curl -H "Authorization: Bearer $PAPERWISE_API_KEY" -F file=@invoice.pdf https://<host>/api/documents
curl -H "Authorization: Bearer $PAPERWISE_API_KEY" https://<host>/api/documents/<id>
curl -H "Authorization: Bearer $PAPERWISE_API_KEY" https://<host>/api/quota
```

![API guide](docs/screenshots/en/20-developers.png)

#### Settings

Settings cover supplier memory, Telegram, mailboxes, export targets and API keys; demo users see only their own Telegram, mailbox and API keys. Supplier memory re-reads a document from a known supplier with that supplier's previously approved invoices as examples.

![Settings](docs/screenshots/en/13-settings.png)

#### Evals

Extraction quality is measured on synthetic invoices, acts, UPDs and waybills (some of them name the contract they are issued under, in the "Основание" row, the title or the text), on synthetic contracts with planted risky clauses (auto-renewal, one-sided penalties or termination, price changes, unlimited liability, expired terms and more), on 29 real filled-in samples (invoices, UPDs, TORG-12 waybills, acts) and on 12 real contracts (supply, services, work, lease; signed contracts and companies' drafts) with hand-checked ground truth. Each run reports field accuracy, exact matches, straight-through rate, unsafe auto-approvals, issues found and false alarms, cost and latency. Two runs can be compared side by side. Runs are started from the CLI.

![Eval runs](docs/screenshots/en/10-evals.png)

![Eval run](docs/screenshots/en/11-eval-run.png)

![Run comparison](docs/screenshots/en/12-eval-compare.png)

#### Themes and languages

The UI comes in light and dark themes, in English and Russian.

![Dark theme](docs/screenshots/en/14-dark-theme.png)

</details>

## Screenshots

| Documents | Document |
| --- | --- |
| ![Documents](docs/screenshots/en/02-documents.png) | ![Document](docs/screenshots/en/03-document.png) |

| Review queue | Review |
| --- | --- |
| ![Review queue](docs/screenshots/en/04-review-queue.png) | ![Review](docs/screenshots/en/05-review.png) |

| Contract review | Contracts |
| --- | --- |
| ![Contract review](docs/screenshots/en/18-contract-review.png) | ![Contracts](docs/screenshots/en/19-contracts.png) |

| Dashboard | Counterparties |
| --- | --- |
| ![Dashboard](docs/screenshots/en/09-dashboard.png) | ![Counterparties](docs/screenshots/en/06-counterparties.png) |

| Billing | Balance in the inbox |
| --- | --- |
| ![Billing](docs/screenshots/en/21-billing.png) | ![Balance in the inbox](docs/screenshots/en/22-inbox-balance.png) |

| Eval run | Dark theme |
| --- | --- |
| ![Eval run](docs/screenshots/en/11-eval-run.png) | ![Dark theme](docs/screenshots/en/14-dark-theme.png) |

## Architecture

Paperwise is a modular monolith. The API, the worker and the bot run from one codebase and share one database, where each module owns its own schema.

```mermaid
flowchart TB
    User(["Browser"])
    Mail(["Mailbox"])
    Tg(["Telegram"])
    Script(["Scripts and systems"])

    subgraph VM["Docker Compose"]
        Caddy["Caddy<br/>HTTPS, serves the React app"]
        Api["api<br/>FastAPI: REST + SSE"]
        Bot["bot<br/>aiogram"]
        Worker["worker<br/>arq: outbox, pipeline, cron"]
        Pg[("PostgreSQL<br/>data + outbox")]
        Redis[("Redis<br/>job queue, login limits")]
        S3[("SeaweedFS S3<br/>original files")]
    end

    LLM["DeepSeek<br/>reads text or page images"]
    Out["Webhook, Google Sheets"]

    User -- HTTPS --> Caddy
    Script -- "API key" --> Caddy
    Caddy -- "/api" --> Api
    Tg <-- "files, chat linking" --> Bot
    Mail -- "IMAP" --> Worker
    Api --> Pg & S3 & Redis
    Bot --> Pg & S3
    Worker --> Pg & S3
    Worker <-- "jobs" --> Redis
    Worker --> LLM
    Worker --> Out
    Worker --> Tg
```

### How a document is processed

Modules react to each other's events. An event is saved to the outbox in the same transaction as the data, then the worker delivers it with retries, and handlers skip repeated deliveries. The diagram shows the main path for an invoice; contracts take an extra analysis step in `contracts`.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant D as documents
    participant E as extraction
    participant V as validation
    participant R as review
    participant X as export

    U->>D: Upload, email, Telegram or API
    D-)E: DocumentReceived
    E->>E: LLM reads the text or images
    E-)V: ExtractionCompleted
    V->>V: Rules and counterparty matching
    V-)R: ValidationCompleted
    alt No issues
        R->>R: Approve automatically
    else Issues found
        R-)D: ReviewRequired
        U->>R: Correct and approve
    end
    R-)X: DocumentApproved
    X->>X: Webhook, Google Sheets
    X-)D: ExportCompleted
    D-->>U: Live status over SSE
```

### Document lifecycle

Only the `documents` module changes a status, and every change is kept in the history.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> received
    received --> extracting
    extracting --> validating
    validating --> approved: no issues
    validating --> needs_review: issues found
    needs_review --> approved: reviewer
    needs_review --> rejected
    approved --> exported
    extracting --> failed: retries exhausted
    failed --> extracting: rerun
    exported --> [*]
    rejected --> [*]
```

### Modules

| Module | Responsibility |
| --- | --- |
| `documents` | Intake, file storage, deduplication, document status |
| `extraction` | Classification, LLM calls, prompt versions, raw responses |
| `validation` | Validation rules, automatic approval or review decision |
| `review` | Review queue, corrections, final approved data |
| `counterparties` | Counterparty registry, matching, aliases |
| `contracts` | Contract analysis, registry of approved contracts |
| `export` | Webhook, Google Sheets, XLSX/CSV |
| `notifications` | Telegram chat linking, bot intake, notifications |
| `analytics` | Dashboard metrics |
| `evals` | Extraction quality runs |
| `billing` | Document packages, orders, payments, purchased balance |
| `identity` | Users, sign-in, roles, API keys, demo quota |

**Boundaries**

- Another module can be used only through its `public.py` (synchronous queries) or `events.py` (asynchronous events). CI checks this with import-linter.
- A module writes only to its own Postgres schema, and there are no foreign keys between modules.
- Business rules are pure functions in `domain.py`. External services (LLM, storage, mail, exports) sit behind ports, so a provider can be replaced.

More in [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tech stack

**Backend**

- Python 3.14, FastAPI, Pydantic
- PostgreSQL, SQLAlchemy (async), Alembic
- Redis + arq (background jobs, transactional outbox), SeaweedFS (S3)
- DeepSeek behind the `LLMProvider` port, PyMuPDF
- NOWPayments (crypto payments) behind the `PaymentProvider` port
- aiogram (Telegram), imap-tools (email), openpyxl (XLSX)

**Frontend**

- React 19, TypeScript, Vite
- TanStack Router and Query, Tailwind CSS 4, shadcn/ui
- orval (API client generated from OpenAPI), i18next (English, Russian)

**Infrastructure**

- Docker Compose, Caddy (automatic HTTPS)
- GitHub Actions, GitHub Container Registry, Azure VM
- structlog, GlitchTip (self-hosted error tracking)

## Getting started

You need Docker, [uv](https://docs.astral.sh/uv/), Node.js and a DeepSeek API key.

**1. Infrastructure:** Postgres on `:5432`, Redis on `:6379`, S3 on `:8333`.

```bash
cd src/deploy
docker compose up -d --wait
```

**2. Backend**

```bash
cd src/backend
cp .env.example .env                   # set DEEPSEEK_API_KEY
uv sync
uv run alembic upgrade head
uv run python -m app.modules.identity.cli create-user you@example.com --role admin
uv run uvicorn app.main:app --reload --timeout-graceful-shutdown 3
uv run arq app.worker.WorkerSettings   # in another terminal
uv run python -m app.bot               # optional, needs TELEGRAM_BOT_TOKEN
```

**3. Frontend**

```bash
cd src/frontend
npm install
npm run dev                            # http://localhost:5173
```

## Testing

Backend integration tests start a real PostgreSQL with Testcontainers, so Docker must be running. The LLM and other external services are replaced with fakes.

```bash
cd src/backend && uv run ruff check . && uv run mypy app tests migrations conftest.py && uv run lint-imports && uv run pytest
cd src/frontend && npm run check
cd src/evals && uv sync && uv run pytest
```

Extraction quality is measured separately: `uv run python -m app.eval run <dataset>` from `src/backend` calls the real LLM and stores the run for the Evals page.

## CI/CD and deployment

Production runs with Docker Compose on one Azure VM. Every merge to `main` that passes CI is deployed automatically and without downtime.

```mermaid
flowchart TB
    PR["Pull request"] --> CI
    Merge["Merge to main"] --> CI

    subgraph CI["GitHub Actions: CI"]
        direction TB
        B["backend<br/>ruff, mypy, import-linter, pytest"]
        F["frontend<br/>eslint, tsc, vitest, build,<br/>API client is up to date"]
        E["evals<br/>ruff, mypy, pytest"]
    end

    CI -- "main only, all green" --> Build

    subgraph CD["GitHub Actions: Deploy"]
        direction LR
        Build["Build images<br/>paperwise-backend, paperwise-web"] --> Ssh["Copy configs over SSH"]
    end

    Build -- ":sha, :latest" --> GHCR[("GitHub Container<br/>Registry")]
    Ssh -- "deploy.sh" --> VM

    subgraph VM["Azure VM: /opt/paperwise"]
        direction LR
        M["Run migrations"] --> N["Start the new API,<br/>wait until healthy"] --> O["Stop the old API"]
    end

    GHCR -- "pull" --> VM
```

| Event | Workflow | What happens |
| --- | --- | --- |
| Pull request | [`ci.yml`](.github/workflows/ci.yml) | Linters, type checks, module boundaries, tests, the frontend build, and a check that the generated API client is up to date. Nothing is published. |
| Push to `main` | [`ci.yml`](.github/workflows/ci.yml), then [`deploy.yml`](.github/workflows/deploy.yml) | After CI succeeds, two images are pushed to GHCR, tagged with the commit SHA and `latest`. The configs are copied to the VM, which runs `deploy.sh`. |
| Manual run | [`deploy.yml`](.github/workflows/deploy.yml) | Builds and deploys the selected branch without waiting for CI. |

**No downtime.** The new API container starts next to the old one, and the old one stops only after the new one is healthy. If the new container does not become healthy, it is removed and the old one keeps serving. Caddy reloads its config without dropping connections. Migrations run while the old API still works, so they must stay compatible with it.

### Server setup

1. Create a Linux VM with Docker Engine and the Compose plugin, open ports 22, 80 and 443, and point a domain and its `errors.` subdomain (GlitchTip) at it.
2. Create `/opt/paperwise/.env` from [`src/deploy/.env.example`](src/deploy/.env.example). Keep a copy of `SECRETS_ENCRYPTION_KEY`: without it, saved mailbox passwords and webhook secrets cannot be read.
3. In GitHub, add these secrets:

   | Secret | Value |
   | --- | --- |
   | `DEPLOY_HOST`, `DEPLOY_USER` | Server address, and a user who owns `/opt/paperwise` and can run Docker |
   | `DEPLOY_SSH_KEY` | Private key for that user |
   | `DEPLOY_KNOWN_HOSTS` | Output of `ssh-keyscan -t ed25519 <DEPLOY_HOST>` |
   | `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` | Read-only Docker Hub token, to avoid its anonymous pull limit |

4. Run the **Deploy** workflow, then create the first user on the server:

   ```bash
   cd /opt/paperwise
   docker compose -f docker-compose.prod.yml exec api python -m app.modules.identity.cli create-user you@example.com --role admin
   ```

Do not run `docker compose up` for the `api` service on the server: `deploy.sh` manages its containers. `GET /api/health` shows that the API is running, and `GET /api/health/ready` also checks the database and the event backlog.

## Project structure

```text
Paperwise/
├── .github/workflows/       # CI and deploy
├── docs/                    # architecture, status, screenshots
└── src/
    ├── backend/
    │   ├── app/
    │   │   ├── modules/     # 11 modules, one file per feature slice
    │   │   ├── infrastructure/  # adapters: LLM, S3, IMAP, Telegram, Google Sheets, webhook
    │   │   ├── shared/      # settings, database, outbox, events, logging
    │   │   ├── main.py      # API
    │   │   ├── worker.py    # background worker
    │   │   └── bot.py       # Telegram bot
    │   └── migrations/
    ├── frontend/            # React app
    ├── evals/               # synthetic document generator and datasets
    └── deploy/              # Docker Compose (dev and prod), Caddyfile, deploy script
```
