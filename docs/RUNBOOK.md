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

## Daily loop
1. Open http://localhost:3000 - it lands on the Dashboard.
2. Read the "Needs attention" items (paused account, high bounce rate, queue
   built but not sent, jobs awaiting score, campaign off, allowlist state).
   Each item links straight to the page where you fix it.
3. Check "Today's capacity" (sends left per account) and the LIVE / DRY RUN
   and send-window pills.
4. Open http://localhost:3000/today.
5. Check the account cards; resume a paused account on `/accounts` if needed.
6. **Build queue** -> read the preview -> **Skip** anything unwanted.
7. **Start today's run**. The sender sends one email every 2-5 min inside the
   `sending.window` (default 10:00-17:30 IST, Mon-Fri).
8. **Stop** halts after the current message.
9. Review `/companies` (who was contacted today) and `/log` (status, errors).

Re-running "Build queue" on the same day is safe: companies already emailed
today are skipped. The Dashboard refreshes itself every 15 seconds.

## Common tasks
- Import HR sheet (API): `POST /import/contacts` (multipart `file` +
  `column_mapping_json`, e.g.
  `{"company":"Company","name":"Name","email":"Email","role":"Title","domain":"Domain"}`).
  `company` and `email` are required. Re-importing the same sheet is safe -
  existing emails are skipped. Or call `importer.import_hr_sheet(path, mapping)`.
- Scrape now: `POST /scrape/run`.
- Extract resume profiles: `POST /jobs/profiles/build` (once per resume).
- Score pending jobs: `POST /jobs/score`.
- Build today's queue: `POST /queue/build` (dashboard `/today`).
- Start/stop a run: `POST /runs/start`, `POST /runs/stop`.
- Poll inbox / follow-ups: `POST /tracker/poll`, `POST /tracker/followups`.
- Company list / summary: `GET /companies`, `GET /companies/summary`.
- Dashboard snapshot (funnel, trend, actions): `GET /overview`.

## Sheet campaign (account B)
`config.yaml -> queue.sheet_campaign`:
```yaml
sheet_campaign:
  enabled: true
  companies_per_day: 10
  contacts_per_company_per_day: 1
```
When enabled, each day's queue targets only `companies_per_day` companies that
have not been contacted today, prioritising companies never contacted before,
with at most `contacts_per_company_per_day` contact(s) per company. Off by
default.

## Safety
- Keep `DRY_RUN=true` until the Phase 5 real-send gate passes. DRY_RUN writes
  `data/outbox/email-<id>.eml` instead of sending.
- Never commit `.env`, `data/`, or `web/.env.local` (in `.gitignore`).
- Inspect a dry-run message: open `data/outbox/email-<id>.eml`.

## Reset a stuck state
- If a run looks stuck: `POST /runs/stop`. Emails left in `sending` (from a hard
  crash) can be manually reset to `queued`; the unique constraint still prevents
  duplicates.
