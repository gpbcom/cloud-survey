from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.companies.enums import CompanyIndicator, FinancialGranularity
from models.companies.values.indicator_value import IndicatorValue
from storage.engine.database import Database
from storage.exception import StorageWriteError
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.table_repository_base import TableRepository
from storage.repositories.companies.internals.indicators.indicator_point_key import IndicatorPointKey
from storage.repositories.companies.internals.indicators.indicator_point_update import IndicatorPointUpdate
from storage.repositories.companies.internals.indicators.indicator_point_values import IndicatorPointValues
from storage.tables.companies.financials.company_indicator_row import CompanyIndicatorRow

type IndicatorKey = Tuple[str, str, date, str]
type CoverageKey = Tuple[str, str, str]


class CompanyIndicatorRepository(TableRepository[IndicatorValue, str, CompanyIndicator, date, FinancialGranularity]):
    """Read and write the time series of the companies' indicators.

    Attributes:
        CHUNK (ClassVar[int]): The rows written per statement.

    Notes:
        The indicators are derived from the stored statements, prices, patents and papers: a run replaces the
        indicators it derived for the companies it read, each point keyed by its period end and granularity.
    """

    CHUNK: ClassVar[int] = 2000

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database, CompanyIndicatorRow.__tablename__, IndicatorValue, "company indicator point")

    ############################
    # Internal Helpers Methods #
    ############################

    def _rows(self, values: Sequence[IndicatorValue]) -> List[IndicatorPointValues]:
        """Write the points as rows, each key once (the last point wins).

        Args:
            values (Sequence[IndicatorValue]): The points.

        Returns:
            List[IndicatorPointValues]: The rows.
        """
        unique: Dict[IndicatorKey, IndicatorValue] = {
            (value.company, value.indicator.value, value.period_end, value.granularity.value): value for value in values
        }
        return [
            IndicatorPointValues(
                company=value.company,
                indicator=value.indicator.value,
                period_end=value.period_end,
                granularity=value.granularity.value,
                value=value.value,
                unit=value.unit.value,
                currency=value.currency,
                value_usd=value.value_usd,
                inputs=value.inputs,
            )
            for value in unique.values()
        ]

    def _key(
        self, company: str, indicator: CompanyIndicator, period_end: date, granularity: FinancialGranularity
    ) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            company (str): The company.
            indicator (CompanyIndicator): The indicator.
            period_end (date): The last day of the period.
            granularity (FinancialGranularity): The period length.

        Returns:
            RowKey: The value of every primary key column.
        """
        return IndicatorPointKey(
            company=company, indicator=indicator.value, period_end=period_end, granularity=granularity.value
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def replace(
        self, companies: Sequence[str], indicators: Sequence[CompanyIndicator], values: Sequence[IndicatorValue]
    ) -> int:
        """Replace the points of some indicators of some companies.

        Args:
            companies (Sequence[str]): The companies whose points are replaced.
            indicators (Sequence[CompanyIndicator]): The indicators replaced.
            values (Sequence[IndicatorValue]): The new points.

        Returns:
            int: The number of points written.

        Raises:
            StorageWriteError: If the points cannot be written.
        """
        rows = self._rows(values)
        table = self.table
        try:
            async with self.database.connect() as connection, connection.begin():
                if companies and indicators:
                    await connection.execute(
                        delete(table).where(
                            table.c.company.in_(list(companies)),
                            table.c.indicator.in_([indicator.value for indicator in indicators]),
                        )
                    )
                for start in range(0, len(rows), self.CHUNK):
                    statement = upsert(table).values(rows[start : start + self.CHUNK])
                    excluded = statement.excluded
                    await connection.execute(
                        statement.on_conflict_do_update(
                            index_elements=[
                                table.c.company,
                                table.c.indicator,
                                table.c.period_end,
                                table.c.granularity,
                            ],
                            set_=IndicatorPointUpdate(
                                value=excluded.value,
                                unit=excluded.unit,
                                currency=excluded.currency,
                                value_usd=excluded.value_usd,
                                inputs=excluded.inputs,
                                computed_at=func.now(),
                            ),
                        )
                    )
        except SQLAlchemyError as e:
            self.logger.error("The company indicators cannot be written: %s", e)
            raise StorageWriteError("company indicators", str(e)) from e
        self.logger.info("%d indicator points written for %d companies.", len(rows), len(companies))
        return len(rows)

    async def series(
        self,
        company: str,
        indicator: CompanyIndicator,
        granularity: Optional[FinancialGranularity] = None,
    ) -> List[IndicatorValue]:
        """Read the time series of an indicator of a company.

        Args:
            company (str): The company.
            indicator (CompanyIndicator): The indicator.
            granularity (Optional[FinancialGranularity]): Only this period, every one when `None`.

        Returns:
            List[IndicatorValue]: The points, by granularity then period, the oldest first.

        Raises:
            StorageReadError: If the points cannot be read.
        """
        table = self.table
        statement = (
            select(table)
            .where(table.c.company == company, table.c.indicator == indicator.value)
            .order_by(table.c.granularity, table.c.period_end)
        )
        if granularity is not None:
            statement = statement.where(table.c.granularity == granularity.value)
        rows = await self._fetch_mappings(
            statement, "company indicators", "The %s series of %s cannot be read", indicator.value, company
        )
        points = [IndicatorValue(**{key: row[key] for key in IndicatorValue.model_fields}) for row in rows]
        self.logger.debug("%d points of the %s series of %s read.", len(points), indicator.value, company)
        return points

    async def list(
        self,
        companies: Sequence[str],
        indicator: CompanyIndicator,
        granularities: Sequence[FinancialGranularity] = (),
        offset: int = 0,
        limit: Optional[int] = None,
    ) -> List[IndicatorValue]:
        """List the time series of an indicator of several companies at once.

        Args:
            companies (Sequence[str]): The companies (none read when empty).
            indicator (CompanyIndicator): The indicator.
            granularities (Sequence[FinancialGranularity]): Only these periods, every one when empty.
            offset (int): The points skipped.
            limit (Optional[int]): The most points returned, every one when `None`.

        Returns:
            List[IndicatorValue]: The points, by company, granularity then period, the oldest first.

        Raises:
            StorageReadError: If the points cannot be read.
        """
        if not companies:
            self.logger.debug("No company asked: no %s point read.", indicator.value)
            return []
        table = self.table
        statement = (
            select(table)
            .where(table.c.company.in_(list(companies)), table.c.indicator == indicator.value)
            .order_by(table.c.company, table.c.granularity, table.c.period_end)
        )
        if granularities:
            statement = statement.where(table.c.granularity.in_([item.value for item in granularities]))
        statement = statement.offset(offset).limit(limit)
        rows = await self._fetch_mappings(
            statement,
            "company indicators",
            "The %s series of %d companies cannot be read",
            indicator.value,
            len(companies),
        )
        points = [IndicatorValue(**{key: row[key] for key in IndicatorValue.model_fields}) for row in rows]
        if not points:
            self.logger.info("No %s point stored for %s.", indicator.value, ", ".join(companies))
        self.logger.debug("%d %s points of %d companies read.", len(points), indicator.value, len(companies))
        return points

    async def latest(self, companies: Sequence[str], indicators: Sequence[CompanyIndicator]) -> List[IndicatorValue]:
        """Read the latest point of each series of some companies and indicators.

        Args:
            companies (Sequence[str]): The companies (none read when empty).
            indicators (Sequence[CompanyIndicator]): The indicators (none read when empty).

        Returns:
            List[IndicatorValue]: The last point of each company, indicator and granularity.

        Raises:
            StorageReadError: If the points cannot be read.
        """
        if not companies or not indicators:
            self.logger.debug("No company or indicator asked: no latest point read.")
            return []
        table = self.table
        statement = (
            select(table)
            .where(table.c.company.in_(list(companies)), table.c.indicator.in_([item.value for item in indicators]))
            .distinct(table.c.company, table.c.indicator, table.c.granularity)
            .order_by(table.c.company, table.c.indicator, table.c.granularity, table.c.period_end.desc())
        )
        rows = await self._fetch_mappings(statement, "company indicators", "The latest indicator points cannot be read")
        points = [IndicatorValue(**{key: row[key] for key in IndicatorValue.model_fields}) for row in rows]
        self.logger.debug("%d latest indicator points read.", len(points))
        return points

    async def coverage(self) -> Dict[CoverageKey, Tuple[date, date, int]]:
        """Get the stored span of every series.

        Returns:
            Dict[CoverageKey, Tuple[date, date, int]]: The first period, the last one and the number of points, by
                company, indicator and granularity.

        Raises:
            StorageReadError: If the points cannot be read.
        """
        table = self.table
        statement = select(
            table.c.company,
            table.c.indicator,
            table.c.granularity,
            func.min(table.c.period_end),
            func.max(table.c.period_end),
            func.count(),
        ).group_by(table.c.company, table.c.indicator, table.c.granularity)
        rows = await self._fetch_rows(
            statement, "company indicators", "The coverage of the company indicators cannot be read"
        )
        spans = {(str(row[0]), str(row[1]), str(row[2])): (row[3], row[4], int(row[5])) for row in rows}
        self.logger.debug("%d indicator series stored.", len(spans))
        return spans
