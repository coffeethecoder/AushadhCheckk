"""Manufacturer and drug alert-history profiles — P7 State B, zones 2 and 3.

Round 1 feedback: *"second class output which says cannot be confirmed needs
more attention as i personally many medicines may fall in that category."*

These zones are that answer. They are computed live from the registry we already
hold — no new data source — and they turn "we found nothing about this batch"
into "here is what is on record about this manufacturer and this molecule".

Invariant I2a governs everything here: counts, dates and reasons only. No score,
rating or letter grade is ever computed for a named company or drug.
"""

from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache, version_key
from app.core.normalization import normalize_drug_name, normalize_manufacturer_name
from app.repositories.alert_repo import AlertRepository
from app.repositories.source_repo import SourceRepository
from app.schemas.verification import DrugProfile, ManufacturerProfile, ProfileAlert

# The window Round2_Response.md specifies for the manufacturer zone. Stated
# explicitly in the response so a count can never be misread as all-time.
DEFAULT_PERIOD_MONTHS = 24


def _as_datetime(value: date | None) -> datetime | None:
    """Widen a date column to the ISO-8601 UTC datetime the contract uses."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    return datetime(value.year, value.month, value.day, tzinfo=UTC)


def _months_before(moment: datetime, months: int) -> datetime:
    """Step back whole months without pulling in a date library."""
    total = moment.year * 12 + (moment.month - 1) - months
    year, month = divmod(total, 12)
    # Clamp the day so 31 March minus one month is not an invalid date.
    day = min(moment.day, 28)
    return moment.replace(year=year, month=month + 1, day=day)


class ProfileService:
    """Builds the State B history zones from the published registry."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.alert_repo = AlertRepository(session)
        self.source_repo = SourceRepository(session)

    async def _version(self) -> object:
        """The registry version a cached profile belongs to.

        The last ingest timestamp. These aggregations change only on ingest, so
        stamping the key with it means a new ingest produces new keys and the
        old ones age out — there is no explicit invalidation step, and therefore
        no "forgot to invalidate" bug waiting to happen.
        """
        return await self.source_repo.latest_ingested_at()

    async def manufacturer_profile(
        self,
        raw_name: str,
        *,
        period_months: int = DEFAULT_PERIOD_MONTHS,
    ) -> ManufacturerProfile | None:
        """Zone 2. Returns None when the manufacturer cannot be identified.

        The distinction is a safety one, not a cosmetic one:

        - **known maker, zero alerts** -> a profile with `alert_count: 0`. That
          is a real and useful signal, and the UI states it explicitly.
        - **maker not in the registry** -> None, so the UI says "we could not
          identify the manufacturer".

        Collapsing the second case into the first would print "No NSQ alerts on
        record for this manufacturer" whenever a name simply failed to match —
        a clean bill of health issued because of a string mismatch. For a
        manufacturer that actually has alerts on record, that is exactly the
        false reassurance Invariant I2 exists to prevent.
        """
        normalised = normalize_manufacturer_name(raw_name or "")
        if not normalised:
            return None

        key = version_key("mfgprofile", await self._version(), normalised, period_months)
        cached = await cache.get_json(key)
        if cached is not None:
            # `covered_to` is "now" at compute time, so a cached profile states
            # the window it was actually computed for rather than pretending to
            # be current to the second. The underlying counts cannot have moved
            # without an ingest, which would have changed the key.
            return ManufacturerProfile.model_validate(cached)

        # Never report "no alerts" for a maker we cannot place in the registry.
        if not await self.alert_repo.manufacturer_is_known(normalised):
            return None

        covered_to = datetime.now(UTC)
        covered_from = _months_before(covered_to, period_months)

        count, drugs, alerts = await self.alert_repo.manufacturer_history(
            normalised, since=covered_from.date()
        )

        profile = ManufacturerProfile(
            canonical_name=normalised,
            alert_count=count,
            period_months=period_months,
            drugs_affected=drugs,
            alerts=[
                ProfileAlert(
                    batch_id=a.id,
                    date=_as_datetime(a.alert_date) or covered_to,
                    drug=a.drug_name_reported,
                    reason=a.nsq_reason,
                )
                for a in alerts
            ],
            covered_from=covered_from,
            covered_to=covered_to,
        )
        await cache.set_json(key, profile.model_dump(mode="json"))
        return profile

    async def drug_profile(self, raw_name: str) -> DrugProfile | None:
        """Zone 3. Returns None when the medicine cannot be identified.

        Same rule as Zone 2: an unrecognised medicine is not a medicine with a
        clean history, and must not be rendered as one.
        """
        normalised = normalize_drug_name(raw_name or "")
        if not normalised:
            return None

        key = version_key("drugprofile", await self._version(), normalised)
        cached = await cache.get_json(key)
        if cached is not None:
            return DrugProfile.model_validate(cached)

        if not await self.alert_repo.drug_is_known(normalised):
            return None

        count, manufacturers, earliest, distribution = await self.alert_repo.drug_history(
            normalised
        )

        # `max` over the distribution rather than a separate query — the counts
        # are already ordered, so the first key is the most common reason.
        most_common = next(iter(distribution), None)

        profile = DrugProfile(
            canonical_name=normalised,
            alert_count=count,
            manufacturer_count=manufacturers,
            most_common_reason=most_common,
            reason_distribution=distribution,
            since=_as_datetime(earliest) or datetime.now(UTC),
        )
        await cache.set_json(key, profile.model_dump(mode="json"))
        return profile
