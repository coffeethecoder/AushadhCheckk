"""Application exceptions and their HTTP mapping (CLAUDE.md §4, §3.11).

Services raise these; a single handler registered in `main` turns them into
responses. The point is that business logic never imports `fastapi.HTTPException`
— a service that raises HTTP errors cannot be called from a CLI script, a
scheduled ingest or a test without dragging the web framework in with it.

Every response carries a stable machine-readable `code` alongside the human
`detail`, so the frontend can branch on the code rather than string-matching a
message that translators will change.

**Messages here are shown to users.** They must not leak whether a resource
exists, whether an account is registered, or anything about internal structure.
Where a detail would reveal something, the exception carries a deliberately
vague one — see `NotFoundError`.
"""

from typing import Any


class AppError(Exception):
    """Base for every error we deliberately return to a client.

    Anything NOT derived from this is a bug, and the catch-all handler in `main`
    turns it into a generic 500 with the detail logged rather than sent.
    """

    status_code: int = 500
    code: str = "internal_error"
    detail: str = "Something went wrong. Please try again."

    def __init__(
        self,
        detail: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        headers: dict[str, str] | None = None,
        clear_cookies: list[str] | None = None,
    ) -> None:
        self.detail = detail or type(self).detail
        self.code = code or type(self).code
        self.status_code = status_code or type(self).status_code
        self.headers = headers or {}
        # Cookies the handler must expire on this response.
        #
        # This exists because setting them on the injected `Response` does not
        # work on an error path: FastAPI merges that object into the *returned*
        # response, and raising means nothing is returned, so the writes are
        # silently discarded. A failed refresh was clearing cookies in code that
        # could never take effect.
        self.clear_cookies = clear_cookies or []
        super().__init__(self.detail)

    def payload(self) -> dict[str, Any]:
        """The response body. Shape is fixed across every error we return."""
        return {"detail": self.detail, "code": self.code}


class NotFoundError(AppError):
    """A resource does not exist, **or does not belong to the caller**.

    Both cases return 404 on purpose (§3.2). A 403 for someone else's row
    confirms that the row exists, which for a scan already leaks that somebody
    checked that batch. The two are indistinguishable from outside, and the
    detail is kept vague for the same reason.
    """

    status_code = 404
    code = "not_found"
    detail = "Not found."


class UnauthorizedError(AppError):
    """No valid session. The frontend treats this as the guest case, not an error."""

    status_code = 401
    code = "unauthorized"
    detail = "Not authenticated"


class ForbiddenError(AppError):
    """Authenticated, but the role does not permit this.

    403 rather than 404 here is correct and not a contradiction of
    `NotFoundError`: the route itself is not a secret, and no resource identity
    is being confirmed. Resource *existence* is what 404 protects.
    """

    status_code = 403
    code = "forbidden"
    detail = "You do not have access to this resource."


class InvalidInputError(AppError):
    """Input reached us in a shape Pydantic accepts but the domain rejects."""

    status_code = 422
    code = "invalid_input"
    detail = "That input could not be used."


class ConflictError(AppError):
    """The request cannot be applied to the current state."""

    status_code = 409
    code = "conflict"
    detail = "That could not be completed."


class RateLimitedError(AppError):
    """Budget spent for this key.

    `retry_after` becomes a Retry-After header. Without it a client cannot do
    anything smarter than guess, and guessing tends to mean retrying immediately.
    """

    status_code = 429
    code = "rate_limited"
    detail = "Too many requests. Please wait a moment."

    def __init__(
        self,
        detail: str | None = None,
        *,
        retry_after: int | None = None,
        code: str | None = None,
    ) -> None:
        headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
        super().__init__(detail, code=code, headers=headers)


class UpstreamUnavailableError(AppError):
    """A service we depend on did not answer — the ML reader, typically.

    503 rather than 500: the request was fine and retrying may work. The scan
    flow uses the distinction to offer manual entry instead of a dead end.
    """

    status_code = 503
    code = "upstream_unavailable"
    detail = "That service is unavailable right now. Please try again shortly."
