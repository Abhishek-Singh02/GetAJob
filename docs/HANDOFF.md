# Handoff
Last updated: 2026-12-17 by opencode

## Status
- Current phase: 10 (Email validation + queue hardening + UI polish) — code complete and verified.
- Phases 1-9 complete. Live sending is ENABLED (`DRY_RUN=false`) but gated by
  a recipient allowlist.
- 106 backend tests passing, lint clean, Next.js build clean.
- The scraper is ready to use: Greenhouse/Lever/Ashby boards and generic
  career pages are read directly, the `/scraper` page drives everything, and a
  live run inserted 173 real jobs from two Greenhouse boards.

## What changed most recently
1. **Email validation** (`backend/app/api/contacts.py` -> `POST /contacts/validate`):
   syntax check via `email-validator` + MX check via `dnspython` (cached per
   domain). Marks `email_valid`, `mx_ok`, `is_role_address` and `validated_at`
   on every `Contact`. Optional `unvalidated_only` param and `limit`.
2. **`validated_at` column** on `Contact` + idempotent Alembic migration
   `e5f6a7b8c9d0_add_contact_validated_at`. Schema self-heal (`db.py`)
   auto-adds it on a stale DB.
3. **Queue hardening** (`backend/app/services/queue.py`): account-A path now
   filters job-post contacts by `email_valid = true` (sheet path already did);
   account-B path already required `email_valid = true`. Invalid contacts are
   never queued by either account.
4. **Paced sends** (`queue.py`): `scheduled_for` is now staggered per-email
   using `sending.delay_seconds` (default 120-300s) instead of all `now`, so
   sends are spaced out. Earliest slot is exposed as `next_send_at` on the
   queue summary for the UI time-remaining display.
5. **Frontend**: Contacts page gained a "Validate unvalidated" button
   (`POST /contacts/validate?unvalidated_only=true`) and a "Validated" column
   showing `validated_at`. Today page shows the next-send time under the run
   card while a run is active.

6. **Previous items still landed**: shared HTTP client, schema self-healing,
   phase isolation, ats-scrapers backend, single parallel JobSpy call, migration
   `c3d8f2a19b74` (ats_type/ats_slug/etag), config `scraping.http` block.

## Next exact step
1. Commit this work (see Git state).
2. Widen `config.yaml -> queue.allowed_contact_emails` only after you've
   reviewed who would be reached (see Runbook / safety rule #1).
3. Rebuild the queue (`POST /queue/build` or `/today`) once the allowlist is
   wide enough; run 7 previously wiped it before the `_reset_queued_contacts`
   fix landed.
4. Optionally run discovery across the full company sheet:
   ```bash
   curl -X POST "localhost:8000/scrape/sources/refresh?limit=200"
   ```

## In progress / half-done
- Nothing half-done. Validation, queue hardening and UI are all implemented,
  tested and verified against the test database.

## Git state
- Branch: `main`
- Last commit: `cacee16` (main)
- Uncommitted changes (all intentional, part of this validation work):
  - modified: `backend/app/models.py`, `backend/app/schemas.py`,
    `backend/app/api/contacts.py`, `backend/app/services/queue.py`,
    `backend/app/db.py` (no change - schema_drift auto-detects),
    `backend/app/config.py` (no change - config_yaml already exists),
    `web/app/contacts/page.tsx`, `web/app/today/page.tsx`,
    `web/lib/api.ts`,
    `docs/RUNBOOK.md`, `docs/HANDOFF.md`
  - new: `backend/alembic/versions/e5f6a7b8c9d0_add_contact_validated_at.py`,
    `backend/tests/test_email_validation.py`

## How to verify the current state
```bash
make migrate      # idempotent, safe to re-run
make test         # expect: 106 passed
make lint         # compileall + tsc --noEmit
cd web && npx next build   # expect: 14 routes
```

## Environment state
- `.env`: OMNIROUTE_BASE_URL/API_KEY set; both Gmail app passwords set;
  `DRY_RUN=false`.
- `config.yaml -> queue.allowed_contact_emails`: still only Abhishek's two
  own addresses. Live sends go nowhere else.
- `validated_at` / `email_valid` / `mx_ok` exist on every `Contact` but most
  contacts are not yet validated until you call `POST /contacts/validate`.

## Known issues and blockers
- `Job.salary_min/salary_max` are only populated for boards that publish a
  salary, so the CTC gate in `matching` fires rarely.
- `tracker.fetch_messages` reads the INBOX only; Gmail's sent folder is
  `[Gmail]/Sent Mail`.
- The account B outreach path is not scoped to shortlisted companies; it walks
  the whole sheet. The allowlist is the only thing preventing broad sends.
- `queue.sheet_campaign.enabled: false` - account B outreach stays off until
  deliberately enabled.
- Next.js 14.2.35 has `npm audit` advisories fixed only in Next 15/16; accepted
  because the app is localhost-only.
- No tool can guarantee 100% mailbox existence pre-send (catch-all domains,
  VRFY disabled everywhere). Validation catches dead domains + typos; bounce
  suppression (`tracker.py`) is the real safety net.

## Questions waiting for Abhishek
- Confirm the CTC line ("18-20 LPA") and the notice-period wording are
  acceptable in the email body, or should they be softened / removed.
- Confirm the role split: A = Senior Frontend (`resume_a`), B = Fullstack
  (`resume_b`).
- Should the scheduled scrape stay at 08:00/18:00, or should it run more
  often now that company boards are cheap to fetch?
