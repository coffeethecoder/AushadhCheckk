"""Verdict sweep — exercise the verification path across many real batches.

Round 1 feedback: *"good but some more test cases should be tried."* This is that,
made reproducible: it samples real batches out of the registry, runs them through
the live HTTP API exactly as the app does, and reports what came back.

It checks four things a demo needs to be able to claim:

  1. Known recalled batches return `recalled`, with the matched record attached.
  2. Normalisation holds — the same batch typed in lower case, with stray spaces
     or padding, reaches the same verdict.
  3. Unseen batches return `no_alert_on_record`, never a "safe" state (I2).
  4. Unusable input returns `not_in_registry`, distinct from "we searched".

Latency is recorded per call so the <2s claim can be quoted from measurement
rather than assertion.

Usage:
    python scripts/verdict_sweep.py                      # against localhost:8000
    python scripts/verdict_sweep.py --samples 40
    python scripts/verdict_sweep.py --base-url http://staging:8000
"""

import argparse
import asyncio
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import httpx
from sqlalchemy import func, select

from app.db import AsyncSessionLocal
from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.manufacturer import Manufacturer
from app.models.medicine import Medicine

RECALLED = "recalled"
NO_ALERT = "no_alert_on_record"
NOT_IN_REGISTRY = "not_in_registry"


@dataclass
class Case:
    """One executed test case."""

    group: str
    label: str
    expected: str
    got: str
    latency_ms: float
    note: str = ""

    @property
    def ok(self) -> bool:
        return self.expected == self.got


async def sample_recalled(limit: int) -> list[dict[str, Any]]:
    """Pull real batches that carry a published alert, newest first."""
    async with AsyncSessionLocal() as session:
        stmt = (
            select(
                Batch.batch_number,
                Medicine.brand_name,
                Manufacturer.name,
                CDSCOAlert.alert_date,
            )
            .join(CDSCOAlert, CDSCOAlert.batch_id == Batch.id)
            .join(Medicine, Batch.medicine_id == Medicine.id)
            .join(Manufacturer, Batch.manufacturer_id == Manufacturer.id)
            # Skip pathological batch strings so normalisation cases stay meaningful.
            .where(func.length(Batch.batch_number).between(4, 20))
            .order_by(CDSCOAlert.alert_date.desc())
            .limit(limit)
        )
        rows = (await session.execute(stmt)).all()
    return [{"batch": b, "drug": d, "manufacturer": m, "date": str(dt)} for b, d, m, dt in rows]


async def call(client: httpx.AsyncClient, payload: dict[str, Any], path: str) -> tuple[dict, float]:
    """POST one verification and time the round trip."""
    started = time.perf_counter()
    response = await client.post(path, json=payload, timeout=30.0)
    elapsed = (time.perf_counter() - started) * 1000
    response.raise_for_status()
    return response.json(), elapsed


async def run(base_url: str, samples: int) -> list[Case]:
    """Execute every group and return the flat list of cases."""
    recalled = await sample_recalled(samples)
    if not recalled:
        raise SystemExit("No alerts in the registry — run scripts/seed_cdsco.py --commit first.")

    cases: list[Case] = []
    async with httpx.AsyncClient(base_url=base_url) as client:
        # 1. Known recalled batches.
        for row in recalled:
            body, ms = await call(client, {"batchNumber": row["batch"]}, "/scan/manual")
            matched = body.get("matchedRecord")
            cases.append(
                Case(
                    "recalled",
                    row["batch"],
                    RECALLED,
                    body["verdict"],
                    ms,
                    "record attached" if matched else "NO matchedRecord",
                )
            )

        # 2. Normalisation — same batch, messier typing.
        for row in recalled[: min(8, len(recalled))]:
            batch = row["batch"]
            for label, typed in (
                ("lowercase", batch.lower()),
                ("padded", f"  {batch}  "),
                ("inner spaces", " ".join(batch)),
            ):
                body, ms = await call(client, {"batchNumber": typed}, "/scan/manual")
                cases.append(
                    Case("normalisation", f"{batch} ({label})", RECALLED, body["verdict"], ms)
                )

        # 3. Unseen batches — the common case the judge asked about.
        for i in range(min(10, samples)):
            fake = f"SWEEP-UNSEEN-{i:04d}"
            body, ms = await call(client, {"batchNumber": fake}, "/scan/manual")
            cov = body.get("coverage")
            cases.append(
                Case(
                    "unseen",
                    fake,
                    NO_ALERT,
                    body["verdict"],
                    ms,
                    f"checked {cov['totalBatchRecords']:,} records" if cov else "NO coverage",
                )
            )

        # 4. State B enrichment — zones 2 and 3 populated from a real maker/drug.
        for row in recalled[: min(5, len(recalled))]:
            body, ms = await call(
                client,
                {
                    "batchNumber": f"SWEEP-ENRICH-{row['batch']}",
                    "drugName": row["drug"],
                    "manufacturer": row["manufacturer"],
                },
                "/scan/verify",
            )
            mp, dp = body.get("manufacturerProfile"), body.get("drugProfile")
            zones = f"zone2={'y' if mp else 'n'} zone3={'y' if dp else 'n'}"
            if dp:
                zones += f" ({dp['alertCount']} alerts / {dp['manufacturerCount']} makers)"
            cases.append(
                Case("state B enrichment", row["drug"][:32], NO_ALERT, body["verdict"], ms, zones)
            )

        # 5. Unusable input — a search was not possible.
        for label, value in (
            ("empty", ""),
            ("spaces only", "   "),
            ("punctuation only", "---"),
        ):
            body, ms = await call(client, {"batchNumber": value}, "/scan/manual")
            cases.append(Case("unusable input", label, NOT_IN_REGISTRY, body["verdict"], ms))

    return cases


def report(cases: list[Case]) -> int:
    """Print the results table and summary. Returns a process exit code."""
    width = 78
    print("\n" + "=" * width)
    print("VERDICT SWEEP")
    print("=" * width)

    for group in dict.fromkeys(c.group for c in cases):
        rows = [c for c in cases if c.group == group]
        passed = sum(c.ok for c in rows)
        print(f"\n{group.upper()}  ({passed}/{len(rows)} as expected)")
        print("-" * width)
        for c in rows:
            mark = "ok  " if c.ok else "FAIL"
            got = c.got if c.ok else f"{c.got} (expected {c.expected})"
            print(f"  {mark} {c.label[:34]:34} {got:22} {c.latency_ms:6.1f}ms  {c.note}")

    latencies = sorted(c.latency_ms for c in cases)
    passed = sum(c.ok for c in cases)
    p95 = latencies[int(len(latencies) * 0.95) - 1] if latencies else 0.0

    print("\n" + "=" * width)
    print("SUMMARY")
    print("=" * width)
    print(f"  cases run         {len(cases)}")
    print(f"  as expected       {passed}  ({passed / len(cases) * 100:.1f}%)")
    print(f"  median latency    {statistics.median(latencies):.1f} ms")
    print(f"  p95 latency       {p95:.1f} ms")
    print(f"  slowest           {latencies[-1]:.1f} ms")
    print(f"  under the 2s target: {'yes' if latencies[-1] < 2000 else 'NO'}")
    print("=" * width + "\n")

    failures = [c for c in cases if not c.ok]
    if failures:
        print(f"{len(failures)} case(s) did not match expectation:\n")
        for c in failures:
            print(f"  {c.group}: {c.label} -> {c.got} (expected {c.expected})")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verdict sweep across real registry batches")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--samples", type=int, default=20, help="recalled batches to sample")
    args = parser.parse_args()

    try:
        cases = asyncio.run(run(args.base_url, args.samples))
    except httpx.ConnectError:
        raise SystemExit(f"Could not reach {args.base_url} — is the backend running?") from None
    return report(cases)


if __name__ == "__main__":
    sys.exit(main())
