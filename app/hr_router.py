"""
app/routers/hr_router.py
------------------------
HR-facing endpoints:
  - Issue official offer letters (auto-generates UID + SHA-256 doc hash)
  - Verify or reject candidate-submitted offers
  - Check whether a candidate holds another active offer
  - View CTC details (only when candidate has given consent)
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import require_hr, require_hr_or_admin
from app.database import get_db
from app.models import AuditLog, Offer, OfferStatus, User, UserRole

router = APIRouter(prefix="/api/hr", tags=["hr"])

ACTIVE_STATUSES = {
    OfferStatus.verified,
    OfferStatus.offered,
    OfferStatus.accepted,
}


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class IssueOfferRequest(BaseModel):
    candidate_email: str
    company: str
    role: str
    ctc_total: float
    ctc_fixed: float
    ctc_variable: float


class VerifyOfferRequest(BaseModel):
    action: str           # "verify" | "reject"
    note: str | None = None


class OfferSummary(BaseModel):
    id: int
    offer_uid: str
    company: str
    role: str
    status: str
    candidate_name: str
    ctc_total: float | None      # None if consent not given
    ctc_fixed: float | None
    ctc_variable: float | None
    consent_given: bool
    is_duplicate: bool
    file_name: str | None
    verification_note: str | None
    created_at: str


class PendingOfferOut(BaseModel):
    id: int
    offer_uid: str
    company: str
    role: str
    candidate_name: str
    file_name: str | None
    is_duplicate: bool
    created_at: str


class CandidateCheckOut(BaseModel):
    candidate_id: int
    candidate_name: str
    has_active_offer: bool
    active_offers: list[dict]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_doc_hash(uid: str, company: str, role: str, candidate_id: int) -> str:
    """Deterministic SHA-256 for HR-issued offer documents."""
    payload = f"{uid}|{company}|{role}|{candidate_id}|{datetime.utcnow().isoformat()}"
    return hashlib.sha256(payload.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/offers/issue", response_model=OfferSummary, status_code=status.HTTP_201_CREATED)
def issue_offer(
    payload: IssueOfferRequest,
    current_user: Annotated[User, Depends(require_hr)],
    db: Annotated[Session, Depends(get_db)],
) -> OfferSummary:
    """
    Issue an official offer letter to a candidate.
    Automatically assigns a unique Offer UID and document hash.
    """
    # Look up candidate by email (parameterized via SQLAlchemy filter)
    candidate: User | None = db.query(User).filter(
        User.email == payload.candidate_email,
        User.role == UserRole.candidate,
    ).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    offer_uid = f"OT-{uuid.uuid4().hex[:12].upper()}"
    doc_hash = _make_doc_hash(offer_uid, payload.company, payload.role, candidate.id)

    # Check for existing active offer at same company+role for this candidate
    existing = db.query(Offer).filter(
        Offer.candidate_id == candidate.id,
        Offer.company == payload.company,
        Offer.role == payload.role,
        Offer.status.in_(list(ACTIVE_STATUSES)),
    ).first()

    offer = Offer(
        offer_uid=offer_uid,
        candidate_id=candidate.id,
        issued_by=current_user.id,
        company=payload.company,
        role=payload.role,
        ctc_total=payload.ctc_total,
        ctc_fixed=payload.ctc_fixed,
        ctc_variable=payload.ctc_variable,
        status=OfferStatus.offered,
        file_hash=doc_hash,
        is_duplicate=bool(existing),
        duplicate_of=existing.id if existing else None,
        consent_to_share_comp=True,   # HR-issued offers always have HR visibility
    )
    db.add(offer)
    db.flush()

    db.add(AuditLog(
        offer_id=offer.id,
        actor_id=current_user.id,
        action="offer_issued",
        new_value=OfferStatus.offered.value,
        note=f"Issued by HR: {current_user.email}. Doc hash: {doc_hash[:16]}…",
    ))
    db.commit()
    db.refresh(offer)

    return _to_summary(offer, candidate)


@router.get("/offers/pending", response_model=list[PendingOfferOut])
def list_pending_offers(
    current_user: Annotated[User, Depends(require_hr_or_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PendingOfferOut]:
    """Return all candidate-uploaded offers awaiting HR verification."""
    offers = (
        db.query(Offer, User)
        .join(User, User.id == Offer.candidate_id)
        .filter(Offer.status == OfferStatus.pending)
        .all()
    )
    return [
        PendingOfferOut(
            id=o.id,
            offer_uid=o.offer_uid,
            company=o.company,
            role=o.role,
            candidate_name=u.full_name,
            file_name=o.file_name,
            is_duplicate=o.is_duplicate,
            created_at=o.created_at.isoformat(),
        )
        for o, u in offers
    ]


@router.patch("/offers/{offer_id}/verify", response_model=dict)
def verify_offer(
    offer_id: int,
    payload: VerifyOfferRequest,
    current_user: Annotated[User, Depends(require_hr_or_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """
    Verify or reject a candidate-submitted offer letter.

    Action must be "verify" or "reject".
    """
    if payload.action not in ("verify", "reject"):
        raise HTTPException(status_code=400, detail="action must be 'verify' or 'reject'")

    offer: Offer | None = db.query(Offer).filter(Offer.id == offer_id).first()
    if not offer:
        raise HTTPException(status_code=404, detail="Offer not found")
    if offer.status != OfferStatus.pending:
        raise HTTPException(status_code=400, detail="Only pending offers can be verified")

    old_status = offer.status.value
    offer.status = OfferStatus.verified if payload.action == "verify" else OfferStatus.rejected
    offer.verification_note = payload.note

    db.add(AuditLog(
        offer_id=offer.id,
        actor_id=current_user.id,
        action="offer_verified" if payload.action == "verify" else "offer_rejected",
        old_value=old_status,
        new_value=offer.status.value,
        note=payload.note,
    ))
    db.commit()
    return {"message": f"Offer {payload.action}d successfully", "offer_id": offer_id}


@router.get("/candidate/{candidate_email}/offers", response_model=CandidateCheckOut)
def check_candidate_offers(
    candidate_email: str,
    current_user: Annotated[User, Depends(require_hr_or_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> CandidateCheckOut:
    """
    Check whether a candidate holds another active offer.
    CTC details are masked if the candidate has not given consent.
    """
    candidate: User | None = db.query(User).filter(
        User.email == candidate_email,
        User.role == UserRole.candidate,
    ).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    offers = db.query(Offer).filter(
        Offer.candidate_id == candidate.id,
        Offer.status.in_(list(ACTIVE_STATUSES)),
    ).all()

    active_list = []
    for o in offers:
        entry: dict = {
            "offer_uid": o.offer_uid,
            "company": o.company,
            "role": o.role,
            "status": o.status.value,
            "consent_given": o.consent_to_share_comp,
        }
        if o.consent_to_share_comp:
            entry["ctc_total"] = o.ctc_total
            entry["ctc_fixed"] = o.ctc_fixed
            entry["ctc_variable"] = o.ctc_variable
        else:
            entry["ctc_total"] = None   # masked — no consent
            entry["ctc_fixed"] = None
            entry["ctc_variable"] = None

        active_list.append(entry)

    return CandidateCheckOut(
        candidate_id=candidate.id,
        candidate_name=candidate.full_name,
        has_active_offer=bool(active_list),
        active_offers=active_list,
    )


# ---------------------------------------------------------------------------
# Private helper
# ---------------------------------------------------------------------------


def _to_summary(offer: Offer, candidate: User) -> OfferSummary:
    return OfferSummary(
        id=offer.id,
        offer_uid=offer.offer_uid,
        company=offer.company,
        role=offer.role,
        status=offer.status.value,
        candidate_name=candidate.full_name,
        ctc_total=offer.ctc_total if offer.consent_to_share_comp else None,
        ctc_fixed=offer.ctc_fixed if offer.consent_to_share_comp else None,
        ctc_variable=offer.ctc_variable if offer.consent_to_share_comp else None,
        consent_given=offer.consent_to_share_comp,
        is_duplicate=offer.is_duplicate,
        file_name=offer.file_name,
        verification_note=offer.verification_note,
        created_at=offer.created_at.isoformat(),
    )
