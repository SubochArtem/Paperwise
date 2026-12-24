# Paperwise

AI-powered processing of incoming business documents (invoices first): intake → extraction with an LLM → rule-based validation → human review when needed → export.

- Architecture and design decisions: `docs/ARCHITECTURE.md`
- Current progress, backlog and handoff notes: `docs/STATUS.md`

## Repository layout

Keep the root clean: only `README.md`, `CLAUDE.md`, `docs/`, `src/` and unavoidable dotfiles (`.gitignore`, `.github/`). All code, configs and tooling files live under `src/`.

```
docs/            ARCHITECTURE.md, STATUS.md, README.ru.md, screenshots/
src/backend/     FastAPI app, modules, worker, bot
src/frontend/    React app
src/evals/       datasets, generator, eval runs
src/deploy/      docker-compose, Caddyfile
```

## Session start

1. Read `docs/STATUS.md` — it is the source of truth for what is done and what is next.
2. Check `git status` and the current branch.
3. Read only the parts of `docs/ARCHITECTURE.md` relevant to the current task.

## Communication

- Talk to the user in Russian.
- Everything in the repository is in English: code, comments, commit messages, docs, all `.md` files. Exception: `docs/README.ru.md`, the Russian copy of `README.md` (keep both in sync).
- When a secret or external value is needed (API key, token, password, server address), ask the user and tell them exactly where to put it, e.g. "add `DEEPSEEK_API_KEY=...` to `src/backend/.env`". Never invent, print or commit secrets. Keep `.env.example` up to date with variable names only.
- Ask when blocked on a decision that is the user's to make; otherwise choose a sensible default and mention it.

## Project phase

- Post-MVP: the repo is on GitHub (`SubochArtem/Paperwise`). CI runs lint, typecheck and tests on every PR; CD deploys to the user's Azure VM on every push to `main`. The user has Azure CLI configured.

## Git workflow

- `main` must always be in a working state.
- One branch per feature: `feat/<module>-<topic>`, `fix/<topic>`, `chore/<topic>`, `docs/<topic>`.
- Commit every logical change; several commits per branch are expected.
- Conventional Commits, scope = module or area: `feat(extraction): add invoice schema`, `fix(review): ...`, `chore(infra): ...`.
- Before opening a PR: lint, typecheck and tests pass locally.
- Merge only through a pull request: push the branch, `gh pr create` (title in Conventional Commits form, it becomes the squash commit), wait for CI to pass (`gh pr checks --watch`), then `gh pr merge --squash --delete-branch` and `git pull` on `main`. Never push to `main` directly.
- Regular features: open the PR and merge it without asking once CI is green.
- Checkpoints — stop and ask the user to review before merging:
  - the last feature of a milestone in `docs/STATUS.md`;
  - changes to architecture rules, module boundaries or events;
  - adding infrastructure components or major dependencies;
  - anything destructive (dropping data, rewriting history).
- Never force-push or rewrite `main` history.

## README

- Keep `README.md` and `docs/README.ru.md` current: when a user-visible feature lands, add or update its section in both, in the same PR.
- Screenshots go to `docs/screenshots/en/` and `docs/screenshots/ru/` (numbered, same file name in both): 1440×900 viewport, light theme, taken from a production build (`npx vite preview`, no devtools) with realistic data.

## Context management

- Keep `docs/STATUS.md` current. At the end of each feature (on the feature branch, before merge) update: what was done, what is next, decisions made, known issues, notes for the next session.
- After a big feature is merged, tell the user it is a good moment for `/clear` and state what the next session will start with.
- Keep `STATUS.md` short: collapse finished items, record decisions in one line each.

## Code style

- Minimal comments. Write a comment only to explain a non-obvious *why*. No comments that restate the code, no boilerplate docstrings.
- Python: type hints everywhere, `mypy --strict`, `ruff` for lint and format.
- TypeScript: strict mode, ESLint, Prettier.
- Money is `Decimal` in Python and string on the wire, never float.
- Every feature ships with tests.

## Architecture rules (summary — details in `docs/ARCHITECTURE.md`)

- Modular monolith with vertical slices: `src/backend/app/modules/<module>/features/<slice>.py`.
- No repository pattern: handlers use the SQLAlchemy `AsyncSession` directly.
- Business rules live in pure functions in `domain.py` (no DB, no I/O).
- Ports and adapters only for external dependencies: LLM, file storage, OCR, exporters, notifiers.
- A module writes only to its own tables, in its own Postgres schema. No foreign keys across modules.
- Modules talk to each other only through `public.py` (sync queries) and events via the outbox (async). Enforced by `import-linter`.
- Only the `documents` module changes document status.

## Testing

- Domain logic: plain unit tests.
- Slices: integration tests against real Postgres (testcontainers); LLM and other external services replaced by fake adapters.
- Evals (LLM quality) are separate from tests and live in `src/evals/`.

## Commands

Local infrastructure (run from `src/deploy`): Postgres :5432, Redis :6379, S3 (SeaweedFS) :8333

```
docker compose up -d --wait
docker compose down          # add -v to wipe data
```

Backend (run from `src/backend`):

```
uv sync                              # install dependencies
uv run uvicorn app.main:app --reload --timeout-graceful-shutdown 3  # run API on :8000
uv run arq app.worker.WorkerSettings  # run worker (outbox dispatch, event consumers)
uv run python -m app.bot              # run Telegram bot (needs TELEGRAM_BOT_TOKEN)
uv run python -m app.eval run ../evals/data/generated/synthetic  # LLM eval, stored in DB (--limit, --model, --label)
uv run python -m app.eval list        # recent eval runs
uv run python -m app.modules.billing.cli settle <order id>  # credit an order by hand
uv run ruff format . && uv run ruff check .
uv run mypy app tests migrations conftest.py
uv run pytest                        # needs Docker (testcontainers Postgres)
uv run lint-imports                  # module boundary contracts
uv run pre-commit install            # once per clone; hooks: ruff, mypy, import-linter
uv run pre-commit run --all-files
uv run alembic upgrade head          # apply migrations to local DB
uv run alembic revision --autogenerate -m "..."
```

Frontend (run from `src/frontend`):

```
npm install
npm run dev                          # Vite on :5173, proxies /api to :8000
npm run api:generate                 # export OpenAPI from backend + regenerate orval client
npm run check                        # prettier check, eslint, tsc, vitest
npm run format                       # prettier --write
npm run build
```

Evals (run from `src/evals`, a separate uv project; needs Pango for WeasyPrint):

```
uv sync
uv run python -m generator --count 100 --seed 1   # synthetic invoices → data/generated/synthetic
uv run ruff format . && uv run ruff check . && uv run mypy generator tests
uv run pytest
```

Extend this section as tooling is added.
