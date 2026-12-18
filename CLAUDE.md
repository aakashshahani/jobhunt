# jobhunt: notes for AI coding agents

A job-search pipeline (`run.py`, `jobhunt/pipeline.py`) with an MCP server on top (`jobhunt/mcp_server.py`). Read `README.md` for the flow and `CASE_STUDY.md` for what is measured.

## Rules the code and tests enforce (do not weaken them)

- **Resumes are built from bullet ids, never free text.** Rewordings go through `guard.py`; a rewording may not add a number, quantity word, technology, name or claim word that its source bullets lack. Do not add a code path that compiles unchecked text.
- **Employer text is fenced on the way to the model.** Descriptions, notes, quoted red-flag evidence and the report resources go through `fence.fence()`. Internal code (scanners, keyword gap) reads raw text via `_job_with_jd`; only tool output is fenced.
- **Real-world statuses take two calls.** 'applied' and 'referral_sent' are held by `update_status` and applied by `confirm_status` (single use, 10-minute expiry). Never apply them in one step, and never call `confirm_status` without the user's explicit yes.
- **No paid source from the MCP server.** `refresh_jobs` does not load `.env`, so Apify and other paid sources cannot run from Claude. Keep it that way.
- **A description that could not be fetched is not a clean scan.** `scan_job` returns `scanned: false`; never cache a fetch stub as a description.
- **The `Status` literal must equal `models.STATUSES`** (a test checks).
- **Personal data stays out of git:** `config/profile.md`, `data/`, `output/` and `.env` are ignored. Do not add real postings, resumes or contact details to tests or docs.

## Commands

```bash
pytest -q            # offline: seeded database, in-memory MCP client, no network
ruff check .
python run.py        # a real refresh: hits job boards (free sources only without .env keys)
```
