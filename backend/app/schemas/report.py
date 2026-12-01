"""Pydantic v2 schemas for Excel report generation and download jobs."""

from datetime import datetime
from uuid import UUID
from pydantic import BaseModel


class ReportGenerateRequest(BaseModel):
    """Configuration options for report generation."""

    include_matched: bool = True
    include_mismatches: bool = True
    include_pr_only: bool = True
    include_gstr2b_only: bool = True
    include_reviewed: bool = True


class ReportJobResponse(BaseModel):
    """Status metadata for report generation job."""

    job_id: UUID
    session_id: UUID
    status: str  # "pending", "generating", "ready", "failed"
    created_at: datetime
    download_url: str | None
