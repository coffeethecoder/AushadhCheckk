"""The client address that per-IP rate limits key on.

Never X-Forwarded-For: Render appends to whatever the client sends, so its first
entry is attacker-chosen and rotating it bypassed every per-IP limit. Behind
Cloudflare (Render's edge), `CF-Connecting-IP` holds exactly one address, set by
Cloudflare. Anywhere not behind Cloudflare, set CLIENT_IP_HEADER="" so the
socket peer is used instead — otherwise the header is client-controlled there.
"""

from fastapi import Request

from app.config import settings


def client_ip(request: Request) -> str:
    """Best-effort client address for per-IP throttling."""
    if settings.CLIENT_IP_HEADER:
        value = request.headers.get(settings.CLIENT_IP_HEADER, "").strip()
        if value:
            return value
    return request.client.host if request.client else "unknown"
