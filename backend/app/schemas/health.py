"""Schemas for the liveness and readiness probes (CLAUDE.md §3.11).

Deliberately minimal. A health endpoint is unauthenticated and is one of the
first things an attacker reads, so it reports component reachability and nothing
else — no version, no hostname, no connection string, no error detail.
"""

from typing import Literal

from app.schemas.verification import CamelModel

ComponentStatus = Literal["up", "down", "disabled"]


class ComponentHealth(CamelModel):
    """One dependency's state.

    `required` says whether this component gates readiness, so an operator
    reading the payload can tell at a glance why an instance is or is not in
    rotation without knowing the routing rules by heart.
    """

    status: ComponentStatus
    required: bool = False


class ReadinessOut(CamelModel):
    """Whether this instance can serve traffic, and what each dependency is doing."""

    ready: bool
    database: ComponentHealth
    ml_service: ComponentHealth
    cache: ComponentHealth
