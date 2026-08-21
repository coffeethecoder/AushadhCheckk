"""FastAPI application entrypoint.

Scaffold state: exposes /health only. L4 adds CORS and security-header
middleware, the routers in app/routers, rate limiting, and the global exception
handler that keeps tracebacks out of responses (CLAUDE.md §3.11).
"""

from fastapi import FastAPI

# /docs and /redoc are off by default and gated behind config in production
# (CLAUDE.md §3.11). Enable deliberately for the judging demo, then turn off.
app = FastAPI(title="AushadhCheck API", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe.

    Returns no version, config or stack detail — a health endpoint is a public
    surface (CLAUDE.md §3.11).
    """
    return {"status": "ok"}
