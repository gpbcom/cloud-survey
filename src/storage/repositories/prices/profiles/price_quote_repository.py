from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import List, Optional, Sequence

# Third Party Imports.
from sqlalchemy import delete

# First Party Imports.
from models.cloud.prices.profiles.price_quote import PriceQuote
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.table_repository_base import TableRepository
from storage.repositories.prices.profiles.internals.quotes.price_quote_key import PriceQuoteKey
from storage.repositories.prices.profiles.internals.quotes.profile_filter import ProfileFilter
from storage.tables.prices.price_quote_row import PriceQuoteRow


class PriceQuoteRepository(TableRepository[PriceQuote, str, str, str, str]):
    """Create, read, update, delete and list the cached monthly costs of the usage profiles.

    Notes:
        A quote is a cache: a price crawl or an edit of a price or a profile clears the quotes it may change, and
        the explorer computes them again when they are shown.
    """

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database, PriceQuoteRow.__tablename__, PriceQuote, "price quote", logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, profile: str, provider: str, region: str, options: str) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            profile (str): The usage profile.
            provider (str): The provider.
            region (str): The region.
            options (str): The options of the costing.

        Returns:
            RowKey: The value of every primary key column.
        """
        return PriceQuoteKey(profile=profile, provider=provider, region=region, options=options)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(
        self, profiles: Optional[Sequence[str]] = None, offset: int = 0, limit: Optional[int] = None
    ) -> List[PriceQuote]:
        """List the quotes.

        Args:
            profiles (Optional[Sequence[str]]): Only these profiles, every one when `None` or empty.
            offset (int): The rows skipped.
            limit (Optional[int]): The most rows returned, every one when `None`.

        Returns:
            List[PriceQuote]: The quotes.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Listing the price quotes from %d.", offset)
        listed = await self.rows.list(ProfileFilter(profile=list(profiles or [])), offset=offset, limit=limit)
        self.logger.debug("%d price quotes listed.", len(listed))
        return listed

    async def clear(self, profile: Optional[str] = None) -> int:
        """Remove the cached quotes of a profile, or every one (after a price crawl or a price edit).

        Args:
            profile (Optional[str]): The profile, every one when `None`.

        Returns:
            int: The quotes removed.

        Raises:
            StorageWriteError: If they cannot be removed.
        """
        statement = delete(self.table)
        if profile is not None:
            statement = statement.where(self.table.c.profile == profile)
        removed = await self._write(statement, "price quotes", "The price quotes cannot be cleared")
        self.logger.info("%d price quotes cleared.", removed)
        return removed
