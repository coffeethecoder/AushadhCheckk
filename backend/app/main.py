"""FastAPI application entrypoint for AushadhCheck."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import scan

app = FastAPI(
    title="AushadhCheck API",
    description="Deterministic drug recall verification and batch lookup layer.",
    version="1.0.0",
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
app.include_router(scan.router)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe returning operational status."""
    return {"status": "ok"}
