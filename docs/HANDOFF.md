# Handoff
Last updated: 2026-12-15 by opencode

## Status
- Current phase: 6/7 steady state. Phases 1-5 complete and the real-send gate has passed.
- Live sending is ENABLED (`DRY_RUN=false`) but gated by a recipient allowlist.
- 49 backend tests passing, lint clean, Next.js build clean (9 routes).

## What changed most recently
1. **Models fixed.** `LLM_MODEL_FAST=auto/minimax`, `LLM_MODEL_SMART=gemini/gemini-3.1-flash-lite`.
   The old value `nvidia/minimaxai/minimax-m3.1-flash` is not a valid OmniRoute model id
   (401: no active credentials for provider `minimaxai`).
   - `auto/minimax`: 3/3 correct A/B routing, correct role families, 2-7s. Best pick.
   - `gemini/gemini-3.1-flash-lite`: reliable, slightly slower.
   - `groq/openai/gpt-oss-120b` / `20b`: **fail** the strict `Literal["A","B"]` tool schema
     ("Tool call validation failed"). Do not use for structured scoring.
   - `auto/best-free`: 503 (combo retry limit exhausted when groq fails first).
   - `opencode/minimax-m3`: 403 model access disabled; `oc/minimax-m3`: 402 needs an OpenCode key.
2. **Matcher wired up.** `extract_profile_from_pdf` and `process_job` had no callers and
   `Document.profile_json` stayed null, so every job was ignored. Added
   `POST /jobs/profiles/build` and `POST /jobs/score`; profiles now extract in 5-10s each.
3. **New gates** (`config.yaml -> matching`): location (Pune/remote/MH region), role family
   (frontend/backend/fullstack/senior), salary band. On the 54 scraped jobs: 2 shortlisted,
   2 scored below threshold, 50 filtered out.
4. **Professional templates** (`backend/app/services/default_templates.py`): application,
   outreach and follow-up bodies with role, location, 18-20 LPA expectation, immediate
   availability, portfolio/LinkedIn/GitHub/phone. Seeded as 6 templates on startup.
5. **Candidate profile block** in `config.yaml -> profile` (editable via Settings).
6. **Recipient allowlist** `config.yaml -> queue.allowed_contact_emails`.

## Incident (2026-12-15): 8 unintended live sends
While running the self-send test, `build_queue` pulled account B's outreach path from the
full 2191-contact sheet and **8 emails went live to real HR contacts** (Sourcefuse, Perennial
Systems, IBHubs, Estuate, Colruyt, Elsner, Windmill, Pixis). Three bounced.

Containment and fix:
- `DRY_RUN` was immediately set back to `true`; all 8 addresses are now in the suppression list.
- `queue.allowed_contact_emails` now blocks every non-listed recipient in both queue paths
  (verified: 2176 blocked, only the allowlisted address queued).
- `DRY_RUN=false` was restored only after the allowlist was verified end to end.

**Do not clear `allowed_contact_emails` without changing `DRY_RUN=true` first.**

## Next exact step
1. Decide the campaign plan: the allowlist currently contains only Abhishek's two addresses,
   so live sends go nowhere else. To contact the imported HR list, set
   `DRY_RUN=true`, review the queue preview via `POST /queue/build`, then clear/extend the
   allowlist and flip `DRY_RUN=false` in one deliberate step.
2. Optional: extract CTC from job descriptions into `Job.salary_min/salary_max` (currently
   always null, so the salary gate never fires) and store the source URL for the job link.
3. Optional: `linkedin` scraping stays disabled (config `linkedin.enabled: false`).

## How to verify the current state
```bash
make migrate
make test          # expect: 49 passed
make lint          # compileall + tsc --noEmit
cd web && npx next build   # expect: 9 routes
```
Live-send smoke test (own addresses only):
```bash
export PYTHONPATH=$(pwd)
curl -X POST localhost:8000/jobs/profiles/build
curl -X POST localhost:8000/jobs/score
curl -X POST localhost:8000/queue/build     # expect only allowlisted recipients
```

## Environment state
- `.env`: OMNIROUTE_BASE_URL/API_KEY set; both Gmail app passwords set; `DRY_RUN=false`.
- `config.yaml -> profile`: name, phone, email, location, portfolio, github, linkedin,
  expected_ctc "18-20 LPA", notice_period "Immediately available (0 days)".
- Database: `data/jobapply.db` - 2191 contacts imported, 54 jobs scraped and scored,
  8 suppressions, 6 templates, 2 resume profiles cached.

## Known issues
- `Job.salary_min/salary_max` are never populated by the scraper, so the CTC gate is inert.
- `tracker.fetch_messages` reads the INBOX only; Gmail's sent folder is `[Gmail]/Sent Mail`
  (a literal `"Sent"` folder does not exist on this account).
- The account B outreach path is not scoped to shortlisted companies; it walks the whole
  sheet. The allowlist is the only thing preventing broad sends - consider adding a
  `preferred_companies_only` option for account B.
- Next.js 14.2.35 has `npm audit` advisories fixed only in Next 15/16; accepted because the
  app is localhost-only (see DECISIONS.md).

## Questions waiting for Abhishek
- Confirm the CTC line ("18-20 LPA INR") and the notice-period wording are acceptable in the
  email body, or should they be softened / removed.
- Confirm the role split: A = Senior Frontend (resume_a), B = Fullstack (resume_b).
