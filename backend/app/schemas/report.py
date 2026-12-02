"""Pydantic v2 schemas for Excel report generation and download."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

ReportSection = Literal[
    "executive_summary",
    "matched",
    "mismatches",
    "pr_only",
    "gstr2b_only",
    "duplicates",
    "audit_log",
]
ALL_REPORT_SECTIONS: tuple[str, ...] = (
    "executive_summary",
    "matched",
    "mismatches",
    "pr_only",
    "gstr2b_only",
    "duplicates",
    "audit_log",
)


class ReportGenerateRequest(BaseModel):
    """Which workbook tabs to include. ``None`` / empty means every section.

    The "Summary" and "All Records" tabs are always included.
    """

    sections: list[ReportSection] | None = None


class ReportJobResponse(BaseModel):
    """Report availability metadata; ``download_url`` streams a freshly generated workbook."""

    job_id: UUID
    session_id: UUID
    status: str  # "ready"
    created_at: datetime
    download_url: str
