from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, Dict, List, Optional, Sequence

# Third Party Imports.
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.cloud.prices.stored.price_source import PriceSource
from storage.engine.database import Database
from storage.exception import StorageWriteError
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.table_repository_base import TableRepository
from storage.repositories.prices.internals.sources.price_source_filter import PriceSourceFilter
from storage.repositories.prices.sources.internals.sources.price_source_key import PriceSourceKey
from storage.repositories.prices.sources.internals.sources.price_source_update import PriceSourceUpdate
from storage.repositories.prices.sources.internals.sources.price_source_values import PriceSourceValues
from storage.tables.prices.price_source_row import PriceSourceRow


class PriceSourceRepository(TableRepository[PriceSource, str, str]):
    """Create, read, update, delete and list the price sources as last read (the incremental price crawls).

    Attributes:
        BATCH (ClassVar[int]): The sources written by one statement (a statement takes at most 32,767
            parameters, about 8 per source).
    """

    BATCH: ClassVar[int] = 2000

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database, PriceSourceRow.__tablename__, PriceSource, "price source", logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, provider: str, source_key: str) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            provider (str): The provider.
            source_key (str): The source.

        Returns:
            RowKey: The value of every primary key column.
        """
        return PriceSourceKey(provider=provider, source_key=source_key)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(
        self, providers: Optional[Sequence[str]] = None, offset: int = 0, limit: Optional[int] = None
    ) -> List[PriceSource]:
        """List the price sources.

        Args:
            providers (Optional[Sequence[str]]): Only these providers, every one when `None` or empty.
            offset (int): The rows skipped.
            limit (Optional[int]): The most rows returned, every one when `None`.

        Returns:
            List[PriceSource]: The sources.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Listing the price sources from %d.", offset)
        listed = await self.rows.list(PriceSourceFilter(provider=list(providers or [])), offset=offset, limit=limit)
        self.logger.debug("%d price sources listed.", len(listed))
        return listed

    async def versions(self, provider: str) -> Dict[str, PriceSource]:
        """Read the sources of a provider as last read, to skip those unchanged.

        Args:
            provider (str): The provider.

        Returns:
            Dict[str, PriceSource]: Each source, by its key.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Reading the price sources of %s as last read.", provider)
        versions = {source.source_key: source for source in await self.list([provider])}
        self.logger.debug("%d price sources of %s known.", len(versions), provider)
        return versions

    async def upsert(self, sources: Sequence[PriceSource]) -> int:
        """Write the sources a crawl read, replacing their former state, by batches in one transaction.

        Args:
            sources (Sequence[PriceSource]): The sources.

        Returns:
            int: The sources written.

        Raises:
            StorageWriteError: If they cannot be written.
        """
        if not sources:
            return 0
        rows = [
            PriceSourceValues(
                provider=source.provider.value,
                source_key=source.source_key,
                version=source.version,
                etag=source.etag,
                last_modified=source.last_modified,
                rows=source.rows,
                status=source.status.value,
            )
            for source in sources
        ]
        try:
            async with self.database.connect() as connection, connection.begin():
                for first in range(0, len(rows), self.BATCH):
                    statement = insert(self.table).values(rows[first : first + self.BATCH])
                    statement = statement.on_conflict_do_update(
                        index_elements=[self.table.c.provider, self.table.c.source_key],
                        set_=PriceSourceUpdate(
                            version=statement.excluded.version,
                            etag=statement.excluded.etag,
                            last_modified=statement.excluded.last_modified,
                            rows=statement.excluded.rows,
                            status=statement.excluded.status,
                            fetched_at=func.now(),
                        ),
                    )
                    await connection.execute(statement)
        except SQLAlchemyError as e:
            self.logger.error("%d price sources cannot be written: %s", len(rows), e)
            raise StorageWriteError("price sources", str(e)) from e
        self.logger.info("%d price sources written.", len(rows))
        return len(rows)
