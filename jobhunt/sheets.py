"""Google Sheets sync. Pushes the job queue to a sheet for glanceable tracking.

Activates when GOOGLE_SERVICE_ACCOUNT_JSON (path) and JOBHUNT_SHEET_ID are set.
Share the target sheet with the service-account email (Editor) first.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger("jobhunt.sheets")

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def available() -> bool:
    return bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
                and os.environ.get("JOBHUNT_SHEET_ID", "").strip())


def sync(header: list[str], rows: list[list], worksheet: str = "Queue") -> bool:
    if not available():
        log.warning("Google Sheets not configured -> sheet sync skipped")
        return False
    try:
        import gspread  # lazy
        from google.oauth2.service_account import Credentials  # lazy
    except ImportError:
        log.warning("gspread/google-auth not installed -> sheet sync skipped")
        return False
    creds = Credentials.from_service_account_file(
        os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"], scopes=SCOPES)
    gc = gspread.authorize(creds)
    sh = gc.open_by_key(os.environ["JOBHUNT_SHEET_ID"])
    try:
        ws = sh.worksheet(worksheet)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=worksheet, rows=max(len(rows) + 10, 100),
                              cols=len(header) + 2)
    ws.clear()
    ws.update([header] + [[str(c) for c in r] for r in rows], value_input_option="RAW")
    log.info("synced %d rows to sheet worksheet %r", len(rows), worksheet)
    return True
