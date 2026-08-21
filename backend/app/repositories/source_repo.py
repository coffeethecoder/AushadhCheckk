"""Repository for Source publication entities."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.source import Source


class SourceRepository:
    """Data access layer for regulatory source documents."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, source_id: uuid.UUID) -> Source | None:
        """Retrieve source by primary key UUID."""
        stmt = select(Source).where(Source.id == source_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_by_file_hash(self, file_hash: str) -> Source | None:
        """Find source document by its SHA-256 file hash."""
        if not file_hash:
            return None
        stmt = select(Source).where(Source.file_hash == file_hash.strip())
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        authority: str,
        document_name: str,
        pdf_url: str | None = None,
        filename: str | None = None,
        file_hash: str | None = None,
        month_year: str | None = None,
        status: str = "completed",
    ) -> Source:
        """Create and persist a new Source document record."""
        source = Source(
            authority=authority.strip(),
            document_name=document_name.strip(),
            pdf_url=pdf_url.strip() if pdf_url else None,
            filename=filename.strip() if filename else None,
            file_hash=file_hash.strip() if file_hash else None,
            month_year=month_year.strip() if month_year else None,
            status=status.strip(),
        )
        self.session.add(source)
        await self.session.flush()
        return source

    async def get_or_create(
        self,
        authority: str,
        document_name: str,
        pdf_url: str | None = None,
        filename: str | None = None,
        file_hash: str | None = None,
        month_year: str | None = None,
        status: str = "completed",
    ) -> tuple[Source, bool]:
        """Get existing source by file_hash or create a new one.

        Returns:
            tuple[Source, bool]: (instance, was_created)
        """
        if file_hash:
            existing = await self.find_by_file_hash(file_hash)
            if existing:
                return existing, False

        created = await self.create(
            authority=authority,
            document_name=document_name,
            pdf_url=pdf_url,
            filename=filename,
            file_hash=file_hash,
            month_year=month_year,
            status=status,
        )
        return created, True
