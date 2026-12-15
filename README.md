# GetAJob

Local job-application automation: scrape jobs, score them against two resume
profiles, and send application/outreach emails from two Gmail accounts with
role-based templates and the right attachments — with hard caps, a Stop button,
and automatic pause rules. Everything binds to `127.0.0.1`.

See `docs/PLAN.md` for the full plan and `docs/RUNBOOK.md` for commands.

## Stack
- Backend: Python 3.11+, FastAPI, SQLAlchemy 2.x, Alembic, SQLite (WAL)
- Scraping: `python-jobspy` (Indeed, Naukri; LinkedIn off by default)
- Matching: keyword prefilter + one LLM call per job via OmniRoute/`instructor`
- Email: `aiosmtplib` (SMTP) + `imap-tools` (IMAP tracking), Jinja2 templates
- Scheduling: APScheduler inside the FastAPI process
- Dashboard: Next.js (App Router), TypeScript, Tailwind, TanStack Query

## Quick start
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd web && npm install && cd ..
cp .env.example .env                 # fill in secrets
cp web/.env.local.example web/.env.local
make migrate
make api                             # http://127.0.0.1:8000/docs
make web                             # http://localhost:3000  (second terminal)
```

## Safety
`DRY_RUN=true` writes `.eml` files to `data/outbox/` instead of sending.

Recipients are additionally constrained by `queue.allowed_contact_emails` in
`config.yaml`: when the list is non-empty, no other address can be queued. This
is an allowlist on purpose — account B's outreach path walks the whole imported
contact sheet, so a denylist cannot guarantee only intended recipients are
contacted.

Live sending is enabled by `DRY_RUN=false` in `.env`. Never commit `.env` or
anything in `data/`.

## Configuration highlights
- `config.yaml -> profile`: name, phone, location, portfolio, LinkedIn, GitHub,
  expected CTC, notice period, stack, highlights. Every template reads it, and
  the Settings page can edit it.
- `config.yaml -> matching`: target locations (Pune / remote / Maharashtra),
  target role families, CTC band, minimum score to queue.
- `config.yaml -> queue`: daily caps, per-company limits, recipient allowlist.

## Layout
```
backend/app/      FastAPI app, models, services, api routers, workers
backend/tests/    pytest (49 tests)
web/              Next.js dashboard
docs/             PLAN, HANDOFF, PROGRESS, DECISIONS, RUNBOOK, phases/
data/             sqlite db, documents, imports, outbox (gitignored)
```
