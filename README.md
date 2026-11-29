# OfferTrust 🛡️

> **Transparent and Verified Recruitment Offer Portal**  
> Built for Hack2Skill Hackathon · Deployable on Google Cloud Run

---

## Overview

OfferTrust tackles **offer fraud, ghosting, and compensation opacity** in recruitment by providing:

| Feature | Description |
|---|---|
| **Verified Offer Letters** | Candidates upload offers; HR verifies via SHA-256 document hashing |
| **Official HR Issuance** | HR issues tamper-proof offers with unique IDs auto-generated |
| **Duplicate Detection** | Auto-flags matching candidate+company+role or identical file hashes |
| **Consent-Gated CTC** | HR sees compensation **only** when the candidate explicitly opts in |
| **Transparency Dashboard** | Anonymised CTC benchmarks by company & role — zero PII |
| **Fraud Reporting & Blacklist** | Community reports → Admin review → Public blacklist with appeals |
| **Immutable Audit Trail** | Every status change is permanently logged |

---

## Architecture

```
offertrust/
├── app/
│   ├── main.py              # FastAPI app, CORS, lifespan, static serving
│   ├── database.py          # SQLAlchemy engine + session + get_db()
│   ├── models.py            # ORM models: users, offers, audit_logs, fraud_reports, blacklist
│   ├── auth.py              # bcrypt hashing, JWT, role guards
│   ├── routers/
│   │   ├── auth_router.py        # /api/auth/*
│   │   ├── candidate_router.py   # /api/candidate/*
│   │   ├── hr_router.py          # /api/hr/*
│   │   ├── transparency_router.py# /api/transparency/*
│   │   └── fraud_router.py       # /api/fraud/*
│   └── static/
│       ├── index.html       # Single-page frontend (Tailwind CDN)
│       └── app.js           # Vanilla JS SPA
├── tests/
│   └── test_app.py          # 30+ pytest cases
├── seed.py                  # Pre-populates demo data
├── Dockerfile               # Cloud Run ready
├── requirements.txt
└── README.md
```

**Tech Stack:** Python 3.11 · FastAPI · SQLite + SQLAlchemy 2 · Passlib bcrypt · python-jose JWT · TailwindCSS (CDN) · Vanilla JS

---

## Demo Credentials

| Role | Email | Password |
|---|---|---|
| 👤 **Candidate** | `candidate@demo.com` | `Demo@1234` |
| 🏢 **HR** | `hr@demo.com` | `Demo@1234` |
| 🔑 **Admin** | `admin@demo.com` | `Demo@1234` |

> Use the **Quick Demo Login** buttons on the UI — no typing needed!

---

## Local Development

### Prerequisites

- Python 3.11+
- pip

### 1. Clone & Install

```bash
git clone https://github.com/YOUR_USERNAME/offertrust.git
cd offertrust
pip install -r requirements.txt
```

### 2. Set Environment Variables (optional)

```bash
# Windows
set SECRET_KEY=your-super-secret-key-here

# Linux/Mac
export SECRET_KEY=your-super-secret-key-here
```

### 3. Run the App

```bash
uvicorn app.main:app --reload --port 8080
```

The app auto-seeds demo data on first launch.  
Open **http://localhost:8080** in your browser.

### 4. Run Tests

```bash
pytest tests/ -v
```

Expected output: **30+ tests passing** ✅

---

## API Reference

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | `/api/auth/register` | — | Register new user |
| POST | `/api/auth/login` | — | Login (returns JWT) |
| GET | `/api/auth/me` | ✅ | Get current user profile |
| POST | `/api/candidate/offers/upload` | Candidate | Upload offer letter |
| GET | `/api/candidate/offers` | Candidate | List own offers |
| PATCH | `/api/candidate/offers/{id}/status` | Candidate | Update offer status |
| PATCH | `/api/candidate/offers/{id}/consent` | Candidate | Toggle CTC consent |
| POST | `/api/hr/offers/issue` | HR | Issue official offer |
| GET | `/api/hr/offers/pending` | HR/Admin | Pending verification queue |
| PATCH | `/api/hr/offers/{id}/verify` | HR/Admin | Verify or reject offer |
| GET | `/api/hr/candidate/{email}/offers` | HR/Admin | Check candidate's offers |
| GET | `/api/transparency/dashboard` | ✅ | Anonymised CTC stats |
| GET | `/api/transparency/audit/{uid}` | ✅ | Offer audit trail |
| GET | `/api/transparency/blacklist` | ✅ | Public blacklist |
| POST | `/api/fraud/report` | ✅ | Submit fraud report |
| GET | `/api/fraud/reports` | Admin | All fraud reports |
| PATCH | `/api/fraud/reports/{id}/review` | Admin | Approve/reject report |
| POST | `/api/fraud/blacklist/{id}/appeal` | ✅ | Submit blacklist appeal |
| GET | `/api/fraud/blacklist/admin` | Admin | Full blacklist (with appeals) |
| PATCH | `/api/fraud/blacklist/{id}/appeal/review` | Admin | Rule on appeal |

Interactive Swagger docs: **http://localhost:8080/docs**

---

## Docker

### Build & Run Locally

```bash
docker build -t offertrust .
docker run -p 8080:8080 -e SECRET_KEY=mysecret offertrust
```

---

## Google Cloud Run Deployment

### Prerequisites

- [gcloud CLI](https://cloud.google.com/sdk/docs/install) installed & authenticated
- A GCP project with Cloud Run API enabled

### Deploy

```bash
# 1. Set your project
gcloud config set project YOUR_PROJECT_ID

# 2. Build and push to Artifact Registry (or Container Registry)
gcloud builds submit --tag gcr.io/YOUR_PROJECT_ID/offertrust

# 3. Deploy to Cloud Run
gcloud run deploy offertrust \
  --image gcr.io/YOUR_PROJECT_ID/offertrust \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --port 8080 \
  --set-env-vars SECRET_KEY=your-secret-key-here
```

> **Note:** For production, replace SQLite with Cloud SQL (PostgreSQL) and store uploads in Cloud Storage.

---

## Security Design

- ✅ **No hardcoded secrets** — all loaded from `os.getenv()`
- ✅ **Parameterized queries** — SQLAlchemy ORM prevents SQL injection
- ✅ **bcrypt password hashing** — no plaintext passwords ever stored
- ✅ **JWT authentication** — stateless, expiry-aware
- ✅ **RBAC guards** — per-endpoint role enforcement
- ✅ **File validation** — MIME type + size enforced before saving
- ✅ **SHA-256 document hashing** — enables tamper & duplicate detection
- ✅ **Immutable audit log** — append-only, never updated/deleted
- ✅ **Consent enforcement** — CTC data hidden unless candidate opts in

---

## Accessibility

- Semantic HTML5 (`<main>`, `<nav>`, `<section>`, `<article>`)
- All inputs have explicit `<label for="...">` bindings
- All buttons have `aria-label` attributes
- Keyboard-navigable forms with visible focus rings
- ARIA live regions for dynamic status messages (`role="alert"`, `aria-live`)
- Skip-to-content link for screen readers
- High-contrast color palette (WCAG AA)

---

## License

MIT © 2024 OfferTrust Team
