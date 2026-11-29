"""
app/routers/transparency_router.py
-----------------------------------
Verification, duplicate detection, and anonymised transparency dashboard.

Endpoints:
  - GET /api/transparency/dashboard   — aggregated CTC stats, zero PII
  - GET /api/transparency/audit/{offer_uid}  — public audit trail for an offer
  - GET /api/transparency/blacklist   — public safety blacklist
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import AuditLog, Blacklist, Offer, OfferStatus, User

router = APIRouter(prefix="/api/transparency", tags=["transparency"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class CompanyRoleStat(BaseModel):
    company: str
    role: str
    offer_count: int
    avg_ctc: float | None
    min_ctc: float | None
    max_ctc: float | None


class DashboardResponse(BaseModel):
    total_verified_offers: int
    stats: list[CompanyRoleStat]


class AuditEntry(BaseModel):
    action: str
    old_value: str | None
    new_value: str | None
    note: str | None
    created_at: str


class BlacklistEntry(BaseModel):
    id: int
    company_name: str
    reason: str
    created_at: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/dashboard", response_model=DashboardResponse)
def transparency_dashboard(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DashboardResponse:
    """
    Return anonymised, aggregated compensation data by company and role.

    Only verified offers with candidate consent are included.
    Zero PII is exposed — no names, emails, or individual offer IDs.
    """
    rows = (
        db.query(
            Offer.company,
            Offer.role,
            func.count(Offer.id).label("offer_count"),
            func.avg(Offer.ctc_total).label("avg_ctc"),
            func.min(Offer.ctc_total).label("min_ctc"),
            func.max(Offer.ctc_total).label("max_ctc"),
        )
        .filter(
            Offer.status == OfferStatus.verified,
            Offer.consent_to_share_comp.is_(True),
            Offer.ctc_total.is_not(None),
        )
        .group_by(Offer.company, Offer.role)
        .all()
    )

    total = db.query(func.count(Offer.id)).filter(Offer.status == OfferStatus.verified).scalar() or 0

    stats = [
        CompanyRoleStat(
            company=r.company,
            role=r.role,
            offer_count=r.offer_count,
            avg_ctc=round(r.avg_ctc, 2) if r.avg_ctc else None,
            min_ctc=r.min_ctc,
            max_ctc=r.max_ctc,
        )
        for r in rows
    ]

    return DashboardResponse(total_verified_offers=total, stats=stats)


@router.get("/audit/{offer_uid}", response_model=list[AuditEntry])
def get_audit_trail(
    offer_uid: str,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AuditEntry]:
    """
    Return the immutable audit trail for a specific offer.
    Actor names/IDs are intentionally omitted to avoid PII leakage to
    users who don't own the offer.
    """
    offer: Offer | None = db.query(Offer).filter(Offer.offer_uid == offer_uid).first()
    if not offer:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Offer not found")

    logs = (
        db.query(AuditLog)
        .filter(AuditLog.offer_id == offer.id)
        .order_by(AuditLog.created_at.asc())
        .all()
    )

    return [
        AuditEntry(
            action=log.action,
            old_value=log.old_value,
            new_value=log.new_value,
            note=log.note,
            created_at=log.created_at.isoformat(),
        )
        for log in logs
    ]


@router.get("/blacklist", response_model=list[BlacklistEntry])
def public_blacklist(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BlacklistEntry]:
    """Return the public list of blacklisted companies (active entries only)."""
    entries = (
        db.query(Blacklist)
        .filter(Blacklist.is_active.is_(True))
        .order_by(Blacklist.created_at.desc())
        .all()
    )
    return [
        BlacklistEntry(
            id=e.id,
            company_name=e.company_name,
            reason=e.reason,
            created_at=e.created_at.isoformat(),
        )
        for e in entries
    ]
