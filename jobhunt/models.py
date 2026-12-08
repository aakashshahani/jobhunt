from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime


@dataclass
class Job:
    """A normalized job posting from any source."""

    source: str                    # greenhouse | lever | ashby | apify:linkedin | ...
    company: str                   # board token / slug used to fetch
    company_name: str              # display name
    title: str
    location: str
    url: str
    job_id: str
    posted_at: datetime | None = None   # tz-aware UTC when known
    remote: bool | None = None
    department: str = ""
    description: str = ""                   # JD text if the source provides it
                                            # (transient; used for the JD scan, not stored)

    # enrichment (filled downstream)
    sponsors_h1b: bool | None = None     # True/False/None(unknown)
    entry_signal: bool = False              # title explicitly signals new-grad/entry
    fit_score: int | None = None
    prescore: int | None = None              # free pre-ranking (score.prescore); fit_score wins
    resume_variant: str = ""
    status: str = "new"                     # new | queued | applied | referral_sent | ...
    notes: str = ""

    def key(self) -> str:
        return f"{self.source}:{self.company}:{self.job_id}"

    def to_row(self) -> dict:
        d = asdict(self)
        d["posted_at"] = self.posted_at.isoformat() if self.posted_at else ""
        return d
