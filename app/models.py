"""
app/models.py
-------------
SQLAlchemy ORM models for OfferTrust.

Tables
------
- users         : All platform users (candidate / hr / admin)
- offers        : Job offer letters (candidate-submitted or HR-issued)
- audit_logs    : Immutable event log for every offer state change
- fraud_reports : Fraud allegations with evidence attachments
- blacklist     : Companies/emails flagged after admin review
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------


class UserRole(str, enum.Enum):
    """Platform roles that drive RBAC."""
    candidate = "candidate"
    hr = "hr"
    admin = "admin"


class OfferStatus(str, enum.Enum):
    """Lifecycle states for an offer letter."""
    pending = "pending"           # uploaded by candidate, awaiting HR verification
    verified = "verified"         # confirmed as genuine by HR
    rejected = "rejected"         # rejected by HR (fake / duplicate)
    offered = "offered"           # HR-issued official offer
    accepted = "accepted"         # candidate accepted
    declined = "declined"         # candidate declined
    withdrawn = "withdrawn"       # company withdrew the offer
    joined = "joined"             # candidate joined the company


class FraudStatus(str, enum.Enum):
    """State of a fraud report in the admin review queue."""
    pending = "pending"
    approved = "approved"         # blacklisting approved
    rejected = "rejected"         # report dismissed


class AppealStatus(str, enum.Enum):
    """State of a blacklist appeal."""
    pending = "pending"
    upheld = "upheld"             # blacklist upheld
    overturned = "overturned"     # blacklist removed


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


class User(Base):
    """
    Platform user.  Passwords are stored as bcrypt hashes — never plaintext.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), nullable=False, default=UserRole.candidate)
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)   # HR's employer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # Relationships
    offers: Mapped[list["Offer"]] = relationship("Offer", back_populates="candidate", foreign_keys="Offer.candidate_id")
    issued_offers: Mapped[list["Offer"]] = relationship("Offer", back_populates="issuer", foreign_keys="Offer.issued_by")
    audit_logs: Mapped[list["AuditLog"]] = relationship("AuditLog", back_populates="actor")
    fraud_reports: Mapped[list["FraudReport"]] = relationship("FraudReport", back_populates="reporter", foreign_keys="FraudReport.reporter_id")


# ---------------------------------------------------------------------------
# Offers
# ---------------------------------------------------------------------------


class Offer(Base):
    """
    Represents a job offer letter — either uploaded by a candidate or
    issued directly by an HR user.

    Security: file_hash (SHA-256) enables duplicate-document detection
    without storing the full binary in the DB.
    """

    __tablename__ = "offers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    offer_uid: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    candidate_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    issued_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)

    company: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(200), nullable=False, index=True)

    # Compensation — stored in INR lakhs
    ctc_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    ctc_fixed: Mapped[float | None] = mapped_column(Float, nullable=True)
    ctc_variable: Mapped[float | None] = mapped_column(Float, nullable=True)

    status: Mapped[OfferStatus] = mapped_column(Enum(OfferStatus), nullable=False, default=OfferStatus.pending, index=True)

    # File metadata (candidate uploads)
    file_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # SHA-256 hex

    # Duplicate / fraud flags
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of: Mapped[int | None] = mapped_column(Integer, ForeignKey("offers.id"), nullable=True)

    # Privacy
    consent_to_share_comp: Mapped[bool] = mapped_column(Boolean, default=False)

    # Verification note from HR
    verification_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    candidate: Mapped["User"] = relationship("User", back_populates="offers", foreign_keys=[candidate_id])
    issuer: Mapped["User | None"] = relationship("User", back_populates="issued_offers", foreign_keys=[issued_by])
    audit_logs: Mapped[list["AuditLog"]] = relationship("AuditLog", back_populates="offer")
    fraud_reports: Mapped[list["FraudReport"]] = relationship("FraudReport", back_populates="offer")


# ---------------------------------------------------------------------------
# Audit Logs
# ---------------------------------------------------------------------------


class AuditLog(Base):
    """
    Immutable append-only log of every offer lifecycle event.
    Rows are never updated or deleted — only inserted.
    """

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    offer_id: Mapped[int] = mapped_column(Integer, ForeignKey("offers.id"), nullable=False, index=True)
    actor_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)   # e.g. "status_changed"
    old_value: Mapped[str | None] = mapped_column(String(200), nullable=True)
    new_value: Mapped[str | None] = mapped_column(String(200), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # Relationships
    offer: Mapped["Offer"] = relationship("Offer", back_populates="audit_logs")
    actor: Mapped["User | None"] = relationship("User", back_populates="audit_logs")


# ---------------------------------------------------------------------------
# Fraud Reports
# ---------------------------------------------------------------------------


class FraudReport(Base):
    """
    A report flagging a company or offer as fraudulent.
    Admin reviews and decides whether to approve blacklisting.
    """

    __tablename__ = "fraud_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    offer_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("offers.id"), nullable=True)
    reporter_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)

    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_path: Mapped[str | None] = mapped_column(String(512), nullable=True)

    status: Mapped[FraudStatus] = mapped_column(Enum(FraudStatus), nullable=False, default=FraudStatus.pending, index=True)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # Relationships
    offer: Mapped["Offer | None"] = relationship("Offer", back_populates="fraud_reports")
    reporter: Mapped["User"] = relationship("User", back_populates="fraud_reports", foreign_keys=[reporter_id])


# ---------------------------------------------------------------------------
# Blacklist
# ---------------------------------------------------------------------------


class Blacklist(Base):
    """
    Companies or contact emails confirmed as fraudulent by an admin.
    Visible to all authenticated users as a public safety list.
    """

    __tablename__ = "blacklist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    company_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    contact_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    added_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    fraud_report_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("fraud_reports.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    # Appeal fields
    appeal_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    appeal_status: Mapped[AppealStatus | None] = mapped_column(Enum(AppealStatus), nullable=True)
    appeal_reviewed_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    appeal_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
