# Paperwise

**English** · [Русский](docs/README.ru.md)

AI-powered processing of incoming business documents. Invoices, acts, UPDs, waybills and contracts arrive by upload, email or Telegram. An LLM extracts the data, rule-based checks validate it, and a person reviews only what looks wrong. Approved documents are exported to a spreadsheet, a webhook or Google Sheets; contracts are checked for risky clauses and kept in a registry.

**Live demo:** https://vashsait.duckdns.org. Sign in with any Google account to get 20 demo documents. Demo data is visible only to you.

![Inbox](docs/screenshots/en/01-inbox.png)

## How it works

```
intake (upload · email · Telegram)
  → extraction (LLM reads the PDF text layer or page images)
  → validation (totals, VAT, tax IDs, dates, duplicates, amount anomalies, counterparty registry)
     contracts: term, requisites, payment terms, penalties, termination + LLM risk flags
  → automatic approval, or human review
  → export (webhook · Google Sheets · XLSX/CSV)
```

## Features

### Sign-in

Staff sign in with a password. Anyone can try the demo with Google. Demo users get a document quota and see only their own data. They can connect their own Telegram chat, mailbox and Google Sheet, but cannot reach the administration pages.

![Login](docs/screenshots/en/00-login.png)

### Inbox and documents

Drop PDF, PNG or JPEG files, or paste them with Ctrl+V. Statuses update live (server-sent events). A file uploaded twice is recognized by its hash and does not create a second document. The documents list can be searched by file name and filtered by status, source, document type, counterparty and receipt date; the filters live in the URL, so a filtered view can be bookmarked or shared.

A document can be deleted from its page once processing is over: the file, the extracted data, the review and the export history go with it. Data already sent to export targets stays there, and deleting does not give back demo quota.

![Documents](docs/screenshots/en/02-documents.png)

The document page shows the file, its metadata, validation issues, the full status history, the export jobs, and the latest extraction: prompt, model, tokens, cost and the extracted fields with problem fields highlighted.

![Document](docs/screenshots/en/03-document.png)

### Review

Documents with validation errors go to the review queue.

![Review queue](docs/screenshots/en/04-review-queue.png)

The review screen puts the original next to the extracted data. Issues are highlighted on the fields they refer to. The reviewer fixes the values, links the counterparty, then approves or rejects. Corrections are stored as a field diff.

![Review](docs/screenshots/en/05-review.png)

### Contracts

A contract gets its own extraction: parties with requisites, subject, price and VAT, term, auto-renewal, prepayment and payment terms, penalties, jurisdiction and termination. Rules check for missing parties or tax IDs, expiry, auto-renewal, payment later than 30 days, penalties above 0.1 % per day, and penalties or termination rights for one side only. The LLM adds clauses that deserve a lawyer's look, each with the exact quote and the side it works against. A contract with any finding goes to review, where the reviewer can correct every field.

![Contract review](docs/screenshots/en/18-contract-review.png)

Approved contracts form a registry sorted by end date, with their state: active, expiring soon, expired or open-ended. Invoices are then checked against the supplier's contracts. The contract an invoice names ("Основание: договор № 15 от 13.02.2023", also in UPD and TORG-12 forms and acts) is matched by number, otherwise the most recent contract in force is used; an invoice naming a contract missing from the registry, dated outside the contract's term, in another currency or pushing the total invoiced under a contract above its price goes to review; a supplier without a contract and a buyer other than the contract's customer are flagged as warnings.

![Contracts](docs/screenshots/en/19-contracts.png)

### Counterparties

The registry of suppliers learns from approvals: new suppliers, aliases and missing tax IDs. Incoming documents are matched by tax ID, then by fuzzy name. An unknown supplier or a tax ID mismatch sends the document to review.

![Counterparties](docs/screenshots/en/06-counterparties.png)

![Counterparty](docs/screenshots/en/07-counterparty.png)

### Exports

Every approved document is delivered to each enabled target: an HMAC-signed webhook or Google Sheets. Delivery is retried, and failed jobs can be resent by hand. Approved invoices can also be downloaded as XLSX or CSV for a date range.

![Exports](docs/screenshots/en/08-exports.png)

### Dashboard

The dashboard shows volume, straight-through rate, LLM cost per document, median processing time and the most frequent validation issues. Demo users see the same statistics for their own documents, without LLM costs, plus how many demo documents they have left. Staff also see how much of the shared daily demo limit is left today: all demo users together can add 200 new documents per UTC day (`DEMO_DAILY_DOCUMENT_LIMIT`), after which uploads get 429 until midnight UTC.

![Dashboard](docs/screenshots/en/09-dashboard.png)

### Email intake

Point Paperwise at any IMAP mailbox, such as a shared `invoices@` address. For Gmail, use an app password. Mailboxes are added on the Settings page, polled every minute and opened read-only, so nothing is marked as read or deleted. Messages already in the folder when the mailbox is added are skipped. Only new mail is processed. Demo users can connect one mailbox of their own (public IMAP servers on ports 993 and 143 only); its documents are theirs and count against their quota.

![Add a mailbox](docs/screenshots/en/16-mailbox-form.png)

A supplier sends an invoice as usual:

![Invoice email in Gmail](docs/screenshots/gmail-invoice-email.png)

Every PDF, PNG or JPEG attached to a new email becomes a document with the source "Email". It then goes through the same extraction, validation and review as an upload.

![Document received by email](docs/screenshots/en/15-email-document.png)

### Google Sheets export

Create a spreadsheet, share it with the service account shown in the form, then add it as an export target. Each approved invoice is appended as one row to the invoices sheet. Its line items go to an optional second sheet. Missing sheets are created with a header row. Demo users can connect one spreadsheet owned by the Google account they signed in with and get only their invoices there; they also see their own export jobs and can download their approved invoices.

![Google Sheets target](docs/screenshots/en/17-google-sheets-target.png)

Invoices sheet: document, file, approval time, number, dates, currency, supplier, buyer and totals.

![Invoices in Google Sheets](docs/screenshots/google-sheets-invoices.png)

Line items sheet: one row per invoice line with quantity, unit, price, net, VAT and gross amounts.

![Line items in Google Sheets](docs/screenshots/google-sheets-lines.png)

### Telegram bot

Link a chat from Settings with a one-time link, then send invoices to the bot as files or photos. The bot replies to each document with its outcome. It also notifies linked users when a document needs review or fails to process, and reminds them 30, 7 and 1 days before a contract ends (renewing contracts excluded). Messages go only to the document's owner: demo users hear about their own documents, staff about the organization's. Documents sent with an API key get their outcome in Telegram too. Settings let each user choose which messages to receive. Demo users can link their own chat too; documents sent to the bot count against their quota.

![Telegram bot](docs/screenshots/telegram-bot.png)

### API access

Connect your own systems and scripts: create a personal API key in Settings → API keys and send it as `Authorization: Bearer pw_...`. A key acts as its owner, with the same access, data and document quota; it is shown once, can be revoked at any time, and cannot create other keys, link Telegram or set up export targets and mailboxes (these need a browser sign-in, so a leaked key leaves nothing behind once revoked). A failed document can be rerun; each document gets 3 extraction attempts in total. Documents sent with a key get the source `api`. `GET /api/quota` returns the remaining document quota, and `GET /api/documents` filters by `source`, `status` and `updated_since` for polling (and by `q`, `doc_type`, `counterparty_id`, `received_from` / `received_before`). A short guide with ready-to-run examples is at `/developers` (linked from the API keys section); the full interactive reference is at `/api/docs`.

```bash
curl -H "Authorization: Bearer $PAPERWISE_API_KEY" -F file=@invoice.pdf https://<host>/api/documents
curl -H "Authorization: Bearer $PAPERWISE_API_KEY" https://<host>/api/documents/<id>
curl -H "Authorization: Bearer $PAPERWISE_API_KEY" https://<host>/api/quota
```

### Settings

Settings cover supplier memory, Telegram, mailboxes, export targets and API keys; demo users see only their own Telegram, mailbox and API keys. Supplier memory re-reads a document from a known supplier with that supplier's previously approved invoices as examples.

![Settings](docs/screenshots/en/13-settings.png)

### Evals

Extraction quality is measured on synthetic invoices, acts, UPDs and waybills (some of them name the contract they are issued under, in the "Основание" row, the title or the text), on synthetic contracts with planted risky clauses (auto-renewal, one-sided penalties or termination, price changes, unlimited liability, expired terms and more), on 29 real filled-in samples (invoices, UPDs, TORG-12 waybills, acts) and on 12 real contracts (supply, services, work, lease; signed contracts and companies' drafts) with hand-checked ground truth. Each run reports field accuracy, exact matches, straight-through rate, unsafe auto-approvals, issues found and false alarms, cost and latency. Two runs can be compared side by side. Runs are started from the CLI.

![Eval runs](docs/screenshots/en/10-evals.png)

![Eval run](docs/screenshots/en/11-eval-run.png)

![Run comparison](docs/screenshots/en/12-eval-compare.png)

### Themes and languages

The UI comes in light and dark themes, in English and Russian.

![Dark theme](docs/screenshots/en/14-dark-theme.png)

## Tech stack

- **Backend:** Python 3.14, FastAPI, SQLAlchemy (async) + Alembic, PostgreSQL, Redis + arq (outbox workers), SeaweedFS (S3), PyMuPDF, aiogram.
- **LLM:** DeepSeek behind an `LLMProvider` port, so it can be swapped for another provider.
- **Frontend:** React, TypeScript, Vite, TanStack Router and Query, Tailwind, shadcn/ui, orval (generated API client), i18next.
- **Architecture:** modular monolith with vertical slices and events through a transactional outbox. Module boundaries are enforced by import-linter. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Delivery:** GitHub Actions CI (lint, typecheck, tests). CD builds images into GHCR and deploys them with Docker Compose behind Caddy to an Azure VM without downtime (rolling API update, Caddy config reload).

## Running locally

Requirements: Docker, [uv](https://docs.astral.sh/uv/), Node.js.

```bash
# infrastructure: Postgres, Redis, S3
cd src/deploy && docker compose up -d --wait

# backend
cd src/backend
cp .env.example .env               # set DEEPSEEK_API_KEY
uv sync
uv run alembic upgrade head
uv run python -m app.modules.identity.cli create-user you@example.com --role admin
uv run uvicorn app.main:app --reload --timeout-graceful-shutdown 3
uv run arq app.worker.WorkerSettings   # in another terminal
uv run python -m app.bot               # optional, needs TELEGRAM_BOT_TOKEN

# frontend
cd src/frontend
npm install
npm run dev                        # http://localhost:5173
```

Tests and checks:

```bash
cd src/backend && uv run ruff check . && uv run mypy app tests migrations conftest.py && uv run pytest && uv run lint-imports
cd src/frontend && npm run check
```

## Repository layout

```
docs/            architecture, status, screenshots
src/backend/     FastAPI app, modules, worker, Telegram bot
src/frontend/    React app
src/evals/       synthetic dataset generator and datasets
src/deploy/      Docker Compose (dev and prod), Caddyfile, deploy script
```
