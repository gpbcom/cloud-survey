from __future__ import annotations

# Standard Library Imports.
import time
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from pydantic import JsonValue
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from storage.engine.database import Database
from storage.exception import StorageReadError, StorageWriteError
from storage.repositories.internals.keys.provider_parameters import ProviderParameters
from storage.repositories.pricing.internals.comparison.compare_key_parameters import CompareKeyParameters
from storage.repositories.pricing.internals.comparison.live_uncompared_parameters import LiveUncomparedParameters
from storage.repositories.pricing.internals.comparison.uncompared_parameters import UncomparedParameters

type UncomparedPrice = Tuple[int, str, str, str, str, Optional[str], Optional[str], Dict[str, JsonValue]]
type LiveUncomparedPrice = Tuple[int, str, str, str, str, Optional[str], Optional[str], Dict[str, JsonValue], str]


class PriceComparisonQueries:
    """Read the page prices without comparison key, and write their keys.

    Attributes:
        PAGE_KINDS (ClassVar[str]): The source kinds of the prices read from a page, the only ones whose key is stored
            (the partial index `ix_service_prices_uncompared` holds those still without one).
        PROVIDERS (ClassVar[str]): The providers with page prices without key.
        UNCOMPARED (ClassVar[str]): A batch of the page prices of `:provider` without key, after the row `:after`.
        WRITE (ClassVar[str]): The statement writing the keys `:keys` of the rows `:ids`.
        ARCHIVED (ClassVar[str]): The providers with archived page prices naming an item.
        LIVE_UNCOMPARED (ClassVar[str]): A batch of the current API prices of `:provider` without key, after the key
            `:after` (in the order of `ux_service_prices_current`).
        RESET (ClassVar[str]): The statement erasing the keys of the page prices of `:provider`, to read them again.
        RESET_LIVE (ClassVar[str]): The statement erasing the keys of the current API prices of `:provider`.
        ANALYZE (ClassVar[str]): The statement refreshing the planner statistics of the prices.
        database (Database): The open database.
        logger (Logger): The queries logger.

    Notes:
        - A page price whose texts name no item gets an empty key, so that it is read once: it leaves the partial
          index of the prices to read.
        - The current API prices get a stored key only at the providers with archived page prices (`ARCHIVED`), to
          find the items with an archived history: elsewhere theirs is read from the sampled prices when drawn.
        - After many keys or rows written, the planner statistics are stale until autovacuum reads the table again:
          the partial indexes on `compare_key` look empty and the Prices view queries take the wrong plan for
          minutes (`analyze`).
        - Every statement is a class attribute: the methods only bind their parameters.
    """

    PAGE_KINDS: ClassVar[str] = "('page', 'wayback', 'commoncrawl', 'docs', 'document')"
    PROVIDERS: ClassVar[str] = (
        "SELECT DISTINCT provider FROM service_prices WHERE compare_key IS NULL AND source_kind IN "
        + PAGE_KINDS
        + " ORDER BY provider"
    )
    UNCOMPARED: ClassVar[str] = (
        "SELECT id, source_kind, unit, model, term, instance_type, os, attributes FROM service_prices "
        "WHERE provider = :provider AND compare_key IS NULL AND source_kind IN " + PAGE_KINDS + " AND id > :after "
        "ORDER BY id LIMIT :limit"
    )
    WRITE: ClassVar[str] = (
        "UPDATE service_prices AS sp SET compare_key = k.key FROM unnest(CAST(:ids AS bigint[]), "
        "CAST(:keys AS text[])) AS k(id, key) WHERE sp.id = k.id"
    )
    ARCHIVED: ClassVar[str] = (
        "SELECT DISTINCT provider FROM service_prices WHERE compare_key <> '' AND source_kind IN ('wayback', "
        "'commoncrawl') ORDER BY provider"
    )
    LIVE_UNCOMPARED: ClassVar[str] = (
        "SELECT id, source_kind, unit, model, term, instance_type, os, attributes, sku_key FROM service_prices "
        "WHERE provider = :provider AND valid_to IS NULL AND sku_key > :after AND compare_key IS NULL "
        "AND source_kind NOT IN " + PAGE_KINDS + " ORDER BY sku_key LIMIT :limit"
    )
    RESET_LIVE: ClassVar[str] = (
        "UPDATE service_prices SET compare_key = NULL WHERE provider = :provider AND valid_to IS NULL "
        "AND compare_key IS NOT NULL AND source_kind NOT IN " + PAGE_KINDS
    )
    RESET: ClassVar[str] = (
        "UPDATE service_prices SET compare_key = NULL WHERE provider = :provider AND compare_key IS NOT NULL "
        "AND source_kind IN " + PAGE_KINDS
    )
    ANALYZE: ClassVar[str] = "ANALYZE service_prices"

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the queries.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The queries logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database

    ############################
    # Publicly Exposed Methods #
    ############################

    async def providers(self) -> List[str]:
        """List the providers with page prices without comparison key.

        Returns:
            List[str]: The providers, by name.

        Raises:
            StorageReadError: If they cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(text(self.PROVIDERS))).all()
        except SQLAlchemyError as e:
            self.logger.error("The providers with prices to compare cannot be read: %s", e)
            raise StorageReadError("service prices", str(e)) from e
        providers = [str(row[0]) for row in rows]
        self.logger.debug("%d providers with page prices to compare.", len(providers))
        return providers

    async def uncompared(self, provider: str, after: int, limit: int) -> List[UncomparedPrice]:
        """Read a batch of the page prices of a provider without comparison key.

        Args:
            provider (str): The provider.
            after (int): The last row read, the batch starting after it.
            limit (int): The most rows read.

        Returns:
            List[UncomparedPrice]: Each row's id, source kind, unit, model, term, instance type, operating system and
                attributes, by id.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = UncomparedParameters(provider=provider, after=after, limit=limit)
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(text(self.UNCOMPARED), parameters)).all()
        except SQLAlchemyError as e:
            self.logger.error("The %s prices to compare cannot be read: %s", provider, e)
            raise StorageReadError("service prices", str(e)) from e
        self.logger.debug("%d %s prices to compare read after %d.", len(rows), provider, after)
        return [
            (
                int(row[0]),
                str(row[1]),
                str(row[2]),
                str(row[3]),
                str(row[4]),
                None if row[5] is None else str(row[5]),
                None if row[6] is None else str(row[6]),
                row[7] if isinstance(row[7], dict) else {},
            )
            for row in rows
        ]

    async def archived(self) -> List[str]:
        """List the providers with archived page prices naming an item.

        Returns:
            List[str]: The providers, by name.

        Raises:
            StorageReadError: If they cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(text(self.ARCHIVED))).all()
        except SQLAlchemyError as e:
            self.logger.error("The providers with archived prices cannot be read: %s", e)
            raise StorageReadError("service prices", str(e)) from e
        providers = [str(row[0]) for row in rows]
        self.logger.debug("%d providers with archived page prices.", len(providers))
        return providers

    async def live_uncompared(self, provider: str, after: str, limit: int) -> List[LiveUncomparedPrice]:
        """Read a batch of the current API prices of a provider without comparison key.

        Args:
            provider (str): The provider.
            after (str): The last key read, the batch starting after it.
            limit (int): The most rows read.

        Returns:
            List[LiveUncomparedPrice]: Each row's id, source kind, unit, model, term, instance type, operating system,
                attributes and key, by key.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = LiveUncomparedParameters(provider=provider, after=after, limit=limit)
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(text(self.LIVE_UNCOMPARED), parameters)).all()
        except SQLAlchemyError as e:
            self.logger.error("The %s API prices to compare cannot be read: %s", provider, e)
            raise StorageReadError("service prices", str(e)) from e
        self.logger.debug("%d %s API prices to compare read after %r.", len(rows), provider, after)
        return [
            (
                int(row[0]),
                str(row[1]),
                str(row[2]),
                str(row[3]),
                str(row[4]),
                None if row[5] is None else str(row[5]),
                None if row[6] is None else str(row[6]),
                row[7] if isinstance(row[7], dict) else {},
                str(row[8]),
            )
            for row in rows
        ]

    async def write(self, ids: Sequence[int], keys: Sequence[str]) -> int:
        """Write the comparison keys of some prices.

        Args:
            ids (Sequence[int]): The rows.
            keys (Sequence[str]): The key of each row, empty when no item is named.

        Returns:
            int: The rows written.

        Raises:
            StorageWriteError: If they cannot be written.
        """
        if not ids:
            self.logger.debug("No comparison key to write.")
            return 0
        parameters = CompareKeyParameters(ids=list(ids), keys=list(keys))
        try:
            async with self.database.connect() as connection, connection.begin():
                written = (await connection.execute(text(self.WRITE), parameters)).rowcount
        except SQLAlchemyError as e:
            self.logger.error("The comparison keys of %d prices cannot be written: %s", len(ids), e)
            raise StorageWriteError("service prices", str(e)) from e
        self.logger.debug("%d comparison keys written.", written)
        return written

    async def reset(self, provider: str) -> int:
        """Erase the comparison keys of the page and current API prices of a provider, to read them again.

        Args:
            provider (str): The provider.

        Returns:
            int: The rows erased.

        Raises:
            StorageWriteError: If they cannot be erased.
        """
        try:
            async with self.database.connect() as connection, connection.begin():
                parameters = ProviderParameters(provider=provider)
                erased = (await connection.execute(text(self.RESET), parameters)).rowcount
                erased += (await connection.execute(text(self.RESET_LIVE), parameters)).rowcount
        except SQLAlchemyError as e:
            self.logger.error("The comparison keys of %s cannot be erased: %s", provider, e)
            raise StorageWriteError("service prices", str(e)) from e
        if erased:
            self.logger.warning("%d comparison keys of %s erased, to be read again.", erased, provider)
        self.logger.info("Comparison keys of %s reset.", provider)
        return erased

    async def analyze(self) -> None:
        """Refresh the planner statistics of the prices, once many were written.

        Raises:
            StorageWriteError: If they cannot be refreshed.
        """
        self.logger.info("Refreshing the planner statistics of the prices.")
        started = time.monotonic()
        try:
            async with self.database.connect() as connection, connection.begin():
                await connection.execute(text(self.ANALYZE))
        except SQLAlchemyError as e:
            self.logger.error("The statistics of the prices cannot be refreshed: %s", e)
            raise StorageWriteError("service prices", str(e)) from e
        self.logger.info("Statistics of the prices refreshed in %.1f s.", time.monotonic() - started)
