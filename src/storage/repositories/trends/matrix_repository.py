from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence

# Third Party Imports.
from sqlalchemy import ColumnElement, Row, Select, distinct, func, literal_column, select
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.cloud.enums import CloudProvider, DateSource
from models.ecosystems.data.marketplace_listing import MarketplaceListing
from models.storage.enums import DatasetKind
from models.storage.pages.item_query import ItemQuery
from models.trends.enums import MatrixCell, SeriesGrouping
from models.trends.matrix.metric_matrix import MetricMatrix
from storage.engine.database import Database
from storage.exception import StorageReadError
from storage.mappers.item_query_builder import ItemQueryBuilder
from storage.repositories.trends.internals.queries.include_deleted_update import IncludeDeletedUpdate
from storage.repositories.trends.stored_items import StoredItems, StoredTrendItem, TrendItem, TrendPage
from storage.repositories.trends.trend_statements import TrendStatements
from storage.tables.base import Base
from storage.tables.datasets.crawl_row import CrawlRow
from storage.tables.items.product_row import ProductRow
from storage.tables.items.software_row import SoftwareRow

CellRow = Row[str, str, int]


class MatrixRepository:
    """Read the matrices of the listed items (counts per row and column grouping), and CRUDL the items counted.

    Attributes:
        LIMIT (ClassVar[int]): The default largest number of rows and columns kept, the largest first.
        NO_PUBLISHER (ClassVar[str]): The publisher of a product (a catalogue has none).
        database (Database): The open database.
        items (StoredItems): The counted items (the CRUDL operations of the repository).
        statements (TrendStatements): The statement builder of the software table.
        builder (ItemQueryBuilder): The filter builder of the software table.
        product_statements (TrendStatements): The statement builder of the products table.
        product_builder (ItemQueryBuilder): The filter builder of the products table.
        logger (Logger): The repository logger.

    Notes:
        - The cells count the software, or the catalogue products (`kind`), which have no publisher.
        - Only the listed software is counted, whatever the query says about the deleted ones.
        - The publishers are compared case and spaces aside.
        - The matrices own no table: `create`, `read`, `update`, `delete` and `list` are Cthose of the counted items
          (see `StoredItems`).
    """

    LIMIT: ClassVar[int] = 12
    NO_PUBLISHER: ClassVar[str] = "NULL"

    def __init__(self, database: Database, items: StoredItems, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            items (StoredItems): The counted items, whose CRUDL operations the repository exposes.
            logger (Optional[Logger]): The repository logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.items = items
        tables = Base.metadata.tables
        software = tables[SoftwareRow.__tablename__]
        self.statements = TrendStatements(software, tables[CrawlRow.__tablename__])
        self.builder = ItemQueryBuilder(software)
        products = tables[ProductRow.__tablename__]
        self.product_statements = TrendStatements(products, tables[CrawlRow.__tablename__])
        self.product_builder = ItemQueryBuilder(products)
        self.logger.debug("Repository of the marketplace matrices ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _conditions(self, query: ItemQuery, builder: Optional[ItemQueryBuilder] = None) -> List[ColumnElement[bool]]:
        """Build the filters of a query, on the listed items only.

        Args:
            query (ItemQuery): The query.
            builder (Optional[ItemQueryBuilder]): The filter builder of the items table, the software one by default.

        Returns:
            List[ColumnElement[bool]]: The conditions the items must meet.
        """
        chosen = builder if builder is not None else self.builder
        return chosen.filters(query.model_copy(update=IncludeDeletedUpdate(include_deleted=False)))

    def _publisher(self) -> ColumnElement[str]:
        """Get the publisher of the software, compared case and spaces aside.

        Returns:
            ColumnElement[str]: The normalized publisher expression.
        """
        return func.lower(func.trim(self.statements.table.c.publisher))

    def _largest(self, totals: Dict[str, float], limit: Optional[int]) -> List[str]:
        """Keep the largest keys.

        Args:
            totals (Dict[str, float]): The total of each key.
            limit (Optional[int]): The largest number of keys kept, `None` to keep every key.

        Returns:
            List[str]: The kept keys, the largest first.
        """
        ordered = sorted(totals, key=lambda key: (-totals[key], key))
        if limit is not None and len(ordered) > limit:
            self.logger.debug("Keeping the %d largest of %d keys.", limit, len(ordered))
        return ordered if limit is None else ordered[:limit]

    async def _read(self, statement: Select[str, str, int], what: str) -> Sequence[CellRow]:
        """Run a matrix statement.

        Args:
            statement (Select[str, str, int]): The row key, column key and count statement.
            what (str): What is counted, for the logs and errors.

        Returns:
            Sequence[CellRow]: The rows.

        Raises:
            StorageReadError: If the software cannot be counted.
        """
        self.logger.debug("Counting the %s.", what)
        try:
            async with self.database.connect() as connection:
                return (await connection.execute(statement)).all()
        except SQLAlchemyError as e:
            self.logger.error("The %s cannot be counted: %s", what, e)
            raise StorageReadError(what, str(e)) from e

    ############################
    # Publicly Exposed Methods #
    ############################

    async def create(self, kind: DatasetKind, provider: CloudProvider, item: TrendItem) -> StoredTrendItem:
        """Store an item counted by the matrices by hand (see `StoredItems.create`).

        Args:
            kind (DatasetKind): The kind of dataset: `CATALOGUE` for a product, `MARKETPLACE` for a software.
            provider (CloudProvider): The cloud provider of the item.
            item (TrendItem): The item.

        Returns:
            StoredTrendItem: The stored item, with its identifier.

        Raises:
            StorageWriteError: If the kind holds no such item, or the item cannot be written.
        """
        self.logger.debug("Creating a %s item counted by the matrices.", kind.value)
        return await self.items.create(kind, provider, item)

    async def read(self, kind: DatasetKind, item_id: int) -> Optional[StoredTrendItem]:
        """Read an item counted by the matrices.

        Args:
            kind (DatasetKind): The kind of dataset.
            item_id (int): The item identifier.

        Returns:
            Optional[StoredTrendItem]: The item, `None` when it does not exist.

        Raises:
            StorageReadError: If the item cannot be read.
        """
        self.logger.debug("Reading the %s item %d counted by the matrices.", kind.value, item_id)
        return await self.items.read(kind, item_id)

    async def update(self, kind: DatasetKind, item_id: int, item: TrendItem) -> Optional[StoredTrendItem]:
        """Replace an item counted by the matrices by hand.

        Args:
            kind (DatasetKind): The kind of dataset.
            item_id (int): The item identifier.
            item (TrendItem): The new item.

        Returns:
            Optional[StoredTrendItem]: The updated item, `None` when it does not exist.

        Raises:
            StorageWriteError: If the kind holds no such item, or the item cannot be written.
        """
        self.logger.debug("Updating the %s item %d counted by the matrices.", kind.value, item_id)
        return await self.items.update(kind, item_id, item)

    async def delete(self, kind: DatasetKind, item_id: int) -> bool:
        """Delete an item counted by the matrices by hand.

        Args:
            kind (DatasetKind): The kind of dataset.
            item_id (int): The item identifier.

        Returns:
            bool: Whether the item existed.

        Raises:
            StorageWriteError: If the kind holds no item, or the item cannot be deleted.
        """
        self.logger.debug("Deleting the %s item %d counted by the matrices.", kind.value, item_id)
        return await self.items.delete(kind, item_id)

    async def list(self, kind: DatasetKind, query: ItemQuery) -> TrendPage:
        """List a page of the items counted by the matrices.

        Args:
            kind (DatasetKind): The kind of dataset.
            query (ItemQuery): The filters, order and bounds of the page.

        Returns:
            TrendPage: The items of the page, with the number of items matching the query.

        Raises:
            StorageReadError: If the kind holds no item, or the items cannot be read.
        """
        self.logger.debug("Listing a page of the %s items counted by the matrices.", kind.value)
        return await self.items.list(kind, query)

    async def cells(
        self,
        query: ItemQuery,
        rows: SeriesGrouping,
        columns: SeriesGrouping,
        cell: MatrixCell,
        limit: Optional[int] = LIMIT,
        kind: DatasetKind = DatasetKind.MARKETPLACE,
    ) -> MetricMatrix:
        """Count the listed software (or their publishers), or the listed products, of each row and column.

        Args:
            query (ItemQuery): The filters of the software.
            rows (SeriesGrouping): The grouping of the rows.
            columns (SeriesGrouping): The grouping of the columns (another one).
            cell (MatrixCell): `LISTED`, `ROW_SHARE` or `PUBLISHERS`.
            limit (Optional[int]): The largest number of rows and columns kept, `None` to keep every one.
            kind (DatasetKind): The items counted: the marketplace software or the catalogue products (which have no
                publisher: `PUBLISHERS` counts nothing for them).

        Returns:
            MetricMatrix: The cells of the largest rows and columns, the row shares computed over every column.

        Raises:
            StorageReadError: If the software cannot be counted.
        """
        products = kind is DatasetKind.CATALOGUE
        statements = self.product_statements if products else self.statements
        source, row_key, column_key = statements.keys(rows, columns)
        publisher: ColumnElement[str] = literal_column(self.NO_PUBLISHER) if products else self._publisher()
        base = (
            select(
                row_key.label("row"),
                (column_key if column_key is not None else row_key).label("column"),
                publisher.label("publisher"),
            )
            .select_from(source)
            .where(*self._conditions(query, self.product_builder if products else None))
            .subquery()
        )
        value = func.count(distinct(base.c.publisher)) if cell is MatrixCell.PUBLISHERS else func.count()
        statement = select(base.c.row, base.c.column, value).group_by(base.c.row, base.c.column)
        found = await self._read(statement, f"{kind.value} matrix")
        counts: Dict[str, Dict[str, float]] = {}
        for row, column, count in found:
            if row is not None and column is not None:
                counts.setdefault(str(row), {})[str(column)] = float(count)
        row_totals = {row: sum(values.values()) for row, values in counts.items()}
        column_totals: Dict[str, float] = {}
        for values in counts.values():
            for column, amount in values.items():
                column_totals[column] = column_totals.get(column, 0.0) + amount
        kept_rows, kept_columns = self._largest(row_totals, limit), self._largest(column_totals, limit)
        cells = {
            row: {
                column: counts[row][column] / row_totals[row] * 100
                if cell is MatrixCell.ROW_SHARE
                else counts[row][column]
                for column in kept_columns
                if column in counts[row]
            }
            for row in kept_rows
        }
        self.logger.debug(
            "Marketplace matrix counted: %d rows by %d columns (%s).", len(kept_rows), len(kept_columns), cell.value
        )
        if not counts:
            self.logger.warning("No %s item matches the matrix query.", kind.value)
        self.logger.info(
            "The %s matrix of %s by %s is counted: %d of %d rows, %d of %d columns kept.",
            kind.value,
            rows.value,
            columns.value,
            len(kept_rows),
            len(row_totals),
            len(kept_columns),
            len(column_totals),
        )
        return MetricMatrix(
            rows=kept_rows,
            columns=kept_columns,
            cells=cells,
            total_rows=len(row_totals),
            total_columns=len(column_totals),
        )

    async def publisher_overlap(self, query: ItemQuery, jaccard: bool, limit: Optional[int] = LIMIT) -> MetricMatrix:
        """Count the publishers listed by each pair of marketplaces.

        Args:
            query (ItemQuery): The filters of the software.
            jaccard (bool): Whether the cells are the Jaccard overlap (shared publishers over the publishers of
                either marketplace, in percent) rather than the number of shared publishers.
            limit (Optional[int]): The largest number of marketplaces kept, those with the most publishers first,
                `None` to keep every marketplace.

        Returns:
            MetricMatrix: The marketplaces by marketplaces, the diagonal holding each marketplace's own publishers
                (100% for the overlap).

        Raises:
            StorageReadError: If the publishers cannot be counted.
        """
        table = self.statements.table
        publisher = self._publisher()
        listed = (
            select(table.c.provider.label("provider"), publisher.label("publisher"))
            .where(*self._conditions(query), table.c.publisher.is_not(None), func.trim(table.c.publisher) != "")
            .distinct()
        )
        first, second = listed.subquery("first"), listed.subquery("second")
        statement = (
            select(first.c.provider, second.c.provider, func.count())
            .select_from(first.join(second, first.c.publisher == second.c.publisher))
            .group_by(first.c.provider, second.c.provider)
        )
        found = await self._read(statement, "marketplace publishers")
        shared: Dict[str, Dict[str, float]] = {}
        for left, right, count in found:
            shared.setdefault(str(left), {})[str(right)] = float(count)
        totals = {provider: values.get(provider, 0.0) for provider, values in shared.items()}
        kept = self._largest(totals, limit)
        cells: Dict[str, Dict[str, float]] = {}
        for left in kept:
            cells[left] = {}
            for right in kept:
                common = shared[left].get(right, 0.0)
                union = totals[left] + totals[right] - common
                cells[left][right] = (common / union * 100 if union else 0.0) if jaccard else common
        self.logger.debug("Publisher overlap of %d marketplaces counted.", len(kept))
        self.logger.info(
            "The publisher overlap is counted: %d of %d marketplaces kept (%s).",
            len(kept),
            len(totals),
            "Jaccard" if jaccard else "shared publishers",
        )
        return MetricMatrix(rows=kept, columns=kept, cells=cells, total_rows=len(totals), total_columns=len(totals))

    async def publisher_listings(self) -> List[MarketplaceListing]:
        """Read every marketplace listing with a publisher, reduced to its publisher, dates and categories.

        Returns:
            List[MarketplaceListing]: The listings, live or delisted, in marketplace order.

        Raises:
            StorageReadError: If the software cannot be read.

        Notes:
            - Only a listing date published by the marketplace (`added_from = website`) gives a year: a date observed
              by a crawl only means "on or before" and is left out.
            - The publishers are only trimmed: the analyses compare them their own way.
        """
        table = self.statements.table
        statement = (
            select(
                table.c.provider,
                func.trim(table.c.publisher),
                table.c.added_at,
                table.c.added_from,
                table.c.deleted_at,
                table.c.service_categories,
            )
            .where(table.c.publisher.is_not(None), func.trim(table.c.publisher) != "")
            .order_by(table.c.provider, table.c.id)
        )
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement)).all()
        except SQLAlchemyError as e:
            self.logger.error("The marketplace publishers cannot be read: %s", e)
            raise StorageReadError("marketplace publishers", str(e)) from e
        listings = [
            MarketplaceListing(
                provider=CloudProvider(provider),
                publisher=publisher[:300],
                year=added_at.year if added_at is not None and added_from == DateSource.WEBSITE.value else None,
                deleted=deleted_at.year if deleted_at is not None else None,
                categories=list(categories or []),
            )
            for provider, publisher, added_at, added_from, deleted_at, categories in rows
        ]
        if not listings:
            self.logger.warning("No marketplace listing with a publisher: crawl the marketplaces first.")
        self.logger.debug("%d marketplace listings with a publisher read.", len(listings))
        return listings
