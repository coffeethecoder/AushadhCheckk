"""FastAPI application entrypoint for AushadhCheck."""

import logging
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db import check_db_connection
from app.routers import admin, auth, registry, scan

logger = logging.getLogger("aushadhcheck")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """FastAPI application lifecycle managing startup database verification and teardown."""
    # Startup validation
    try:
        is_connected = await check_db_connection()
        if not is_connected:
            sys.stderr.write(
                "\n[AushadhCheck WARNING] Could not establish initial connection to PostgreSQL.\n"
                "Please verify your database credentials in 'backend/.env' (see 'backend/.env.example').\n\n"
            )
    except Exception as exc:
        sys.stderr.write(
            f"\n[AushadhCheck ERROR] Database connection failed: {exc}\n"
            "Please check that PostgreSQL is running and your credentials in 'backend/.env' match your local database role.\n\n"
        )
    yield


app = FastAPI(
    title="AushadhCheck API",
    description="Deterministic drug recall verification and batch lookup layer.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None,
)

# CORS middleware for secure frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Routers
app.include_router(auth.router)
app.include_router(scan.router)
app.include_router(registry.router)
app.include_router(admin.router)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe returning operational status."""
    return {"status": "ok"}
