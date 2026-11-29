"""
app/main.py
-----------
FastAPI application entry point for OfferTrust.

Wires together:
  - Database initialisation + seeding on startup
  - CORS middleware (permissive for hackathon; tighten for production)
  - Static file serving for the frontend
  - All API routers
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import init_db
from app.routers import (
    auth_router,
    candidate_router,
    fraud_router,
    hr_router,
    transparency_router,
)


# ---------------------------------------------------------------------------
# Lifespan — startup / shutdown
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Application lifespan handler.
    - Initialises the SQLite database (creates tables if absent).
    - Runs the seed script if the DB is empty.
    """
    init_db()

    # Auto-seed on first run
    try:
        from seed import seed  # noqa: PLC0415

        seed()
    except Exception as exc:  # pragma: no cover
        print(f"[seed] warning: {exc}")

    yield
    # (shutdown logic goes here if needed)


# ---------------------------------------------------------------------------
# App instance
# ---------------------------------------------------------------------------

app = FastAPI(
    title="OfferTrust",
    description="Transparent and Verified Recruitment Offer Portal",
    version="1.0.0",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

ALLOWED_ORIGINS: list[str] = os.getenv(
    "ALLOWED_ORIGINS", "*"
).split(",")

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=ALLOWED_ORIGINS != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(auth_router.router)
app.include_router(candidate_router.router)
app.include_router(hr_router.router)
app.include_router(transparency_router.router)
app.include_router(fraud_router.router)

# ---------------------------------------------------------------------------
# Static files  (served from app/static/)
# ---------------------------------------------------------------------------

STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def root() -> FileResponse:
    """Serve the single-page frontend."""
    return FileResponse(str(STATIC_DIR / "index.html"))


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


@app.get("/health", tags=["health"])
def health() -> dict:
    """Liveness probe for Cloud Run."""
    return {"status": "ok", "service": "OfferTrust"}
