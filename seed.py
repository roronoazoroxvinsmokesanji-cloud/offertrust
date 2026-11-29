"""
seed.py
-------
Startup seed script for OfferTrust.

Populates the database with:
  - 3 demo users  : candidate@demo.com / hr@demo.com / admin@demo.com
                    (password for all three: Demo@1234)
  - 4 sample offers in various states so judges can explore immediately.

Run with:  python seed.py
"""

import uuid
import hashlib
from datetime import datetime, timedelta

from app.database import init_db, SessionLocal
from app.models import AuditLog, Offer, OfferStatus, User, UserRole
from passlib.context import CryptContext

pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")

DEMO_PASSWORD = "Demo@1234"


def _hash(pw: str) -> str:
    return pwd_ctx.hash(pw)


def _offer_uid() -> str:
    return f"OT-{uuid.uuid4().hex[:12].upper()}"


def _fake_hash(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def seed() -> None:
    """Create demo users and sample offers if the DB is empty."""
    init_db()
    db = SessionLocal()
    try:
        # -----------------------------------------------------------------
        # Users
        # -----------------------------------------------------------------
        if db.query(User).count() > 0:
            print("Database already seeded — skipping.")
            return

        candidate = User(
            email="candidate@demo.com",
            full_name="Priya Sharma",
            hashed_password=_hash(DEMO_PASSWORD),
            role=UserRole.candidate,
        )
        hr = User(
            email="hr@demo.com",
            full_name="Rahul Verma",
            hashed_password=_hash(DEMO_PASSWORD),
            role=UserRole.hr,
            company="TechNova Solutions",
        )
        admin = User(
            email="admin@demo.com",
            full_name="Admin User",
            hashed_password=_hash(DEMO_PASSWORD),
            role=UserRole.admin,
        )
        db.add_all([candidate, hr, admin])
        db.flush()   # get IDs without committing

        # -----------------------------------------------------------------
        # Offers
        # -----------------------------------------------------------------
        base = datetime.utcnow()

        offer1 = Offer(
            offer_uid=_offer_uid(),
            candidate_id=candidate.id,
            issued_by=hr.id,
            company="TechNova Solutions",
            role="Software Engineer II",
            ctc_total=18.5,
            ctc_fixed=14.0,
            ctc_variable=4.5,
            status=OfferStatus.verified,
            consent_to_share_comp=True,
            file_hash=_fake_hash("technova-offer-priya"),
            verification_note="Verified against official records.",
            created_at=base - timedelta(days=10),
        )

        offer2 = Offer(
            offer_uid=_offer_uid(),
            candidate_id=candidate.id,
            issued_by=None,
            company="InnovateSoft",
            role="Backend Developer",
            ctc_total=14.0,
            ctc_fixed=11.0,
            ctc_variable=3.0,
            status=OfferStatus.pending,
            consent_to_share_comp=False,
            file_hash=_fake_hash("innovatesoft-offer-priya"),
            file_name="offer_innovatesoft.pdf",
            created_at=base - timedelta(days=5),
        )

        offer3 = Offer(
            offer_uid=_offer_uid(),
            candidate_id=candidate.id,
            issued_by=hr.id,
            company="TechNova Solutions",
            role="Senior Backend Developer",
            ctc_total=28.0,
            ctc_fixed=22.0,
            ctc_variable=6.0,
            status=OfferStatus.accepted,
            consent_to_share_comp=True,
            file_hash=_fake_hash("technova-offer2-priya"),
            verification_note="Official offer issued via portal.",
            created_at=base - timedelta(days=3),
        )

        offer4 = Offer(
            offer_uid=_offer_uid(),
            candidate_id=candidate.id,
            issued_by=None,
            company="ShadowHire Ltd",
            role="Data Analyst",
            ctc_total=12.0,
            ctc_fixed=10.0,
            ctc_variable=2.0,
            status=OfferStatus.rejected,
            consent_to_share_comp=False,
            file_hash=_fake_hash("shadowhire-offer-priya"),
            file_name="offer_shadowhire.pdf",
            verification_note="Document hash mismatch — potential fraud.",
            created_at=base - timedelta(days=7),
        )

        db.add_all([offer1, offer2, offer3, offer4])
        db.flush()

        # -----------------------------------------------------------------
        # Audit Logs
        # -----------------------------------------------------------------
        logs = [
            AuditLog(offer_id=offer1.id, actor_id=hr.id,
                     action="status_changed", old_value="pending", new_value="verified",
                     note="HR verified the document."),
            AuditLog(offer_id=offer3.id, actor_id=hr.id,
                     action="offer_issued", old_value=None, new_value="offered",
                     note="Official offer issued by HR."),
            AuditLog(offer_id=offer3.id, actor_id=candidate.id,
                     action="status_changed", old_value="offered", new_value="accepted",
                     note="Candidate accepted the offer."),
            AuditLog(offer_id=offer4.id, actor_id=hr.id,
                     action="status_changed", old_value="pending", new_value="rejected",
                     note="Duplicate document hash detected."),
        ]
        db.add_all(logs)
        db.commit()

        print("✅ Seed complete!")
        print("   candidate@demo.com  /  Demo@1234  (role: candidate)")
        print("   hr@demo.com         /  Demo@1234  (role: hr)")
        print("   admin@demo.com      /  Demo@1234  (role: admin)")

    except Exception as exc:
        db.rollback()
        raise exc
    finally:
        db.close()


if __name__ == "__main__":
    seed()
