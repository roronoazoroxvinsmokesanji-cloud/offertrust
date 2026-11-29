"""
tests/test_app.py
-----------------
Comprehensive pytest suite for OfferTrust using FastAPI TestClient.

Coverage:
  - Authentication (register, login, bad credentials)
  - RBAC (wrong-role blocks)
  - Issuing & verifying an offer
  - Duplicate offer detection
  - HR consent enforcement
  - Fraud reporting workflow
  - Transparency dashboard (zero PII)
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure repo root is on sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Use an in-memory SQLite DB for tests — no file side-effects
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_offertrust.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402

# ---------------------------------------------------------------------------
# In-memory test database
# ---------------------------------------------------------------------------

TEST_DB_URL = "sqlite:///./test_offertrust.db"
engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(scope="session", autouse=True)
def setup_db():
    """Create all tables before tests, drop after."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    # Clean up DB file
    db_path = Path("test_offertrust.db")
    if db_path.exists():
        db_path.unlink()


@pytest.fixture
def client():
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


# ---------------------------------------------------------------------------
# Fixtures: registered users
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def candidate_token(setup_db):
    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={
            "email": "cand_test@test.com",
            "full_name": "Test Candidate",
            "password": "Test@1234",
            "role": "candidate",
        })
        assert r.status_code == 201, r.text
        return r.json()["access_token"]


@pytest.fixture(scope="module")
def hr_token(setup_db):
    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={
            "email": "hr_test@test.com",
            "full_name": "Test HR",
            "password": "Test@1234",
            "role": "hr",
            "company": "TestCorp",
        })
        assert r.status_code == 201, r.text
        return r.json()["access_token"]


@pytest.fixture(scope="module")
def admin_token(setup_db):
    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={
            "email": "admin_test@test.com",
            "full_name": "Test Admin",
            "password": "Test@1234",
            "role": "admin",
        })
        assert r.status_code == 201, r.text
        return r.json()["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ===========================================================================
# Authentication tests
# ===========================================================================

class TestAuth:
    def test_register_candidate(self, client):
        r = client.post("/api/auth/register", json={
            "email": "new_cand@test.com",
            "full_name": "New Cand",
            "password": "Password1",
            "role": "candidate",
        })
        assert r.status_code == 201
        assert "access_token" in r.json()

    def test_register_duplicate_email_fails(self, client):
        payload = {
            "email": "dup@test.com",
            "full_name": "Dup",
            "password": "Password1",
            "role": "candidate",
        }
        client.post("/api/auth/register", json=payload)
        r = client.post("/api/auth/register", json=payload)
        assert r.status_code == 400

    def test_login_success(self, client):
        client.post("/api/auth/register", json={
            "email": "login_ok@test.com",
            "full_name": "Login OK",
            "password": "Login@123",
            "role": "candidate",
        })
        r = client.post("/api/auth/login", data={
            "username": "login_ok@test.com",
            "password": "Login@123",
        })
        assert r.status_code == 200
        assert r.json()["token_type"] == "bearer"

    def test_login_bad_password(self, client):
        r = client.post("/api/auth/login", data={
            "username": "login_ok@test.com",
            "password": "Wrong!",
        })
        assert r.status_code == 401

    def test_me_requires_auth(self, client):
        r = client.get("/api/auth/me")
        assert r.status_code == 401

    def test_me_returns_profile(self, client, candidate_token):
        r = client.get("/api/auth/me", headers=auth(candidate_token))
        assert r.status_code == 200
        assert r.json()["role"] == "candidate"

    def test_short_password_rejected(self, client):
        r = client.post("/api/auth/register", json={
            "email": "short@test.com",
            "full_name": "Short",
            "password": "123",
            "role": "candidate",
        })
        assert r.status_code == 422


# ===========================================================================
# RBAC tests
# ===========================================================================

class TestRBAC:
    def test_candidate_cannot_access_hr_route(self, client, candidate_token):
        r = client.get("/api/hr/offers/pending", headers=auth(candidate_token))
        assert r.status_code == 403

    def test_hr_cannot_access_admin_route(self, client, hr_token):
        r = client.get("/api/fraud/reports", headers=auth(hr_token))
        assert r.status_code == 403

    def test_candidate_cannot_issue_offer(self, client, candidate_token):
        r = client.post("/api/hr/offers/issue", json={
            "candidate_email": "x@x.com",
            "company": "X",
            "role": "Dev",
            "ctc_total": 10,
            "ctc_fixed": 8,
            "ctc_variable": 2,
        }, headers=auth(candidate_token))
        assert r.status_code == 403

    def test_unauthenticated_blocked(self, client):
        r = client.get("/api/candidate/offers")
        assert r.status_code == 401


# ===========================================================================
# Offer upload and listing tests
# ===========================================================================

class TestCandidateOffers:
    def test_upload_offer_pdf(self, client, candidate_token):
        fake_pdf = b"%PDF-1.4 fake pdf content"
        r = client.post(
            "/api/candidate/offers/upload",
            files={"file": ("offer.pdf", io.BytesIO(fake_pdf), "application/pdf")},
            data={"company": "ACME Corp", "role": "Engineer", "ctc_total": "12.0",
                  "ctc_fixed": "10.0", "ctc_variable": "2.0"},
            headers=auth(candidate_token),
        )
        assert r.status_code == 201
        data = r.json()
        assert data["company"] == "ACME Corp"
        assert data["status"] == "pending"
        return data["id"]

    def test_upload_invalid_file_type(self, client, candidate_token):
        r = client.post(
            "/api/candidate/offers/upload",
            files={"file": ("script.py", io.BytesIO(b"print()"), "text/plain")},
            data={"company": "ACME", "role": "Dev"},
            headers=auth(candidate_token),
        )
        assert r.status_code == 400

    def test_list_offers(self, client, candidate_token):
        r = client.get("/api/candidate/offers", headers=auth(candidate_token))
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_update_status(self, client, candidate_token):
        # Upload first
        fake_pdf = b"%PDF-1.4 another"
        up = client.post(
            "/api/candidate/offers/upload",
            files={"file": ("offer2.pdf", io.BytesIO(fake_pdf), "application/pdf")},
            data={"company": "BetaCo", "role": "Analyst"},
            headers=auth(candidate_token),
        )
        offer_id = up.json()["id"]
        r = client.patch(
            f"/api/candidate/offers/{offer_id}/status",
            json={"status": "declined"},
            headers=auth(candidate_token),
        )
        assert r.status_code == 200
        assert r.json()["status"] == "declined"

    def test_toggle_consent(self, client, candidate_token):
        offers = client.get("/api/candidate/offers", headers=auth(candidate_token)).json()
        offer_id = offers[0]["id"]
        r = client.patch(
            f"/api/candidate/offers/{offer_id}/consent",
            json={"consent": True},
            headers=auth(candidate_token),
        )
        assert r.status_code == 200
        assert r.json()["consent_to_share_comp"] is True


# ===========================================================================
# HR — issue and verify offers
# ===========================================================================

class TestHROffers:
    def test_issue_offer(self, client, hr_token, candidate_token):
        # Get candidate email
        me = client.get("/api/auth/me", headers=auth(candidate_token)).json()
        r = client.post("/api/hr/offers/issue", json={
            "candidate_email": me["email"],
            "company": "TestCorp",
            "role": "Senior Dev",
            "ctc_total": 25.0,
            "ctc_fixed": 20.0,
            "ctc_variable": 5.0,
        }, headers=auth(hr_token))
        assert r.status_code == 201
        data = r.json()
        assert data["status"] == "offered"
        assert data["offer_uid"].startswith("OT-")

    def test_verify_pending_offer(self, client, hr_token, candidate_token):
        # Upload a pending offer
        fake_pdf = b"%PDF-1.4 for verify"
        up = client.post(
            "/api/candidate/offers/upload",
            files={"file": ("verify_me.pdf", io.BytesIO(fake_pdf), "application/pdf")},
            data={"company": "VerifyComp", "role": "QA"},
            headers=auth(candidate_token),
        )
        offer_id = up.json()["id"]

        r = client.patch(
            f"/api/hr/offers/{offer_id}/verify",
            json={"action": "verify", "note": "Looks good"},
            headers=auth(hr_token),
        )
        assert r.status_code == 200
        assert "verified" in r.json()["message"]

    def test_reject_pending_offer(self, client, hr_token, candidate_token):
        fake_pdf = b"%PDF-1.4 reject me"
        up = client.post(
            "/api/candidate/offers/upload",
            files={"file": ("reject_me.pdf", io.BytesIO(fake_pdf), "application/pdf")},
            data={"company": "FakeComp", "role": "Manager"},
            headers=auth(candidate_token),
        )
        offer_id = up.json()["id"]

        r = client.patch(
            f"/api/hr/offers/{offer_id}/verify",
            json={"action": "reject", "note": "Fake document"},
            headers=auth(hr_token),
        )
        assert r.status_code == 200
        assert "reject" in r.json()["message"]

    def test_check_candidate_offers_no_consent(self, client, hr_token, candidate_token):
        """CTC must be masked when consent is off."""
        me = client.get("/api/auth/me", headers=auth(candidate_token)).json()

        # Upload with consent OFF
        fake_pdf = b"%PDF-1.4 consent test"
        up = client.post(
            "/api/candidate/offers/upload",
            files={"file": ("consent_off.pdf", io.BytesIO(fake_pdf), "application/pdf")},
            data={"company": "ConsentCo", "role": "Dev", "ctc_total": "30.0",
                  "ctc_fixed": "25.0", "ctc_variable": "5.0"},
            headers=auth(candidate_token),
        )
        offer_id = up.json()["id"]

        # Ensure consent is OFF
        client.patch(
            f"/api/candidate/offers/{offer_id}/consent",
            json={"consent": False},
            headers=auth(candidate_token),
        )
        # Verify the offer so it appears in active list
        client.patch(
            f"/api/hr/offers/{offer_id}/verify",
            json={"action": "verify", "note": "ok"},
            headers=auth(hr_token),
        )

        r = client.get(
            f"/api/hr/candidate/{me['email']}/offers",
            headers=auth(hr_token),
        )
        assert r.status_code == 200
        for o in r.json()["active_offers"]:
            if o["company"] == "ConsentCo":
                assert o["ctc_total"] is None, "CTC must be hidden when consent is off"

    def test_check_candidate_offers_with_consent(self, client, hr_token, candidate_token):
        """CTC should be visible when consent is on."""
        me = client.get("/api/auth/me", headers=auth(candidate_token)).json()

        fake_pdf = b"%PDF-1.4 consent on"
        up = client.post(
            "/api/candidate/offers/upload",
            files={"file": ("consent_on.pdf", io.BytesIO(fake_pdf), "application/pdf")},
            data={"company": "OpenCo", "role": "Lead", "ctc_total": "40.0",
                  "ctc_fixed": "32.0", "ctc_variable": "8.0"},
            headers=auth(candidate_token),
        )
        offer_id = up.json()["id"]

        # Turn consent ON
        client.patch(
            f"/api/candidate/offers/{offer_id}/consent",
            json={"consent": True},
            headers=auth(candidate_token),
        )
        # Verify
        client.patch(
            f"/api/hr/offers/{offer_id}/verify",
            json={"action": "verify", "note": "ok"},
            headers=auth(hr_token),
        )

        r = client.get(
            f"/api/hr/candidate/{me['email']}/offers",
            headers=auth(hr_token),
        )
        assert r.status_code == 200
        for o in r.json()["active_offers"]:
            if o["company"] == "OpenCo":
                assert o["ctc_total"] == 40.0


# ===========================================================================
# Duplicate detection
# ===========================================================================

class TestDuplicateDetection:
    def test_duplicate_hash_flagged(self, client, candidate_token):
        """Uploading the same file content (same hash) should flag is_duplicate."""
        content = b"%PDF-1.4 exact duplicate content xyz"
        for _ in range(2):
            client.post(
                "/api/candidate/offers/upload",
                files={"file": ("dup.pdf", io.BytesIO(content), "application/pdf")},
                data={"company": "DupCo", "role": "Engineer"},
                headers=auth(candidate_token),
            )

        offers = client.get("/api/candidate/offers", headers=auth(candidate_token)).json()
        dup_offers = [o for o in offers if o["company"] == "DupCo"]
        # At least one of them should be flagged
        flags = [o["is_duplicate"] for o in dup_offers]
        assert True in flags


# ===========================================================================
# Transparency Dashboard
# ===========================================================================

class TestTransparency:
    def test_dashboard_no_pii(self, client, candidate_token):
        """Dashboard response must not contain any email or name fields."""
        r = client.get("/api/transparency/dashboard", headers=auth(candidate_token))
        assert r.status_code == 200
        text = r.text
        # Rough PII checks
        assert "cand_test@test.com" not in text
        assert "Test Candidate" not in text

    def test_dashboard_structure(self, client, candidate_token):
        r = client.get("/api/transparency/dashboard", headers=auth(candidate_token))
        body = r.json()
        assert "total_verified_offers" in body
        assert "stats" in body

    def test_public_blacklist(self, client, candidate_token):
        r = client.get("/api/transparency/blacklist", headers=auth(candidate_token))
        assert r.status_code == 200
        assert isinstance(r.json(), list)


# ===========================================================================
# Fraud & Blacklist
# ===========================================================================

class TestFraud:
    def test_submit_fraud_report(self, client, candidate_token):
        r = client.post("/api/fraud/report", json={
            "company_name": "ScamCorp",
            "description": "Fake offer letters with no JD.",
        }, headers=auth(candidate_token))
        assert r.status_code == 201
        assert r.json()["status"] == "pending"

    def test_admin_approve_report(self, client, admin_token, candidate_token):
        # Submit a report
        r = client.post("/api/fraud/report", json={
            "company_name": "FraudInc",
            "description": "Ghost company.",
        }, headers=auth(candidate_token))
        report_id = r.json()["id"]

        # Admin approves
        r = client.patch(f"/api/fraud/reports/{report_id}/review", json={
            "action": "approve",
            "reason": "Verified as ghost company.",
        }, headers=auth(admin_token))
        assert r.status_code == 200
        assert r.json()["blacklisted"] is True

    def test_admin_reject_report(self, client, admin_token, candidate_token):
        r = client.post("/api/fraud/report", json={
            "company_name": "SafeCo",
            "description": "Suspicious but unverified.",
        }, headers=auth(candidate_token))
        report_id = r.json()["id"]

        r = client.patch(f"/api/fraud/reports/{report_id}/review", json={
            "action": "reject",
            "reason": "No evidence.",
        }, headers=auth(admin_token))
        assert r.status_code == 200
        assert r.json()["blacklisted"] is False

    def test_missing_reason_blocked(self, client, admin_token, candidate_token):
        r = client.post("/api/fraud/report", json={
            "company_name": "NeedReason",
            "description": "Test.",
        }, headers=auth(candidate_token))
        report_id = r.json()["id"]

        r = client.patch(f"/api/fraud/reports/{report_id}/review", json={
            "action": "approve",
            "reason": "   ",  # blank reason
        }, headers=auth(admin_token))
        assert r.status_code == 400

    def test_appeal_submission(self, client, candidate_token, admin_token):
        # Create and approve a report to generate a blacklist entry
        r = client.post("/api/fraud/report", json={
            "company_name": "AppealCo",
            "description": "Appeal test.",
        }, headers=auth(candidate_token))
        report_id = r.json()["id"]

        client.patch(f"/api/fraud/reports/{report_id}/review", json={
            "action": "approve",
            "reason": "Flagged.",
        }, headers=auth(admin_token))

        # Find the blacklist entry
        bl = client.get("/api/fraud/blacklist/admin", headers=auth(admin_token)).json()
        entry = next((e for e in bl if e["company_name"] == "AppealCo"), None)
        assert entry is not None

        r = client.post(f"/api/fraud/blacklist/{entry['id']}/appeal", json={
            "appeal_text": "We have reformed and corrected all issues.",
        }, headers=auth(candidate_token))
        assert r.status_code == 200
        assert r.json()["message"] == "Appeal submitted successfully"

    def test_appeal_review_overturn(self, client, admin_token, candidate_token):
        # Create blacklist entry with appeal
        r = client.post("/api/fraud/report", json={
            "company_name": "OverturnCo",
            "description": "Should be overturned.",
        }, headers=auth(candidate_token))
        report_id = r.json()["id"]

        client.patch(f"/api/fraud/reports/{report_id}/review", json={
            "action": "approve", "reason": "Initially flagged.",
        }, headers=auth(admin_token))

        bl = client.get("/api/fraud/blacklist/admin", headers=auth(admin_token)).json()
        entry = next((e for e in bl if e["company_name"] == "OverturnCo"), None)

        client.post(f"/api/fraud/blacklist/{entry['id']}/appeal", json={
            "appeal_text": "Errors corrected.",
        }, headers=auth(candidate_token))

        r = client.patch(f"/api/fraud/blacklist/{entry['id']}/appeal/review", json={
            "action": "overturn",
            "note": "Reviewed and cleared.",
        }, headers=auth(admin_token))
        assert r.status_code == 200


# ===========================================================================
# Health check
# ===========================================================================

class TestHealth:
    def test_health_ok(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
