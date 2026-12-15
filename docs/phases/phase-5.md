# Phase 5: Queue and sender (DRY_RUN)

## What was built
- `backend/app/services/timeutil.py`: `within_window`, `ramp_cap` (tiered ramp
  by days since `started_on`, honours `daily_cap_override`).
- `backend/app/services/queue.py`: `build_queue` fills account A with
  shortlisted jobs that have a valid contact (highest score first) and account B
  with unsent sheet contacts (preferring companies with shortlisted jobs).
  Enforces per-account remaining cap, suppressions, invalid/bounced/already-
  emailed skips, one email per company per day, max contacts per company, and
  account locking. Renders subject/body and links resume/cover documents.
- `backend/app/services/sender.py`: single async sender. Atomic claim
  (`queued -> sending` guarded UPDATE), `EmailMessage` with From/To/Reply-To/
  Message-ID + two PDF attachments, Gmail SMTP (465 TLS), shared random delay,
  ramp-cap enforcement, per-account bounce-rate pause, Stop handling, and
  DRY_RUN that writes `data/outbox/email-<id>.eml`.
- API: `POST /queue/build`, `PATCH /emails/{id}`, `GET /emails`,
  `POST /runs/start`, `POST /runs/stop`, `GET /runs/current`.
- Dashboard: `/today` (queue preview + Start/Stop + progress + account meters),
  `/log` (email log + poll/follow-ups).

## Acceptance status
- [x] Caps never exceeded — enforced in `build_queue` and again in `run_sender`;
      unit-tested.
- [x] Kill/restart mid-run produces no duplicate `.eml` — deterministic filename
      `email-<id>.eml`, atomic claim, and the `UNIQUE(contact_id, kind)`
      constraint. Tested by re-running the loop (no new files).
- [x] Stop halts within one send cycle — stop event checked each iteration;
      run set to `stopped`.
- [x] Simulated bounce streak pauses only that account — `evaluate_pause`
      tested (A paused, B untouched).
- [x] Send real emails to Abhishek's own addresses — done 2026-12-15 and verified
      by reading `[Gmail]/Sent Mail` over IMAP: correct From (per account), To,
      Subject, Message-ID and both PDF attachments on every message.
- [x] `DRY_RUN=false` — enabled 2026-12-15, guarded by `queue.allowed_contact_emails`.

## Templates (2026-12-15)
- `backend/app/services/default_templates.py` holds the application, outreach and
  follow-up bodies. Each states the role families of interest, location
  (Pune + remote), the 18-20 LPA expectation, immediate availability, the stack,
  three concrete highlights, and portfolio/LinkedIn/GitHub/phone.
- The candidate profile lives in `config.yaml -> profile` and is editable from
  Settings; templates read it through the context.
- `matched_keywords` are filtered to short skill names so the body stays readable.

## Safety: recipient allowlist (2026-12-15)
- `queue.allowed_contact_emails` gates both queue paths. Non-listed recipients
  are skipped with reason `not_allowed`.
- Added after an incident where 8 live outreach emails reached real HR contacts
  because the account B outreach path walks the whole imported sheet.

## Files touched
- `backend/app/services/{timeutil,queue,sender,default_templates,templates}.py`
- `backend/app/api/{queue,emails,runs,jobs}.py`, `backend/app/schemas.py`
- `backend/tests/{test_timeutil,test_queue,test_sender,test_templates,test_matcher}.py`

## Verify
`pytest backend/tests/test_timeutil.py backend/tests/test_queue.py backend/tests/test_sender.py backend/tests/test_templates.py`
