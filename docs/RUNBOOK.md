# Runbook

## Prerequisites
- Python 3.11+ (worked on 3.14)
- Node 18+ (worked on 25)
- For live sends: two Gmail accounts with app passwords
- For scoring: OmniRoute running with an OpenAI-compatible endpoint

## Install
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd web && npm install && cd ..
cp .env.example .env            # then fill in secrets
cp web/.env.local.example web/.env.local
```

## Database
```bash
make migrate      # alembic upgrade head -> data/jobapply.db (WAL)
make reset-db     # delete + recreate the DB
```
Migration env: `PYTHONPATH=$(pwd) alembic -c backend/alembic.ini upgrade head`.

## Run
```bash
make api          # FastAPI on http://127.0.0.1:8000  (docs at /docs)
make web          # Next.js on http://localhost:3000
```
The API starts APScheduler (scrape 2x/day, inbox poll every 10 min, follow-ups
daily). Set `DISABLE_SCHEDULER=1` to turn it off.

## Test / lint
```bash
make test         # pytest backend/tests
make lint         # python compileall + tsc --noEmit
```

## Common tasks
- Import HR sheet (API): `POST /import/contacts` (multipart `file` +
  `column_mapping_json`, e.g. `{"company":"Company","name":"Name","email":"Email","role":"Title"}`).
  Or call `importer.import_hr_sheet(path, mapping)` directly.
- Scrape now: `POST /scrape/run`.
- Build today's queue: `POST /queue/build` (dashboard `/today`).
- Start/stop a run: `POST /runs/start`, `POST /runs/stop`.
- Poll inbox / follow-ups: `POST /tracker/poll`, `POST /tracker/followups`.

## Safety
- Keep `DRY_RUN=true` until the Phase 5 real-send gate passes. DRY_RUN writes
  `data/outbox/email-<id>.eml` instead of sending.
- Never commit `.env`, `data/`, or `web/.env.local` (in `.gitignore`).
- Inspect a dry-run message: open `data/outbox/email-<id>.eml`.

## Reset a stuck state
- If a run looks stuck: `POST /runs/stop`. Emails left in `sending` (from a hard
  crash) can be manually reset to `queued`; the unique constraint still prevents
  duplicates.
