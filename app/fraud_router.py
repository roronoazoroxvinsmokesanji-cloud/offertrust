"""
app/routers/fraud_router.py
----------------------------
Fraud reporting, blacklist management, and appeals.

Endpoints:
  - POST /api/fraud/report              — submit a fraud report
  - GET  /api/fraud/reports             — admin: list all reports
  - PATCH /api/fraud/reports/{id}/review — admin: approve / reject
  - POST /api/fraud/blacklist/{id}/appeal — submit a blacklist appeal
  - GET  /api/fraud/blacklist           — admin: full blacklist with appeals
  - PATCH /api/fraud/blacklist/{id}/appeal/review — admin: rule on appeal
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.models import (
    AppealStatus,
    Blacklist,
    FraudReport,
    FraudStatus,
    User,
)

router = APIRouter(prefix="/api/fraud", tags=["fraud"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class FraudReportRequest(BaseModel):
    company_name: str
    description: str
    offer_id: int | None = None


class ReviewRequest(BaseModel):
    action: str           # "approve" | "reject"
    reason: str
    blacklist_contact_email: str | None = None


class AppealRequest(BaseModel):
    appeal_text: str


class AppealReviewRequest(BaseModel):
    action: str    # "uphold" | "overturn"
    note: str


class FraudReportOut(BaseModel):
    id: int
    company_name: str
    description: str
    status: str
    reporter_name: str
    admin_note: str | None
    created_at: str


class BlacklistOut(BaseModel):
    id: int
    company_name: str
    contact_email: str | None
    reason: str
    is_active: bool
    appeal_status: str | None
    appeal_text: str | None
    appeal_note: str | None
    created_at: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/report", response_model=FraudReportOut, status_code=status.HTTP_201_CREATED)
def submit_fraud_report(
    payload: FraudReportRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> FraudReportOut:
    """Submit a fraud report against a company (any authenticated user)."""
    report = FraudReport(
        company_name=payload.company_name,
        description=payload.description,
        offer_id=payload.offer_id,
        reporter_id=current_user.id,
        status=FraudStatus.pending,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return _report_out(report, current_user.full_name)


@router.get("/reports", response_model=list[FraudReportOut])
def list_fraud_reports(
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[FraudReportOut]:
    """Admin: list all fraud reports with reporter details."""
    rows = (
        db.query(FraudReport, User)
        .join(User, User.id == FraudReport.reporter_id)
        .order_by(FraudReport.created_at.desc())
        .all()
    )
    return [_report_out(r, u.full_name) for r, u in rows]


@router.patch("/reports/{report_id}/review", response_model=dict)
def review_fraud_report(
    report_id: int,
    payload: ReviewRequest,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """
    Admin approves or rejects a fraud report.

    Approving automatically creates a Blacklist entry.
    A mandatory *reason* must be provided for auditability.
    """
    if payload.action not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="action must be 'approve' or 'reject'")
    if not payload.reason.strip():
        raise HTTPException(status_code=400, detail="A reason is mandatory for admin review")

    report: FraudReport | None = db.query(FraudReport).filter(FraudReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Fraud report not found")
    if report.status != FraudStatus.pending:
        raise HTTPException(status_code=400, detail="Report already reviewed")

    report.status = FraudStatus.approved if payload.action == "approve" else FraudStatus.rejected
    report.admin_note = payload.reason
    report.reviewed_by = current_user.id
    report.reviewed_at = datetime.now(timezone.utc)

    blacklist_id = None
    if payload.action == "approve":
        entry = Blacklist(
            company_name=report.company_name,
            contact_email=payload.blacklist_contact_email,
            reason=payload.reason,
            added_by=current_user.id,
            fraud_report_id=report.id,
        )
        db.add(entry)
        db.flush()
        blacklist_id = entry.id

    db.commit()
    return {
        "message": f"Report {payload.action}d",
        "blacklisted": payload.action == "approve",
        "blacklist_id": blacklist_id,
    }


@router.post("/blacklist/{blacklist_id}/appeal", response_model=dict)
def submit_appeal(
    blacklist_id: int,
    payload: AppealRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Submit an appeal against a blacklist entry."""
    entry: Blacklist | None = db.query(Blacklist).filter(Blacklist.id == blacklist_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Blacklist entry not found")
    if entry.appeal_status is not None:
        raise HTTPException(status_code=400, detail="An appeal already exists for this entry")

    entry.appeal_text = payload.appeal_text
    entry.appeal_status = AppealStatus.pending
    db.commit()
    return {"message": "Appeal submitted successfully", "blacklist_id": blacklist_id}


@router.get("/blacklist/admin", response_model=list[BlacklistOut])
def admin_blacklist(
    _: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BlacklistOut]:
    """Admin: full blacklist including pending appeals."""
    entries = db.query(Blacklist).order_by(Blacklist.created_at.desc()).all()
    return [_bl_out(e) for e in entries]


@router.patch("/blacklist/{blacklist_id}/appeal/review", response_model=dict)
def review_appeal(
    blacklist_id: int,
    payload: AppealReviewRequest,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Admin rules on a blacklist appeal: uphold or overturn."""
    if payload.action not in ("uphold", "overturn"):
        raise HTTPException(status_code=400, detail="action must be 'uphold' or 'overturn'")

    entry: Blacklist | None = db.query(Blacklist).filter(Blacklist.id == blacklist_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Blacklist entry not found")
    if entry.appeal_status != AppealStatus.pending:
        raise HTTPException(status_code=400, detail="No pending appeal on this entry")

    entry.appeal_status = AppealStatus.upheld if payload.action == "uphold" else AppealStatus.overturned
    entry.appeal_note = payload.note
    entry.appeal_reviewed_by = current_user.id

    if payload.action == "overturn":
        entry.is_active = False   # remove from public blacklist

    db.commit()
    return {"message": f"Appeal {payload.action}d", "blacklist_id": blacklist_id}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _report_out(r: FraudReport, reporter_name: str) -> FraudReportOut:
    return FraudReportOut(
        id=r.id,
        company_name=r.company_name,
        description=r.description,
        status=r.status.value,
        reporter_name=reporter_name,
        admin_note=r.admin_note,
        created_at=r.created_at.isoformat(),
    )


def _bl_out(e: Blacklist) -> BlacklistOut:
    return BlacklistOut(
        id=e.id,
        company_name=e.company_name,
        contact_email=e.contact_email,
        reason=e.reason,
        is_active=e.is_active,
        appeal_status=e.appeal_status.value if e.appeal_status else None,
        appeal_text=e.appeal_text,
        appeal_note=e.appeal_note,
        created_at=e.created_at.isoformat(),
    )
