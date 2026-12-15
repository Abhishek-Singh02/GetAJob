# GetAJob

Local job-application automation. It does two things, both driven from one
dashboard:

1. **Targeted applications (account A)** — scrapes jobs from Indeed/Naukri,
   scores them against your two resume profiles, and sends a role-specific
   application with the right resume + cover letter to a real contact at that
   company.
2. **Generic outreach campaign (account B)** — walks the imported HR contact
   sheet **one company at a time, day by day**, so no single day hammers a
   company and the list is covered gradually instead of blasted at once.

Everything binds to `127.0.0.1`. See `docs/PLAN.md` for the full plan,
`docs/RUNBOOK.md` for command reference, and `docs/HANDOFF.md` for current
state and known issues.

## Stack
- Backend: Python 3.11+, FastAPI, SQLAlchemy 2.x, Alembic, SQLite (WAL)
- Scraping: `python-jobspy` (Indeed, Naukri; LinkedIn off by default)
- Matching: keyword prefilter + one LLM call per job via OmniRoute/`instructor`
- Email: `aiosmtplib` (SMTP) + `imap-tools` (IMAP tracking), Jinja2 templates
- Scheduling: APScheduler inside the FastAPI process
- Dashboard: Next.js 14 (App Router), TypeScript, Tailwind,
  TanStack Query + TanStack Table, Recharts (charts), lucide-react (icons)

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

The API starts APScheduler (scrape 2x/day at 08:00 and 18:00, inbox poll every
10 min, follow-ups daily at 09:00). Set `DISABLE_SCHEDULER=1` to turn it off.

---

## Daily use

### One-time setup

1. **Fill `.env`** — Gmail A/B app passwords, OmniRoute key, and `DRY_RUN`.
   Keep `DRY_RUN=true` until you have reviewed a queue preview.
2. **Put your documents** in `data/documents/`:
   ```
   data/documents/cvs/Abhishek_Singh_Senior_Frontend_Engineer.pdf      -> resume_a
   data/documents/cvs/Abhishek_Singh_Fullstack_Engineer.pdf            -> resume_b
   data/documents/cover-letters/Cover_Abhishek_Singh_Senior_Frontend_Engineer.pdf -> cover_a
   data/documents/cover-letters/Cover_Abhishek_Singh_Fullstack_Engineer.pdf       -> cover_b
   ```
   They are auto-registered on startup (see `backend/app/main.py:44`).
3. **Import the HR sheet** (once). `POST /import/contacts` with the file and a
   column mapping:
   ```bash
   curl -X POST localhost:8000/import/contacts \
     -F "file=@data/imports/Companies.xlsx" \
     -F 'column_mapping_json={"company":"Company","name":"Name","email":"Email","role":"Title","domain":"Domain"}'
   ```
   `company` and `email` are required; `name`, `role` and `domain` are optional.
   The importer resolves company names from the `domain` column when the sheet
   has placeholder names like `Co` (`backend/app/services/importer.py:49`), and
   validates every address (syntax + MX) before storing it.
   Already-imported emails are skipped, so re-running the import is safe.
4. **Review your profile** on the **Settings** page (CTC, notice period,
   phone, portfolio). Every email template reads it.
5. **Scrape and score once** so account A has jobs to work with:
   ```bash
   curl -X POST localhost:8000/scrape/run
   curl -X POST localhost:8000/jobs/profiles/build   # extract resume profiles (LLM)
   curl -X POST localhost:8000/jobs/score            # score pending jobs
   ```
   Then shortlist the good ones on the **Jobs** page and pick Resume A or B
   per job.

### Every day (10 minutes)

1. Open **http://localhost:3000** — it lands on the **Dashboard**.
2. Read the **Needs attention** section. It only shows things that actually
   need a decision: a paused account, a bounce rate above the threshold, a
   queue that is built but not sent, jobs waiting to be scored, a shortlisted
   company with no contact, the sheet campaign being off, and the recipient
   allowlist state. Each item has a button that takes you straight to the
   page where you fix it.
3. Check the **Today's capacity** card — sends left per account against the
   daily ramp cap — and the **LIVE SENDING / DRY RUN** and **send window**
   pills in the header.
4. Press **Go to Today** (or open **/today**).
5. Check the account cards — if an account shows **paused** (bounce rate),
   fix that before anything else; resume it on the **Accounts** page.
6. Press **Build queue**. The preview lists exactly who will be emailed today:
   account A gets applications to shortlisted jobs, account B gets generic
   outreach to the day's sheet companies.
7. Read the preview. Press **Skip** on anything you do not want.
8. Press **Start today's run**. The sender sends one email every 2–5 minutes,
   only inside the sending window (Mon–Fri, 10:00–17:30 IST by default).
9. Press **Stop** any time — it finishes the current message and halts.
10. The Dashboard updates itself every 15 seconds. Check **Companies** to see
    which companies were contacted today and which are still untouched; check
    **Log** for send status, errors and replies.

That is the whole loop. You can repeat steps 6–9 if you want to send more
within the window; the daily cap and the "one contact per company per day"
rule still apply.

### The day-by-day company campaign (account B)

Account B is the only path that touches sheet contacts, and it is scoped per
day by `config.yaml -> queue.sheet_campaign`:

```yaml
queue:
  sheet_campaign:
    enabled: true
    companies_per_day: 10
    contacts_per_company_per_day: 1
```

How it behaves when enabled:
- **Companies are picked in rotation**: never-contacted companies first, then
  the ones contacted longest ago (`backend/app/services/queue.py:133`). The
  list advances a little every day instead of racing from top to bottom.
- **Only `companies_per_day` companies are eligible** on a given day.
- **Only `contacts_per_company_per_day` contact** per company per day.
- A company already emailed today is skipped entirely, so restarting the queue
  the same day will not re-contact anyone.
- Companies with a shortlisted job are still preferred over generic ones.

The same rules apply regardless of `DRY_RUN`, so you can rehearse the exact
schedule with `DRY_RUN=true` and then flip to live.

### Daily reference

| Task | UI | API |
|---|---|---|
| See everything at a glance | Dashboard | `GET /overview` |
| Build today's queue | Today → Build queue | `POST /queue/build` |
| Send | Today → Start today's run | `POST /runs/start` |
| Stop | Today → Stop | `POST /runs/stop` |
| Review companies | Companies | `GET /companies`, `GET /companies/summary` |
| Review sends / replies | Log → Poll inbox | `POST /tracker/poll` |
| Follow-ups | Log → Enqueue follow-ups | `POST /tracker/followups` |
| Scrape jobs | — | `POST /scrape/run` |
| Rescore jobs | — | `POST /jobs/score` |

---

## Dashboard pages

| Page | What it is for |
|---|---|
| **Dashboard** | The landing page. One screen with the numbers that matter: sent today, company coverage, reply/bounce rate, shortlisted jobs, daily capacity per account, a 14-day outreach pace chart, both funnels, recent activity, and prioritised next actions with CTAs. |
| **Jobs** | Scraped jobs with score, reason, matched keywords. Shortlist / ignore, pick Resume A or B, open the posting. |
| **Today** | The daily driver: build the queue, preview it, skip rows, start/stop the run, watch account state. |
| **Companies** | Every company from the imported sheet with contact counts, sent/replied/bounced counts, emails today, last contacted date. Filter by `never` / `today` / `ever`. |
| **Contacts** | Every imported contact with validity, MX status, assigned account and status. Filter by status, company, valid-only. |
| **Templates** | Edit email subject/body, see the variable list, render a live preview against a real job or contact. |
| **Accounts** | Pause/resume an account, set a daily cap override, see sent totals. |
| **Log** | Every email ever queued: account, kind, status, error, sent time. Poll the inbox and enqueue follow-ups. |
| **Settings** | Edit `config.yaml` sections live (profile, matching, sending, accounts, queue, search profiles, LinkedIn). |

Jobs, Contacts, Companies and Log are built on a shared TanStack Table
component (`web/components/ui/data-table.tsx`): sortable columns, a search box
and row counts, with server-side pagination for the large lists. The Dashboard
uses Recharts for the pace and funnel charts, and lucide-react for icons.

---

## Safety

This tool sends real email. Three independent guards are in place.

1. **`DRY_RUN`** (`.env`) — `true` writes `.eml` files to `data/outbox/`
   instead of sending. Inspect one with any mail client before going live.
2. **Recipient allowlist** (`config.yaml -> queue.allowed_contact_emails`) —
   when non-empty, **only** those addresses may be queued; every other contact
   is skipped with the reason `not_allowed`. It ships containing your own two
   addresses, so a live run sends to you and nobody else.
3. **Caps and pauses** — per-account daily ramp caps, max 2 contacts per
   company overall, max 1 per company per day, a 10:00–17:30 IST sending
   window, a 2–5 minute delay between emails, and an automatic pause when the
   bounce rate exceeds 5% over the last 20 sends.

> **Do not clear `allowed_contact_emails` while `DRY_RUN=false`.** Set
> `DRY_RUN=true` first, build a queue preview, read it, and only then widen
> the allowlist and flip `DRY_RUN=false` back in one deliberate step.

Never commit `.env`, `data/`, or `web/.env.local` (all gitignored).

---

## Configuration highlights

`config.yaml` is the single source of truth and is editable from the Settings
page at runtime (overrides are stored in the DB).

- `profile` — name, phone, location, portfolio, LinkedIn, GitHub, expected CTC,
  notice period, stack, highlights. Every template reads it.
- `matching` — target locations (Pune / remote / Maharashtra), target role
  families, CTC band, minimum score to queue.
- `sending` — timezone, send window, working days, per-email delay, bounce
  pause threshold, follow-up delay.
- `accounts` — per-account daily ramp (`A` starts at 10/day, `B` at 8/day) and
  a manual `daily_cap_override` on the Accounts page.
- `queue` — daily caps, per-company limits, the `sheet_campaign` block, and
  the `allowed_contact_emails` safety allowlist.
- `search_profiles` / `linkedin` — what to scrape and where.

`.env` holds only secrets and the DRY_RUN switch.

---

## Tests and lint
```bash
make test         # pytest backend/tests
make lint         # python compileall + tsc --noEmit
cd web && npx next build
```

---

## Layout
```
backend/app/      FastAPI app, models, services, api routers, workers
backend/tests/    pytest
web/              Next.js dashboard
scripts/          one-off maintenance scripts (company-name repair)
docs/             PLAN, HANDOFF, PROGRESS, DECISIONS, RUNBOOK, phases/
data/             sqlite db, documents, imports, outbox (gitignored)
```
