from __future__ import annotations

# Standard Library Imports.
from datetime import datetime
from logging import Logger, getLogger
from typing import ClassVar, List, Mapping, Optional, Sequence, Set, Tuple

# Third Party Imports.
from sqlalchemy import ColumnElement, String, Table, and_, func, literal_column, or_, select, text, update
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.cloud.enums import PriceOrigin
from models.cloud.prices.facts.service_price import ServicePrice
from models.cloud.prices.stored.stored_price import StoredPrice
from storage.engine.database import Database
from storage.exception import StorageReadError, StorageWriteError
from storage.mappers.row_store import RowStore, RowValue
from storage.repositories.internals.keys.id_key import IdKey
from storage.repositories.internals.keys.provider_parameters import ProviderParameters
from storage.repositories.prices.history.history_merge import HistoryMerge
from storage.repositories.prices.internals.history.history_revision import HistoryRevision
from storage.repositories.prices.internals.service_prices.churn_parameters import ChurnParameters
from storage.repositories.prices.internals.service_prices.marker_parameters import MarkerParameters
from storage.repositories.prices.internals.service_prices.row_link_parameters import RowLinkParameters
from storage.repositories.prices.links.price_link_repository import PriceLinkRepository
from storage.repositories.prices.price_records import PriceRecords
from storage.repositories.prices.staged_merge import StagedMerge
from storage.tables.base import Base
from storage.tables.prices.links.price_link_row import PriceLinkRow
from storage.tables.prices.service_price_row import ServicePriceRow
from storage.tables.prices.staging.service_price_stage_row import ServicePriceStageRow


class ServicePriceRepository:
    """Create, read, update, delete and list the prices of the cloud services, and merge the price crawls.

    Attributes:
        ORDER (ClassVar[Tuple[str, ...]]): The columns the prices are listed by.
        PRODUCT_DETAIL (ClassVar[str]): The SQL expression of the product detail of a price (its `productName`, empty
            without).
        CHURN (ClassVar[str]): Counts the rows of a provider closed since a day, and those whose current row kept their
            price.
        COVERAGE (ClassVar[str]): Tells, per live product of a provider, whether it has a price and whether one states
            no price.
        CRAWLED_PRODUCTS (ClassVar[str]): The live products of a provider priced by a crawled price (not by a curated
            statement, `:marker`).
        UNLINKED_SERVICES (ClassVar[str]): The services, sources and product details of the current prices without row
            link.
        LINK_ROWS (ClassVar[str]): Links the current crawled prices of a provider to the product of the first pattern
            they match.
        UNLINK_ROWS (ClassVar[str]): Clears the row links of the current crawled prices of a provider (no pattern left).
        database (Database): The open database.
        table (Table): The `service_prices` table.
        stage_table (Table): Its staging table.
        links (Table): The `price_links` table (the products of the priced services).
        rows (RowStore[StoredPrice]): The single-row operations.
        records (PriceRecords): Writes the prices as copied rows, with their fingerprint.
        merger (StagedMerge): Merges the prices of a crawl.
        logger (Logger): The repository logger.

    Notes:
        - A crawl stages its prices by batches (`stage`), then merges them at its end (`merge`): the changed prices
          get a new row, their former one closed, so that the rows of a `sku_key` are its history.
        - A person changes a price with `revise` (its current row closed, a new one written as changed by a person),
          and removes a crawled one with `close` (kept in the history). `update` and `delete` change or remove a
          row itself, as any repository.
        - The product of a price is that of its row (`product_id`) when it has one, else that of its service
          (`price_links`): a filter on `product_id` keeps both.
    """

    ORDER: ClassVar[Tuple[str, ...]] = ("provider", "service", "region", "sku_key", "valid_from")
    PRODUCT_DETAIL: ClassVar[str] = "coalesce(service_prices.attributes ->> 'productName', '')"
    CHURN: ClassVar[str] = (
        "SELECT count(*), count(*) FILTER (WHERE EXISTS (SELECT 1 FROM service_prices AS l "
        "WHERE l.provider = c.provider AND l.sku_key = c.sku_key AND l.valid_to IS NULL "
        "AND l.price IS NOT DISTINCT FROM c.price AND l.unit = c.unit "
        "AND l.currency IS NOT DISTINCT FROM c.currency)) "
        "FROM service_prices AS c WHERE c.provider = :provider AND c.valid_to >= :since"
    )
    COVERAGE: ClassVar[str] = (
        "WITH by_row AS (SELECT product_id AS product, bool_or(price IS NOT NULL) AS priced, "
        "bool_or(price IS NULL) AS stated FROM service_prices WHERE provider = :provider AND valid_to IS NULL "
        "AND product_id IS NOT NULL GROUP BY product_id), "
        "by_link AS (SELECT pl.product_id AS product, "
        f"bool_or(EXISTS (SELECT 1 FROM service_prices AS sp WHERE {PriceLinkRepository.PRICE_KEY} "
        "AND sp.price IS NOT NULL)) AS priced, "
        f"bool_or(EXISTS (SELECT 1 FROM service_prices AS sp WHERE {PriceLinkRepository.PRICE_KEY} "
        "AND sp.price IS NULL)) AS stated FROM price_links AS pl WHERE pl.provider = :provider "
        "GROUP BY pl.product_id) "
        "SELECT p.name, coalesce(r.priced, false) OR coalesce(k.priced, false), "
        "coalesce(r.stated, false) OR coalesce(k.stated, false) FROM products AS p "
        "LEFT JOIN by_row AS r ON r.product = p.id LEFT JOIN by_link AS k ON k.product = p.id "
        "WHERE p.provider = :provider AND p.deleted_at IS NULL ORDER BY p.name"
    )
    CRAWLED_PRODUCTS: ClassVar[str] = (
        "SELECT p.name FROM products AS p WHERE p.provider = :provider AND p.deleted_at IS NULL AND ("
        "EXISTS (SELECT 1 FROM service_prices AS sp WHERE sp.product_id = p.id AND sp.valid_to IS NULL "
        "AND sp.price IS NOT NULL AND strpos(sp.source_url, :marker) = 0) "
        "OR EXISTS (SELECT 1 FROM price_links AS pl WHERE pl.product_id = p.id "
        "AND strpos(pl.source_url, :marker) = 0 AND EXISTS (SELECT 1 FROM service_prices AS sp "
        f"WHERE {PriceLinkRepository.PRICE_KEY} AND sp.price IS NOT NULL)))"
    )
    UNLINKED_SERVICES: ClassVar[str] = (
        "SELECT DISTINCT service, source_url, coalesce(attributes->>'productName', '') FROM service_prices "
        "WHERE provider = :provider AND valid_to IS NULL AND product_id IS NULL"
    )
    LINK_ROWS: ClassVar[str] = (
        "UPDATE service_prices AS sp SET product_id = m.product FROM (SELECT s.id, s.product_id AS current, "
        "(SELECT l.product FROM unnest(CAST(:patterns AS text[]), CAST(:products AS bigint[])) "
        "WITH ORDINALITY AS l(pattern, product, rank) "
        "WHERE (s.service || ' | ' || s.sku_key || ' | ' || s.attributes::text) ~* l.pattern "
        "ORDER BY l.rank LIMIT 1) AS product FROM service_prices AS s "
        "WHERE s.provider = :provider AND s.valid_to IS NULL AND s.origin = :origin AND NOT s.edited) AS m "
        "WHERE sp.id = m.id AND m.product IS DISTINCT FROM m.current"
    )
    UNLINK_ROWS: ClassVar[str] = (
        "UPDATE service_prices SET product_id = NULL WHERE provider = :provider AND valid_to IS NULL "
        "AND product_id IS NOT NULL AND origin = :origin AND NOT edited"
    )

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.table: Table = Base.metadata.tables[ServicePriceRow.__tablename__]
        self.stage_table: Table = Base.metadata.tables[ServicePriceStageRow.__tablename__]
        self.links: Table = Base.metadata.tables[PriceLinkRow.__tablename__]
        self.rows = RowStore(database, self.table, StoredPrice, "service price")
        self.records = PriceRecords()
        self.merger = StagedMerge(
            database, self.table, self.stage_table, "sku_key", PriceRecords.PRICE_COLUMNS, "service price"
        )
        self.history_merge = HistoryMerge(database, self.table, self.stage_table, PriceRecords.PRICE_COLUMNS)
        self.logger.debug("Repository of the service prices ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    async def _product_clause(self, products: Sequence[RowValue]) -> ColumnElement[bool]:
        """Build the condition keeping the current prices of products: by their row, or by the link of their service.

        Args:
            products (Sequence[RowValue]): The catalogue products.

        Returns:
            ColumnElement[bool]: The condition.

        Raises:
            StorageReadError: If the links of the products cannot be read.

        Notes:
            The links of the products are read first (a few rows), so that the prices of each are found through the
            expression index `ix_service_prices_link` instead of a scan of every price.
        """
        ids = [int(str(value)) for value in products]
        statement = select(
            self.links.c.provider, self.links.c.service, self.links.c.source_url, self.links.c.detail
        ).where(self.links.c.product_id.in_(ids))
        try:
            async with self.database.connect() as connection:
                keys = (await connection.execute(statement)).all()
        except SQLAlchemyError as e:
            self.logger.error("The price links of the products %s cannot be read: %s", ids, e)
            raise StorageReadError("price links", str(e)) from e
        own = self.table.c.product_id.in_(ids)
        if not keys:
            self.logger.debug("No service is linked to the products %s: their row links only.", ids)
            return own
        detail: ColumnElement[str] = literal_column(self.PRODUCT_DETAIL, String)
        by_link = [
            and_(
                self.table.c.provider == provider,
                self.table.c.service == service,
                self.table.c.source_url == source,
                detail == product_detail,
            )
            for provider, service, source, product_detail in keys
        ]
        self.logger.debug("%d services linked to the products %s.", len(by_link), ids)
        return or_(own, and_(self.table.c.product_id.is_(None), or_(*by_link)))

    async def _clauses(self, filters: Optional[Mapping[str, Sequence[RowValue]]]) -> List[ColumnElement[bool]]:
        """Build the conditions of filters on the prices.

        Args:
            filters (Optional[Mapping[str, Sequence[RowValue]]]): For each column, the values kept (`product_id`
                keeping the prices of the products by their row or by their service).

        Returns:
            List[ColumnElement[bool]]: The conditions, a column given no value keeping every row.

        Raises:
            StorageReadError: If a filter names an unknown column or the links of the products cannot be read.
        """
        clauses: List[ColumnElement[bool]] = []
        for name, values in (filters or {}).items():
            if name not in self.table.columns:
                self.logger.error("The service prices have no column %r to filter on.", name)
                raise StorageReadError("service prices", f"no column {name!r}")
            if not values:
                continue
            if name == "product_id":
                clauses.append(await self._product_clause(values))
            else:
                clauses.append(self.table.c[name].in_(list(values)))
        return clauses

    ############################
    # Publicly Exposed Methods #
    ############################

    async def create(self, value: StoredPrice) -> StoredPrice:
        """Insert a price (typed by a person, or a row restored).

        Args:
            value (StoredPrice): The price, its identifier left empty.

        Returns:
            StoredPrice: The price, as stored (its identifier and validity start filled).

        Raises:
            StorageWriteError: If a current price of the same key exists or the row cannot be written.
        """
        self.logger.debug("Creating a service price.")
        created = await self.rows.create(value)
        self.logger.info("Service price created.")
        return created

    async def read(self, price_id: int) -> Optional[StoredPrice]:
        """Read a price row.

        Args:
            price_id (int): Its identifier.

        Returns:
            Optional[StoredPrice]: The row, `None` when there is none.

        Raises:
            StorageReadError: If it cannot be read.
        """
        self.logger.debug("Reading the service price %d.", price_id)
        found = await self.rows.read(IdKey(id=price_id))
        if found is None:
            self.logger.warning("No service price %d.", price_id)
        return found

    async def update(self, value: StoredPrice) -> bool:
        """Replace a price row (that of the same identifier), without keeping the former one.

        Args:
            value (StoredPrice): The row.

        Returns:
            bool: Whether it existed.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        self.logger.debug("Updating the service price %d.", value.id)
        updated = await self.rows.update(value)
        if updated:
            self.logger.info("Service price %d updated.", value.id)
        else:
            self.logger.warning("No service price %d to update.", value.id)
        return updated

    async def delete(self, price_id: int) -> bool:
        """Remove a price row, with no trace in the history (see `close` to end a crawled price).

        Args:
            price_id (int): Its identifier.

        Returns:
            bool: Whether there was one.

        Raises:
            StorageWriteError: If it cannot be removed.
        """
        self.logger.debug("Deleting the service price %d.", price_id)
        deleted = await self.rows.delete(IdKey(id=price_id))
        if deleted:
            self.logger.info("Service price %d deleted.", price_id)
        else:
            self.logger.warning("No service price %d to delete.", price_id)
        return deleted

    async def list(
        self,
        filters: Optional[Mapping[str, Sequence[RowValue]]] = None,
        offset: int = 0,
        limit: Optional[int] = 500,
        current: bool = True,
    ) -> List[StoredPrice]:
        """List the prices, by provider, service, region and key, a page at a time.

        Args:
            filters (Optional[Mapping[str, Sequence[RowValue]]]): For each column, the values kept.
            offset (int): The rows skipped.
            limit (Optional[int]): The most rows returned, every one when `None`.
            current (bool): Whether only the current prices are listed (else their history too).

        Returns:
            List[StoredPrice]: The prices.

        Raises:
            StorageReadError: If a filter names an unknown column or the prices cannot be read.
        """
        statement = select(self.table).order_by(*(self.table.c[name] for name in self.ORDER)).offset(offset)
        if current:
            statement = statement.where(self.table.c.valid_to.is_(None))
        statement = statement.where(*await self._clauses(filters))
        if limit is not None:
            statement = statement.limit(limit)
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement)).mappings().all()
        except SQLAlchemyError as e:
            self.logger.error("The service prices cannot be listed: %s", e)
            raise StorageReadError("service prices", str(e)) from e
        prices = [StoredPrice.model_validate(dict(row)) for row in rows]
        self.logger.debug("%d service prices listed from %d.", len(prices), offset)
        return prices

    async def count(self, filters: Optional[Mapping[str, Sequence[RowValue]]] = None, current: bool = True) -> int:
        """Count the prices matching filters (the size of a paged listing).

        Args:
            filters (Optional[Mapping[str, Sequence[RowValue]]]): For each column, the values kept.
            current (bool): Whether only the current prices are counted.

        Returns:
            int: The prices.

        Raises:
            StorageReadError: If a filter names an unknown column or the prices cannot be counted.
        """
        statement = select(func.count()).select_from(self.table)
        if current:
            statement = statement.where(self.table.c.valid_to.is_(None))
        statement = statement.where(*await self._clauses(filters))
        try:
            async with self.database.connect() as connection:
                total = (await connection.execute(statement)).scalar_one()
        except SQLAlchemyError as e:
            self.logger.error("The service prices cannot be counted: %s", e)
            raise StorageReadError("service prices", str(e)) from e
        return int(total)

    async def values(
        self, column: str, filters: Optional[Mapping[str, Sequence[RowValue]]] = None, limit: int = 500
    ) -> List[str]:
        """List the distinct values of a column among the current prices matching filters (a filter's choices).

        Args:
            column (str): The column, e.g. `region`.
            filters (Optional[Mapping[str, Sequence[RowValue]]]): For each column, the values kept (e.g. the
                product, so that the index of the products is used).
            limit (int): The most values returned.

        Returns:
            List[str]: The values, in their order, empty ones left out.

        Raises:
            StorageReadError: If a column is unknown or the values cannot be read.
        """
        if column not in self.table.columns:
            self.logger.error("The service prices have no column %r to list the values of.", column)
            raise StorageReadError("service prices", f"no column {column!r}")
        target = self.table.c[column]
        statement = (
            select(target)
            .distinct()
            .where(self.table.c.valid_to.is_(None), target.is_not(None), *await self._clauses(filters))
            .order_by(target)
        )
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement.limit(limit))).scalars().all()
        except SQLAlchemyError as e:
            self.logger.error("The %s values of the service prices cannot be read: %s", column, e)
            raise StorageReadError("service prices", str(e)) from e
        if len(rows) >= limit:
            self.logger.warning("The %s values of the service prices are cut at %d.", column, limit)
        self.logger.debug("%d %s values of the service prices read.", len(rows), column)
        return [str(value) for value in rows if str(value)]

    async def stage(self, run_id: str, prices: Sequence[ServicePrice]) -> int:
        """Copy a batch of prices of a crawl into the staging table.

        Args:
            run_id (str): The crawl.
            prices (Sequence[ServicePrice]): The prices.

        Returns:
            int: The prices staged.

        Raises:
            StorageWriteError: If they cannot be copied.
        """
        if not prices:
            self.logger.debug("No service price to stage for the run %s.", run_id)
        staged = await self.merger.copy(run_id, [self.records.price_record(price) for price in prices])
        self.logger.debug("%d service prices staged for the run %s.", staged, run_id)
        return staged

    async def merge(self, run_id: str, provider: str, sources: Sequence[str]) -> Tuple[int, int]:
        """Merge the staged prices of a crawl into the stored prices.

        Args:
            run_id (str): The crawl.
            provider (str): Its provider.
            sources (Sequence[str]): The sources the crawl read whole (their missing rows are closed).

        Returns:
            Tuple[int, int]: The prices closed, then the prices inserted.

        Raises:
            StorageWriteError: If they cannot be merged.
        """
        self.logger.info(
            "Merging the service prices of the run %s (%s, %d sources read).", run_id, provider, len(sources)
        )
        closed, inserted = await self.merger.merge(run_id, provider, sources)
        if not closed and not inserted:
            self.logger.debug("The service prices of %s are unchanged.", provider)
        return closed, inserted

    async def live_start(self, provider: str, kinds: Sequence[str]) -> Optional[datetime]:
        """Find when the live crawls of a provider started: where its backfilled history ends.

        Args:
            provider (str): The provider.
            kinds (Sequence[str]): The source kinds of the backfilled rows, left out.

        Returns:
            Optional[datetime]: The earliest start of a crawled row, `None` when the provider was never crawled.

        Raises:
            StorageReadError: If it cannot be read.
        """
        start = await self.history_merge.live_start(provider, kinds)
        self.logger.debug("Live prices of %s start on %s.", provider, start)
        return start

    async def end_backfill(self, provider: str, kind: str, service: str, day: datetime) -> int:
        """End at a day the archived rows of a source still open then (a source read only up to that day).

        Args:
            provider (str): The provider.
            kind (str): The source kind of the rows.
            service (str): The service of the rows.
            day (datetime): The day they end.

        Returns:
            int: The rows ended.

        Raises:
            StorageWriteError: If they cannot be ended.
        """
        ended = await self.history_merge.end(provider, kind, service, day)
        if not ended:
            self.logger.debug("No archived %s row of %s open on %s.", service, provider, day.date().isoformat())
        return ended

    async def backfill(
        self,
        run_id: str,
        provider: str,
        day: datetime,
        kinds: Sequence[str],
        live: datetime,
        whole: bool = True,
        until: Optional[datetime] = None,
    ) -> Tuple[int, int]:
        """Merge the staged snapshot of a past day (an archived price list or page) into the price history.

        Args:
            run_id (str): The snapshot, as staged (`stage`).
            provider (str): Its provider.
            day (datetime): When the snapshot applied.
            kinds (Sequence[str]): The source kinds of the backfilled rows.
            live (datetime): When the live crawls started.
            whole (bool): Whether the snapshot lists every price of its services and regions.
            until (Optional[datetime]): The day of the next snapshot of its services and regions already merged
                (`None` when none is): the snapshot changes the history only up to that day.

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            StorageWriteError: If the snapshot cannot be merged.
        """
        self.logger.info("Backfilling the %s prices of %s (snapshot %s).", provider, day.date().isoformat(), run_id)
        ended, inserted = await self.history_merge.merge(run_id, provider, day, kinds, live, whole, until)
        if not ended and not inserted:
            self.logger.debug("The %s snapshot of %s changed nothing.", provider, day.date().isoformat())
        return ended, inserted

    async def discard(self, run_id: str) -> int:
        """Remove the staged prices of a failed crawl.

        Args:
            run_id (str): The crawl.

        Returns:
            int: The prices removed.

        Raises:
            StorageWriteError: If they cannot be removed.
        """
        self.logger.warning("Discarding the staged service prices of the run %s.", run_id)
        return await self.merger.discard(run_id)

    async def close(self, price_id: int) -> bool:
        """End a current price: it stays in the history (a crawled price a person removes).

        Args:
            price_id (int): Its identifier.

        Returns:
            bool: Whether a current price was closed.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        statement = (
            update(self.table)
            .where(self.table.c.id == price_id, self.table.c.valid_to.is_(None))
            .values(valid_to=func.now(), edited=True)
        )
        try:
            async with self.database.connect() as connection, connection.begin():
                closed = (await connection.execute(statement)).rowcount > 0
        except SQLAlchemyError as e:
            self.logger.error("The service price %d cannot be closed: %s", price_id, e)
            raise StorageWriteError("service price", str(e)) from e
        if not closed:
            self.logger.warning("No current service price %d to close.", price_id)
        self.logger.info("Service price %d closed by a person.", price_id)
        return closed

    async def revise(self, value: StoredPrice) -> StoredPrice:
        """Change a price by hand, its former row kept in the history.

        Args:
            value (StoredPrice): The changed price (the identifier of its current row, or none for a new one).

        Returns:
            StoredPrice: The new current row, written as changed by a person.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        fact = ServicePrice.model_validate(value.model_dump(include=set(ServicePrice.model_fields)))
        revised = value.model_copy(
            update=HistoryRevision(
                id=None,
                valid_from=None,
                valid_to=None,
                origin=PriceOrigin.USER,
                edited=True,
                fingerprint=self.records.price_fingerprint(fact),
            )
        )
        close = (
            update(self.table)
            .where(
                self.table.c.provider == value.provider.value,
                self.table.c.sku_key == value.sku_key,
                self.table.c.valid_to.is_(None),
            )
            .values(valid_to=func.now())
        )
        try:
            async with self.database.connect() as connection, connection.begin():
                await connection.execute(close)
        except SQLAlchemyError as e:
            self.logger.error("The service price %s cannot be revised: %s", value.sku_key, e)
            raise StorageWriteError("service price", str(e)) from e
        created = await self.rows.create(revised)
        self.logger.info("Service price %s revised by a person.", value.sku_key)
        return created

    async def history(self, provider: str, sku_key: str) -> List[StoredPrice]:
        """List every row of a priced dimension, the oldest first.

        Args:
            provider (str): The provider.
            sku_key (str): The priced dimension.

        Returns:
            List[StoredPrice]: Its rows.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = (
            select(self.table)
            .where(self.table.c.provider == provider, self.table.c.sku_key == sku_key)
            .order_by(self.table.c.valid_from)
        )
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement)).mappings().all()
        except SQLAlchemyError as e:
            self.logger.error("The history of %s %s cannot be read: %s", provider, sku_key, e)
            raise StorageReadError("service prices", str(e)) from e
        return [StoredPrice.model_validate(dict(row)) for row in rows]

    async def churn(self, provider: str, since: datetime) -> Tuple[int, int]:
        """Count the rows of a provider closed since a time, and those whose replacement kept the price.

        Args:
            provider (str): The provider.
            since (datetime): The start of the crawl.

        Returns:
            Tuple[int, int]: The rows closed since then, and those of them whose key has a current row with the
                same price, unit and currency (a change of something else than the price: an attribute, a text).

        Raises:
            StorageReadError: If they cannot be counted.

        Notes:
            A high second count means unstable fields or keys: the history records changes that are not price
            changes (see `docs/technical/23-price-history.md`).
        """
        statement = text(self.CHURN)
        try:
            async with self.database.connect() as connection:
                row = (await connection.execute(statement, ChurnParameters(provider=provider, since=since))).one()
        except SQLAlchemyError as e:
            self.logger.error("The price churn of %s cannot be counted: %s", provider, e)
            raise StorageReadError("service prices", str(e)) from e
        closed, unchanged = int(row[0]), int(row[1])
        self.logger.debug("Price churn of %s since %s: %d closed, %d unchanged.", provider, since, closed, unchanged)
        return closed, unchanged

    async def coverage(self, provider: str) -> List[Tuple[str, bool, bool]]:
        """Read how the live catalogue products of a provider are covered by its current prices.

        Args:
            provider (str): The provider.

        Returns:
            List[Tuple[str, bool, bool]]: Each live product name, whether it has a price (free included), and
                whether it is stated unpriced (quote, included or not public), by name.

        Raises:
            StorageReadError: If they cannot be read.

        Notes:
            A product is covered by the prices of its row links and by those of the services linked to it (whose
            prices are probed, never all read: a service may have millions).
        """
        statement = text(self.COVERAGE)
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement, ProviderParameters(provider=provider))).all()
        except SQLAlchemyError as e:
            self.logger.error("The price coverage of %s cannot be read: %s", provider, e)
            raise StorageReadError("service prices", str(e)) from e
        self.logger.debug("Price coverage of %s read: %d live products.", provider, len(rows))
        return [(str(name), bool(priced), bool(unpriced)) for name, priced, unpriced in rows]

    async def crawled_products(self, provider: str, marker: str) -> Set[str]:
        """List the live catalogue products of a provider priced by a crawled price (not by a curated statement).

        Args:
            provider (str): The provider.
            marker (str): The text the source of a curated statement holds (its rows are left out).

        Returns:
            Set[str]: The names of the products having a current price with an amount read by a crawl.

        Raises:
            StorageReadError: If they cannot be read.

        Notes:
            Each link is probed for one priced row (a nested `EXISTS`): a join of the links and the prices made
            the planner gather every priced row of the provider's links first (6 million for AWS EC2).
        """
        statement = text(self.CRAWLED_PRODUCTS)
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement, MarkerParameters(provider=provider, marker=marker))).all()
        except SQLAlchemyError as e:
            self.logger.error("The crawled products of %s cannot be read: %s", provider, e)
            raise StorageReadError("service prices", str(e)) from e
        if not rows:
            self.logger.warning("No %s product has a crawled price.", provider)
        self.logger.debug("%d %s products have a crawled price.", len(rows), provider)
        return {str(name) for (name,) in rows}

    async def unlinked_services(self, provider: str) -> List[Tuple[str, str, str]]:
        """List the services of the current prices of a provider without a product of their row (to be linked).

        Args:
            provider (str): The provider.

        Returns:
            List[Tuple[str, str, str]]: Each service name, source and product detail (the `productName` attribute
                of the providers naming their products within a service, empty otherwise), once.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = text(self.UNLINKED_SERVICES)
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement, ProviderParameters(provider=provider))).all()
        except SQLAlchemyError as e:
            self.logger.error("The unlinked prices of %s cannot be read: %s", provider, e)
            raise StorageReadError("service prices", str(e)) from e
        self.logger.debug("%d unlinked %s priced services.", len(rows), provider)
        return [(str(service), str(source), str(detail)) for service, source, detail in rows]

    async def link_rows(self, provider: str, links: Sequence[Tuple[str, int]]) -> int:
        """Give the current crawled prices of a provider the product of the first curated expression their row matches.

        Args:
            provider (str): The provider.
            links (Sequence[Tuple[str, int]]): Each regular expression (PostgreSQL syntax, case ignored, matched
                against `<service> | <sku_key> | <attributes as JSON>`) and its product, the first matching one
                winning.

        Returns:
            int: The prices whose product changed.

        Notes:
            A price matching no expression gets no product of its own (that of its service applies, `price_links`).
            Only the prices whose product changes are written, so a linking that changes nothing writes nothing.
            The rows are read once, each tested against the expressions in order until one matches (a provider of
            millions of prices, AWS, is not scanned once per expression). A price a person wrote or changed keeps
            the product given to it.

        Raises:
            StorageWriteError: If they cannot be written.
        """
        if links:
            statement = text(self.LINK_ROWS)
        else:
            self.logger.debug("No row link of %s: the products of its crawled prices are cleared.", provider)
            statement = text(self.UNLINK_ROWS)
        parameters = RowLinkParameters(provider=provider, origin=PriceOrigin.CRAWLER.value)
        if links:
            parameters["patterns"] = [pattern for pattern, _ in links]
            parameters["products"] = [product for _, product in links]
        try:
            async with self.database.connect() as connection, connection.begin():
                changed = (await connection.execute(statement, parameters)).rowcount
        except SQLAlchemyError as e:
            self.logger.error("The prices of %s cannot be linked by their row: %s", provider, e)
            raise StorageWriteError("service prices", str(e)) from e
        if changed and not links:
            self.logger.warning(
                "%d %s prices lost the product of their row: no row link names them.", changed, provider
            )
        self.logger.info("%d %s prices changed of product by their row.", changed, provider)
        return changed
