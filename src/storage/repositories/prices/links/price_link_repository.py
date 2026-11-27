from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.cloud.prices.stored.price_link import PriceLink
from storage.engine.database import Database
from storage.exception import StorageWriteError
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.table_repository_base import TableRepository
from storage.repositories.internals.keys.id_key import IdKey
from storage.repositories.prices.links.internals.links.price_link_filter import PriceLinkFilter
from storage.repositories.prices.links.internals.links.price_link_values import PriceLinkValues
from storage.repositories.prices.links.internals.links.product_id_update import ProductIdUpdate
from storage.tables.prices.links.price_link_row import PriceLinkRow

type ServiceLink = Tuple[str, str, str, int]


class PriceLinkRepository(TableRepository[PriceLink, int]):
    """Create, read, update, delete and list the price links: the catalogue product of each priced service.

    Attributes:
        BATCH (ClassVar[int]): The links written by one statement (a statement takes at most 32,767 parameters,
            5 per link).
        PRICE_KEY (ClassVar[str]): The SQL condition joining a price `sp` to the link `pl` of its service: same
            provider, service, source and product detail, current, and without a product of its own.
        LINKED (ClassVar[str]): The SQL of the current prices of the products `:ids`, each with its `product`:
            those linked by their row, then those linked by their service.
        LINKED_FILTER (ClassVar[str]): The SQL condition on `service_prices` keeping the prices of the products
            `:products` (by their row, or by their service).

    Notes:
        A price belongs to the product of its row when it has one (`service_prices.product_id`: a curated row link,
        or a price a person wrote for a product), else to the product its service, source and detail are linked
        to here. Relinking a provider rewrites its links (thousands of rows at most), never its prices.
    """

    BATCH: ClassVar[int] = 5000
    PRICE_KEY: ClassVar[str] = (
        "sp.provider = pl.provider AND sp.service = pl.service AND sp.source_url = pl.source_url "
        "AND coalesce(sp.attributes ->> 'productName', '') = pl.detail AND sp.valid_to IS NULL "
        "AND sp.product_id IS NULL"
    )
    LINKED: ClassVar[str] = (
        "(SELECT sp.*, sp.product_id AS product FROM service_prices AS sp "
        "WHERE sp.product_id = ANY(:ids) AND sp.valid_to IS NULL "
        "UNION ALL SELECT sp.*, pl.product_id AS product FROM price_links AS pl "
        f"JOIN service_prices AS sp ON {PRICE_KEY} WHERE pl.product_id = ANY(:ids))"
    )
    LINKED_FILTER: ClassVar[str] = (
        "(product_id = ANY(:products) OR (product_id IS NULL AND (provider, service, source_url, "
        "coalesce(attributes ->> 'productName', '')) IN (SELECT provider, service, source_url, detail "
        "FROM price_links WHERE product_id = ANY(:products))))"
    )

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database, PriceLinkRow.__tablename__, PriceLink, "price link", logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _records(self, provider: str, links: Sequence[ServiceLink]) -> List[PriceLinkValues]:
        """Turn links into rows, the first link of a service, source and detail kept.

        Args:
            provider (str): The provider.
            links (Sequence[ServiceLink]): The service, source, product detail and product of each link.

        Returns:
            List[PriceLinkValues]: The rows, one per service, source and detail.
        """
        records: Dict[Tuple[str, str, str], PriceLinkValues] = {}
        for service, source, detail, product in links:
            key = (service, source, detail)
            if key in records:
                self.logger.debug("The %s service %r of %s is linked twice: the first link kept.", provider, *key[:2])
                continue
            records[key] = PriceLinkValues(
                provider=provider, service=service, source_url=source, detail=detail, product_id=product
            )
        return list(records.values())

    def _key(self, link_id: int) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            link_id (int): Its identifier.

        Returns:
            RowKey: The value of every primary key column.
        """
        return IdKey(id=link_id)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(
        self,
        providers: Optional[Sequence[str]] = None,
        product_ids: Optional[Sequence[int]] = None,
        offset: int = 0,
        limit: Optional[int] = None,
    ) -> List[PriceLink]:
        """List the price links.

        Args:
            providers (Optional[Sequence[str]]): Only these providers, every one when `None` or empty.
            product_ids (Optional[Sequence[int]]): Only the links of these products, every one when `None` or empty.
            offset (int): The rows skipped.
            limit (Optional[int]): The most rows returned, every one when `None`.

        Returns:
            List[PriceLink]: The links.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Listing the price links from %d.", offset)
        listed = await self.rows.list(
            PriceLinkFilter(provider=list(providers or []), product_id=list(product_ids or [])),
            offset=offset,
            limit=limit,
        )
        self.logger.debug("%d price links listed.", len(listed))
        return listed

    async def add(self, provider: str, links: Sequence[ServiceLink]) -> int:
        """Write links of a provider, a service, source and detail linked already getting the new product.

        Args:
            provider (str): The provider.
            links (Sequence[ServiceLink]): The service, source, product detail and product of each link.

        Returns:
            int: The links written.

        Raises:
            StorageWriteError: If they cannot be written.
        """
        records = self._records(provider, links)
        if not records:
            self.logger.info("No %s price link to write.", provider)
            return 0
        try:
            async with self.database.connect() as connection, connection.begin():
                for first in range(0, len(records), self.BATCH):
                    statement = insert(self.table).values(records[first : first + self.BATCH])
                    statement = statement.on_conflict_do_update(
                        constraint="ux_price_links_key", set_=ProductIdUpdate(product_id=statement.excluded.product_id)
                    )
                    await connection.execute(statement)
        except SQLAlchemyError as e:
            self.logger.error("%d %s price links cannot be written: %s", len(records), provider, e)
            raise StorageWriteError("price links", str(e)) from e
        self.logger.info("%d %s price links written.", len(records), provider)
        return len(records)

    async def replace(self, provider: str, links: Sequence[ServiceLink]) -> int:
        """Replace every link of a provider, in one transaction (a linking of the provider).

        Args:
            provider (str): The provider.
            links (Sequence[ServiceLink]): The service, source, product detail and product of each link.

        Returns:
            int: The links written.

        Raises:
            StorageWriteError: If they cannot be written.
        """
        records = self._records(provider, links)
        try:
            async with self.database.connect() as connection, connection.begin():
                removed = (
                    await connection.execute(delete(self.table).where(self.table.c.provider == provider))
                ).rowcount
                for first in range(0, len(records), self.BATCH):
                    await connection.execute(insert(self.table).values(records[first : first + self.BATCH]))
        except SQLAlchemyError as e:
            self.logger.error("The %s price links cannot be replaced: %s", provider, e)
            raise StorageWriteError("price links", str(e)) from e
        if not records:
            self.logger.warning("No %s service is linked to a catalogue product.", provider)
        self.logger.info("%s price links replaced: %d removed, %d written.", provider, removed, len(records))
        return len(records)
