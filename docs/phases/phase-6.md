# Phase 6: Tracker and follow-ups

## What was built
- `backend/app/services/tracker.py`:
  - `is_bounce` (mailer-daemon/postmaster or undelivered subject).
  - `extract_bounce_recipient` (X-Failed-Recipients header, else first non-own
    email in body).
  - `handle_bounce`: mark email + contact bounced, add suppression.
  - `_find_email_by_references`: match `In-Reply-To`/`References` to stored
    `message_id`; `handle_reply` marks email/contact/job replied and suppresses
    on opt-out. `is_opt_out` recognises short "no"/"stop"/"unsubscribe".
  - `poll_messages` batch orchestration; `fetch_messages` uses imap-tools for a
    live Gmail mailbox (headers + first 1000 chars of body only).
  - `enqueue_followups`: off by default; one follow-up max per contact after
    `followup_after_days`, same account, threaded via `thread_key`.
- `backend/app/workers/scheduler.py`: APScheduler (scrape 8:00/18:00, tracker
  every 10 min, followups daily). Started in `main.py` lifespan unless
  `DISABLE_SCHEDULER=1` (tests set this).
- API: `POST /tracker/poll`, `POST /tracker/followups`. Dashboard `/log` wires
  both.

## Verify
`pytest backend/tests/test_tracker.py` — bounce, reply matching, opt-out,
suppressions, follow-up once-only.

## Acceptance
- [x] A test bounce and test reply are detected and update statuses.
- [x] Suppressions are honoured by the queue builder (see `test_queue.py`).
- [x] Follow-ups are opt-in and idempotent.

## Notes
- `fetch_messages` requires real Gmail credentials; it returns `[]` when unset,
  so the poll endpoints are safe to call in DRY_RUN.
