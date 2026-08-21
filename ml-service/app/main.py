"""ML service entrypoint.

Scaffold state: exposes /health only. The real surface is
/ml/preprocess, /ml/ocr, /ml/reconcile, /ml/anomalies and /ml/pipeline.

This service assists extraction and matching only. No output from it may reach
a verdict field (Invariant I1), and anomaly endpoints return observations with
confidence scores, never a counterfeit determination (Invariant I5).
"""

from fastapi import FastAPI

app = FastAPI(title="AushadhCheck ML", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe. Model readiness is reported separately once models load."""
    return {"status": "ok"}
