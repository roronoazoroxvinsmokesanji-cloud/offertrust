"""
app/routers/candidate_router.py
--------------------------------
Candidate-facing endpoints:
  - Upload an offer letter (PDF / PNG / JPG, max 5 MB)
  - List own offers
  - Update offer status (Accepted / Declined / Withdrawn / Joined)
  - Toggle consent_to_share_comp
"""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import require_candidate
from app.database import get_db
from app.models import AuditLog, Offer, OfferStatus, User

router = APIRouter(prefix="/api/candidate", tags=["candidate"])

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_CONTENT_TYPES = {"application/pdf", "image/png", "image/jpeg"}
MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class OfferOut(BaseModel):
    id: int
    offer_uid: str
    company: str
    role: str
    ctc_total: float | None
    ctc_fixed: float | None
    ctc_variable: float | None
    status: str
    consent_to_share_comp: bool
    is_duplicate: bool
    file_name: str | None
    verification_note: str | None
    created_at: str

    model_config = {"from_attributes": True}

    @classmethod
    def from_orm_safe(cls, offer: Offer) -> "OfferOut":
        return cls(
            id=offer.id,
            offer_uid=offer.offer_uid,
            company=offer.company,
            role=offer.role,
            ctc_total=offer.ctc_total,
            ctc_fixed=offer.ctc_fixed,
            ctc_variable=offer.ctc_variable,
            status=offer.status.value,
            consent_to_share_comp=offer.consent_to_share_comp,
            is_duplicate=offer.is_duplicate,
            file_name=offer.file_name,
            verification_note=offer.verification_note,
            created_at=offer.created_at.isoformat(),
        )


class StatusUpdateRequest(BaseModel):
    status: OfferStatus


class ConsentToggleRequest(BaseModel):
    consent: bool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

CANDIDATE_UPDATABLE_STATUSES = {
    OfferStatus.accepted,
    OfferStatus.declined,
    OfferStatus.withdrawn,
    OfferStatus.joined,
}


def _get_candidate_offer(db: Session, offer_id: int, candidate_id: int) -> Offer:
    """Fetch an offer owned by *candidate_id*, or raise 404."""
    offer: Offer | None = db.query(Offer).filter(
        Offer.id == offer_id,
        Offer.candidate_id == candidate_id,
    ).first()
    if not offer:
        raise HTTPException(status_code=404, detail="Offer not found")
    return offer


def _check_duplicate(db: Session, candidate_id: int, company: str, role: str, file_hash: str) -> Offer | None:
    """Return an existing offer if same (candidate+company+role) or same hash found."""
    by_hash = db.query(Offer).filter(
        Offer.file_hash == file_hash,
        Offer.candidate_id != candidate_id,
    ).first()
    if by_hash:
        return by_hash

    by_combo = db.query(Offer).filter(
        Offer.candidate_id == candidate_id,
        Offer.company == company,
        Offer.role == role,
    ).first()
    return by_combo


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/offers/upload", response_model=OfferOut, status_code=status.HTTP_201_CREATED)
async def upload_offer(
    current_user: Annotated[User, Depends(require_candidate)],
    db: Annotated[Session, Depends(get_db)],
    company: str = Form(...),
    role: str = Form(...),
    ctc_total: float | None = Form(None),
    ctc_fixed: float | None = Form(None),
    ctc_variable: float | None = Form(None),
    file: UploadFile = File(...),
) -> OfferOut:
    """
    Upload an offer letter document.

    Validates file type (PDF/PNG/JPG) and size (≤ 5 MB).
    Computes SHA-256 hash and flags duplicates automatically.
    """
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{file.content_type}'. Allowed: PDF, PNG, JPG",
        )

    # Stream in 64 KB chunks to cap memory usage and compute SHA-256 in a single pass
    ext = Path(file.filename or "upload").suffix or ".pdf"
    unique_name = f"{uuid.uuid4().hex}{ext}"
    dest = UPLOAD_DIR / unique_name
    hasher = hashlib.sha256()
    total_bytes = 0

    try:
        with open(dest, "wb") as fh:
            while chunk := await file.read(65536):
                total_bytes += len(chunk)
                if total_bytes > MAX_FILE_BYTES:
                    raise HTTPException(status_code=400, detail="File exceeds 5 MB limit")
                hasher.update(chunk)
                fh.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise

    file_hash = hasher.hexdigest()

    # Duplicate detection
    duplicate = _check_duplicate(db, current_user.id, company, role, file_hash)

    offer = Offer(
        offer_uid=f"OT-{uuid.uuid4().hex[:12].upper()}",
        candidate_id=current_user.id,
        company=company,
        role=role,
        ctc_total=ctc_total,
        ctc_fixed=ctc_fixed,
        ctc_variable=ctc_variable,
        status=OfferStatus.pending,
        file_path=str(dest),
        file_name=file.filename,
        file_hash=file_hash,
        is_duplicate=bool(duplicate),
        duplicate_of=duplicate.id if duplicate else None,
    )
    db.add(offer)
    db.flush()

    db.add(AuditLog(
        offer_id=offer.id,
        actor_id=current_user.id,
        action="offer_uploaded",
        new_value=OfferStatus.pending.value,
        note=f"File: {file.filename}, hash: {file_hash[:16]}…",
    ))
    db.commit()
    db.refresh(offer)
    return OfferOut.from_orm_safe(offer)


@router.get("/offers", response_model=list[OfferOut])
def list_my_offers(
    current_user: Annotated[User, Depends(require_candidate)],
    db: Annotated[Session, Depends(get_db)],
) -> list[OfferOut]:
    """Return all offers belonging to the authenticated candidate."""
    offers = db.query(Offer).filter(Offer.candidate_id == current_user.id).all()
    return [OfferOut.from_orm_safe(o) for o in offers]


@router.patch("/offers/{offer_id}/status", response_model=OfferOut)
def update_offer_status(
    offer_id: int,
    payload: StatusUpdateRequest,
    current_user: Annotated[User, Depends(require_candidate)],
    db: Annotated[Session, Depends(get_db)],
) -> OfferOut:
    """
    Candidate updates the lifecycle status of their own offer.
    Only Accepted / Declined / Withdrawn / Joined are permitted.
    """
    offer = _get_candidate_offer(db, offer_id, current_user.id)

    if payload.status not in CANDIDATE_UPDATABLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Candidates may only set status to: {[s.value for s in CANDIDATE_UPDATABLE_STATUSES]}",
        )

    old_status = offer.status.value
    offer.status = payload.status
    db.add(AuditLog(
        offer_id=offer.id,
        actor_id=current_user.id,
        action="status_changed",
        old_value=old_status,
        new_value=payload.status.value,
    ))
    db.commit()
    db.refresh(offer)
    return OfferOut.from_orm_safe(offer)


@router.patch("/offers/{offer_id}/consent", response_model=OfferOut)
def toggle_consent(
    offer_id: int,
    payload: ConsentToggleRequest,
    current_user: Annotated[User, Depends(require_candidate)],
    db: Annotated[Session, Depends(get_db)],
) -> OfferOut:
    """Toggle consent_to_share_comp — controls whether HR can see CTC details."""
    offer = _get_candidate_offer(db, offer_id, current_user.id)

    offer.consent_to_share_comp = payload.consent
    db.add(AuditLog(
        offer_id=offer.id,
        actor_id=current_user.id,
        action="consent_toggled",
        old_value=str(not payload.consent),
        new_value=str(payload.consent),
    ))
    db.commit()
    db.refresh(offer)
    return OfferOut.from_orm_safe(offer)
