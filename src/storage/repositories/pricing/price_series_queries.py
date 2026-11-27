from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple, Union

# Third Party Imports.
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from storage.engine.database import Database
from storage.exception import StorageReadError
from storage.internals.statements.sql_parameters import SqlParameters
from storage.repositories.pricing.internals.series.compute_price_parameters import ComputePriceParameters
from storage.repositories.pricing.internals.series.compute_region_parameters import ComputeRegionParameters
from storage.repositories.pricing.internals.series.egress_price_parameters import EgressPriceParameters
from storage.repositories.pricing.internals.series.price_change_parameters import PriceChangeParameters

type SeriesValue = Optional[Union[str, date, Decimal, int, float]]
type SeriesRow = Tuple[SeriesValue, ...]
type MonthlyMedian = Tuple[str, date, str, Decimal, int]
type ChangeCount = Tuple[str, date, int, int, Optional[float]]


class PriceSeriesQueries:
    """Read the stored price history as monthly series: compute and egress prices, and price changes.

    Attributes:
        SERIAL (ClassVar[str]): The statement keeping a series query on one worker (within the resource caps).
        COMPUTE_ROWS (ClassVar[str]): The SQL condition of a row (`p`) of the compute prices: an on-demand hourly price
            of a plain virtual machine with a vCPU count, of the operating systems and services kept.
        COMPUTE (ClassVar[str]): The median on-demand price of a vCPU-hour, by provider and month end.
        COMPUTE_REGIONS (ClassVar[str]): The regions of the current compute prices, by provider, the most priced
            first.
        EGRESS_ATTRIBUTE (ClassVar[str]): The condition of the `{index}`-th attribute pattern of an egress rule.
        EGRESS (ClassVar[str]): The first paid tier of egress by region and month end, the rule's `{clauses}` added.
        CHANGES (ClassVar[str]): The price changes by provider and month.
        MONTH_ENDS (ClassVar[str]): The SQL expanding a row (`p`) into the month ends of its validity span, as
            `m.month_end` (a lateral join).
        USD_PER_UNIT (ClassVar[str]): The SQL of the US dollars of one unit of a row's currency at a month end (the
            latest rate on or before it, 1 for US dollars).
        database (Database): The open database.
        logger (Logger): The queries logger.

    Notes:
        - A row counts in every month whose last day falls in its validity span (`valid_from` to `valid_to`): the
          current rows in the months since their start, the closed ones in the months they spanned.
        - Every statement is a class attribute: the methods only bind their parameters.
        - The table is read once per series: its rows of the kind asked are expanded into their month ends, then
          grouped. Medians are taken in the database, never over rows held in memory.
        - Prices are converted to US dollars with the exchange rate of the month end (`fx_rates`, FRED). A currency
          without rate is left out.
    """

    MONTH_ENDS: ClassVar[str] = (
        "CROSS JOIN LATERAL (SELECT (date_trunc('month', g) + interval '1 month - 1 day')::date AS month_end "
        "FROM generate_series(date_trunc('month', p.valid_from), date_trunc('month', coalesce(p.valid_to, now()) "
        "- interval '1 day'), interval '1 month') AS g) AS m"
    )
    USD_PER_UNIT: ClassVar[str] = (
        "CASE WHEN p.currency = 'USD' THEN 1 ELSE (SELECT f.usd_per_unit FROM fx_rates AS f WHERE f.currency = "
        "p.currency AND f.day <= m.month_end ORDER BY f.day DESC LIMIT 1) END"
    )
    SERIAL: ClassVar[str] = "SET LOCAL max_parallel_workers_per_gather = 0"
    COMPUTE_ROWS: ClassVar[str] = (
        "p.vcpu > 0 AND p.unit = 'hour' AND p.model = 'on-demand' AND p.price > 0 "
        "AND (p.os IS NULL OR lower(p.os) = ANY(:systems)) AND NOT p.service ILIKE ANY(:excluded) "
        "AND (p.provider <> 'amazon-web-services' OR "
        "(coalesce(p.attributes ->> 'operation', p.attributes ->> 'Operation') = 'RunInstances' "
        "AND coalesce(p.attributes ->> 'Tenancy', 'Shared') = 'Shared'))"
    )
    COMPUTE: ClassVar[str] = (
        "SELECT p.provider, m.month_end, 'USD', percentile_cont(0.5) WITHIN GROUP "
        "(ORDER BY p.price / p.vcpu * (" + USD_PER_UNIT + ")), count(*) FROM service_prices AS p " + MONTH_ENDS + " "
        "WHERE " + COMPUTE_ROWS + " AND m.month_end >= :since AND (NOT p.provider = ANY(:limited) "
        "OR p.provider || '|' || p.region = ANY(:regions)) "
        "AND (" + USD_PER_UNIT + ") IS NOT NULL GROUP BY p.provider, m.month_end ORDER BY 1, 2"
    )
    COMPUTE_REGIONS: ClassVar[str] = (
        "SELECT p.provider, p.region, count(*) FROM service_prices AS p WHERE p.valid_to IS NULL "
        "AND p.region IS NOT NULL AND " + COMPUTE_ROWS + " GROUP BY 1, 2 ORDER BY 1, 3 DESC, 2"
    )
    EGRESS_ATTRIBUTE: ClassVar[str] = (
        "AND p.attributes ->> (CAST(:attributes AS text[]))[{index}] ILIKE (CAST(:patterns AS text[]))[{index}]"
    )
    EGRESS: ClassVar[str] = (
        "WITH rows AS (SELECT p.region, m.month_end, p.tier_start, p.price * (" + USD_PER_UNIT + ") AS usd "
        "FROM service_prices AS p " + MONTH_ENDS + " WHERE p.provider = :provider "
        "AND p.service ILIKE ANY(:services) AND p.unit IN ('gib', 'gb') AND p.price > 0 "
        "AND m.month_end >= :since {clauses}), first AS (SELECT region, month_end, min(tier_start) AS tier "
        "FROM rows GROUP BY 1, 2) SELECT r.region, r.month_end, percentile_cont(0.5) WITHIN GROUP (ORDER BY r.usd) "
        "FROM rows AS r JOIN first AS f ON f.region = r.region AND f.month_end = r.month_end "
        "AND f.tier IS NOT DISTINCT FROM r.tier_start WHERE r.usd IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2"
    )
    CHANGES: ClassVar[str] = (
        "WITH steps AS (SELECT provider, valid_from, price, lag(price) OVER w AS before, lag(valid_to) OVER w "
        "AS ended FROM service_prices WINDOW w AS (PARTITION BY provider, sku_key ORDER BY valid_from)) "
        "SELECT provider, date_trunc('month', valid_from)::date, count(*) FILTER (WHERE price > before), "
        "count(*) FILTER (WHERE price < before), percentile_cont(0.5) WITHIN GROUP "
        "(ORDER BY price / before - 1) FROM steps WHERE before > 0 AND price IS NOT NULL AND price <> before "
        "AND ended = valid_from AND valid_from >= :since GROUP BY 1, 2 ORDER BY 1, 2"
    )

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the queries.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The queries logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database

    ############################
    # Internal Helpers Methods #
    ############################

    def _day(self, value: SeriesValue) -> date:
        """Read a day of a row.

        Args:
            value (SeriesValue): The value.

        Returns:
            date: The day.
        """
        return value if isinstance(value, date) else date.fromisoformat(str(value))

    def _number(self, value: SeriesValue) -> Decimal:
        """Read a number of a row.

        Args:
            value (SeriesValue): The value.

        Returns:
            Decimal: The number, zero when missing.
        """
        return Decimal(str(value)) if value is not None and not isinstance(value, date) else Decimal(0)

    async def _rows(self, statement: str, parameters: SqlParameters, what: str) -> List[SeriesRow]:
        """Run a series statement.

        Args:
            statement (str): The SQL.
            parameters (SqlParameters): Its parameters.
            what (str): What is read, for the logs and errors.

        Returns:
            List[SeriesRow]: The rows.

        Raises:
            StorageReadError: If they cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                await connection.execute(text(self.SERIAL))
                return [tuple(row) for row in (await connection.execute(text(statement), parameters)).all()]
        except SQLAlchemyError as e:
            self.logger.error("The %s cannot be read: %s", what, e)
            raise StorageReadError(what, str(e)) from e

    ############################
    # Publicly Exposed Methods #
    ############################

    async def compute(
        self, systems: Sequence[str], excluded: Sequence[str], regions: Sequence[str], since: date
    ) -> List[MonthlyMedian]:
        """Read the median on-demand price of one vCPU-hour of a plain virtual machine, by provider and month end.

        Args:
            systems (Sequence[str]): The operating systems kept (lower case), a row without system kept too.
            excluded (Sequence[str]): The service name patterns left out (`ILIKE`): dedicated servers, bare metal.
            regions (Sequence[str]): `provider|region` pairs: a provider named in one keeps only its named regions.
            since (date): The first month end read.

        Returns:
            List[MonthlyMedian]: Per provider and month end: the provider, the month end, `USD`, the median price
                of a vCPU-hour in US dollars, and the machines priced.

        Notes:
            AWS rows are kept only for the `RunInstances` operation and a shared (or unstated) tenancy: no database
            engine, no dedicated host, no reservation accounting line.
        """
        rows = await self._rows(
            self.COMPUTE,
            ComputePriceParameters(
                systems=[system.lower() for system in systems],
                excluded=list(excluded),
                regions=list(regions),
                limited=sorted({pair.split("|")[0] for pair in regions}),
                since=since,
            ),
            "compute prices",
        )
        self.logger.info("Compute price medians read: %d provider months.", len(rows))
        return [
            (str(row[0]), self._day(row[1]), str(row[2]), self._number(row[3]), int(self._number(row[4])))
            for row in rows
        ]

    async def compute_regions(self, systems: Sequence[str], excluded: Sequence[str]) -> List[Tuple[str, str, int]]:
        """List the regions of the current compute prices of each provider (those the compute series can keep).

        Args:
            systems (Sequence[str]): The operating systems kept (lower case), a row without system kept too.
            excluded (Sequence[str]): The service name patterns left out (`ILIKE`).

        Returns:
            List[Tuple[str, str, int]]: The provider, the region and its machines priced, by provider, the most priced
                region first.
        """
        rows = await self._rows(
            self.COMPUTE_REGIONS,
            ComputeRegionParameters(systems=[system.lower() for system in systems], excluded=list(excluded)),
            "compute regions",
        )
        self.logger.info("Compute regions read: %d regions.", len(rows))
        return [(str(row[0]), str(row[1]), int(self._number(row[2]))) for row in rows]

    async def egress(
        self, provider: str, services: Sequence[str], attributes: Dict[str, str], since: date
    ) -> List[Tuple[str, date, Decimal]]:
        """Read the first paid tier of internet egress of a provider, per region and month end, in US dollars per GiB.

        Args:
            provider (str): The provider.
            services (Sequence[str]): The service name patterns of its egress rows (`ILIKE`).
            attributes (Dict[str, str]): The attribute patterns its egress rows must match (`ILIKE`), by attribute.
            since (date): The first month end read.

        Returns:
            List[Tuple[str, date, Decimal]]: The region, the month end and the median price of its lowest paid tier.

        Notes:
            - The attributes and their patterns are bound as two arrays read by position: the n-th attribute of a
              row must match the n-th pattern.
        """
        clauses = " ".join(self.EGRESS_ATTRIBUTE.format(index=index) for index in range(1, len(attributes) + 1))
        parameters = EgressPriceParameters(
            provider=provider,
            services=list(services),
            since=since,
            attributes=list(attributes),
            patterns=list(attributes.values()),
        )
        rows = await self._rows(self.EGRESS.format(clauses=clauses), parameters, f"egress prices of {provider}")
        self.logger.debug("Egress prices of %s read: %d region months.", provider, len(rows))
        return [(str(row[0]), self._day(row[1]), self._number(row[2])) for row in rows]

    async def changes(self, since: date) -> List[ChangeCount]:
        """Count the price changes by provider and month: a row followed by a row of the same key with another price.

        Args:
            since (date): The first month read.

        Returns:
            List[ChangeCount]: Per provider and month (its first day): the increases, the decreases, and the median
                relative change of the changed prices.
        """
        rows = await self._rows(self.CHANGES, PriceChangeParameters(since=since), "price changes")
        self.logger.info("Price changes counted: %d provider months.", len(rows))
        return [
            (
                str(row[0]),
                self._day(row[1]),
                int(self._number(row[2])),
                int(self._number(row[3])),
                float(self._number(row[4])) if row[4] is not None else None,
            )
            for row in rows
        ]
