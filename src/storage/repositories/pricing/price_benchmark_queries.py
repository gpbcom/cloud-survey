from __future__ import annotations

# Standard Library Imports.
import time
from datetime import date, datetime
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple, Union

# Third Party Imports.
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from storage.engine.database import Database
from storage.exception import StorageReadError
from storage.internals.statements.sql_parameters import SqlParameters
from storage.repositories.internals.keys.provider_parameters import ProviderParameters
from storage.repositories.pricing.internals.benchmark.instance_history_parameters import InstanceHistoryParameters
from storage.repositories.pricing.internals.benchmark.instance_parameters import InstanceParameters
from storage.repositories.pricing.internals.benchmark.product_name_parameters import ProductNameParameters
from storage.repositories.pricing.internals.benchmark.storage_series_parameters import StorageSeriesParameters

type BenchmarkValue = Optional[Union[str, int, Decimal, date]]
type BenchmarkRow = Tuple[BenchmarkValue, ...]
type InstancePrice = Tuple[str, str, Decimal, str, str, str, str]
type ComponentPrice = Tuple[str, str, str, Decimal, str, str, str]
type MonthPrice = Tuple[date, Decimal]
type InstanceSpan = Tuple[str, str, Decimal, str, str, str, str, datetime, Optional[datetime]]


class PriceBenchmarkQueries:
    """Read the stored prices the outside price sources are benchmarked against.

    Attributes:
        TIMEOUT (ClassVar[str]): The statement bounding the time of a query.
        INSTANCE_COLUMNS (ClassVar[str]): The columns of an instance price: its type, region, price per hour,
            currency, key, source kind and label (the attributes `:label_keys` joined).
        INSTANCE_FILTER (ClassVar[str]): The on-demand hourly instance prices of `:provider`, of the systems `:os`
            (every one when empty), with the attribute values `:required` (a JSON object) and none of the attributes
            `:absent` (but as `NA`).
        INSTANCES (ClassVar[str]): The current prices of `INSTANCE_FILTER`.
        INSTANCE_HISTORY (ClassVar[str]): Every price of `INSTANCE_FILTER`, current or closed, in the regions
            `:regions` and of the instance types `:items` (every one when empty), with its validity, oldest first.
        COMPONENTS (ClassVar[str]): The current on-demand core-hour and memory GiB-hour prices of the machine
            families of `:provider` (Google Compute Engine: `N2 Instance Core running in ...`, `N2D AMD Instance
            Ram running in ...`, sole-tenancy components left out).
        FX (ClassVar[str]): The latest US dollars per unit of each currency.
        PRODUCT (ClassVar[str]): The catalogue service of `:provider` named `:product`.
        LABEL (ClassVar[str]): The label of a price `sp` matched by a storage series pattern: its usage type,
            description, product, meter, row and column texts joined by ` | `.
        STORAGE_SERIES (ClassVar[str]): The median price of a storage item at each month end from `:since` to
            `:until`, over every source kind (live, archived list and archived page prices), first tier only.
        database (Database): The open database.
        timeout_s (int): The longest a query may run.
        logger (Logger): The queries logger.

    Notes:
        - `INSTANCES` reads `ix_service_prices_unit` (unit, model, provider): there is no index on the instance type.
          The labels are matched against the patterns of the configuration in Python (PostgreSQL regular expressions
          have no Python word boundary).
        - A machine component's family is the first word of its description, lower-cased (`n2`, `e2`).
        - Every statement is a class attribute: the methods only bind their parameters.
    """

    TIMEOUT: ClassVar[str] = "SET LOCAL statement_timeout = {milliseconds}"
    INSTANCE_COLUMNS: ClassVar[str] = (
        "SELECT sp.instance_type, sp.region, sp.price / sp.unit_factor, sp.currency, sp.sku_key, sp.source_kind, "
        "coalesce((SELECT string_agg(sp.attributes ->> k.key, ' ') FROM unnest(CAST(:label_keys AS text[])) "
        "AS k(key)), '')"
    )
    INSTANCE_FILTER: ClassVar[str] = (
        "sp.unit = 'hour' AND sp.model = 'on-demand' AND sp.provider = :provider AND sp.instance_type IS NOT NULL "
        "AND sp.price > 0 AND sp.unit_factor > 0 "
        "AND (cardinality(CAST(:os AS text[])) = 0 OR sp.os = ANY(CAST(:os AS text[]))) "
        "AND sp.attributes @> CAST(:required AS jsonb) AND NOT EXISTS (SELECT 1 FROM "
        "unnest(CAST(:absent AS text[])) AS a(key) WHERE coalesce(sp.attributes ->> a.key, 'NA') <> 'NA')"
    )
    INSTANCES: ClassVar[str] = (
        INSTANCE_COLUMNS + " FROM service_prices AS sp WHERE " + INSTANCE_FILTER + " AND sp.valid_to IS NULL"
    )
    INSTANCE_HISTORY: ClassVar[str] = (
        INSTANCE_COLUMNS + ", sp.valid_from, sp.valid_to FROM service_prices AS sp WHERE " + INSTANCE_FILTER + " "
        "AND sp.region = ANY(CAST(:regions AS text[])) "
        "AND (cardinality(CAST(:items AS text[])) = 0 OR sp.instance_type = ANY(CAST(:items AS text[]))) "
        "ORDER BY sp.valid_from"
    )
    COMPONENTS: ClassVar[str] = (
        "SELECT lower(substring(sp.attributes ->> 'description' FROM '^([A-Za-z0-9]+) ')), "
        "CASE WHEN sp.attributes ->> 'description' ~ ' Instance Core running in ' THEN 'core' ELSE 'ram' END, "
        "sp.region, sp.price / sp.unit_factor, sp.currency, sp.sku_key, sp.source_kind FROM service_prices AS sp "
        "WHERE sp.unit IN ('hour', 'gib-hour') AND sp.model = 'on-demand' AND sp.provider = :provider "
        "AND sp.valid_to IS NULL AND sp.price > 0 AND sp.unit_factor > 0 "
        "AND sp.attributes ->> 'description' ~ '^[A-Za-z0-9]+ (AMD |Arm |Predefined )?Instance (Core|Ram) running in '"
    )
    FX: ClassVar[str] = "SELECT DISTINCT ON (currency) currency, usd_per_unit FROM fx_rates ORDER BY currency, day DESC"
    PRODUCT: ClassVar[str] = (
        "SELECT id FROM products WHERE provider = :provider AND name = :product AND deleted_at IS NULL "
        "ORDER BY id LIMIT 1"
    )
    LABEL: ClassVar[str] = (
        "concat_ws(' | ', nullif(sp.attributes ->> 'usageType', ''), nullif(sp.attributes ->> 'PriceDescription', ''), "
        "nullif(sp.attributes ->> 'productName', ''), nullif(sp.attributes ->> 'meterName', ''), "
        "nullif(sp.attributes ->> 'description', ''), nullif(sp.attributes ->> 'row', ''), "
        "nullif(sp.attributes ->> 'column', ''))"
    )
    STORAGE_SERIES: ClassVar[str] = (
        "WITH months AS (SELECT (date_trunc('month', d) + interval '1 month - 1 day')::date AS month_end "
        "FROM generate_series(CAST(:since AS date), CAST(:until AS date), interval '1 month') AS d), "
        "items AS (SELECT sp.price / sp.unit_factor AS price, sp.valid_from, sp.valid_to FROM service_prices AS sp "
        "WHERE sp.provider = :provider AND sp.service = ANY(CAST(:services AS text[])) "
        "AND sp.region = ANY(CAST(:regions AS text[])) AND sp.unit = ANY(CAST(:units AS text[])) "
        "AND sp.currency = 'USD' AND sp.price > 0 AND sp.unit_factor > 0 AND coalesce(sp.tier_start, 0) = 0 "
        "AND " + LABEL + " ~ :pattern) "
        "SELECT m.month_end, CAST(percentile_cont(0.5) WITHIN GROUP (ORDER BY i.price) AS numeric) FROM months AS m "
        "JOIN items AS i ON i.valid_from::date <= m.month_end "
        "AND (i.valid_to IS NULL OR i.valid_to::date > m.month_end) "
        "GROUP BY m.month_end ORDER BY m.month_end"
    )

    def __init__(self, database: Database, timeout_s: int = 300, logger: Optional[Logger] = None) -> None:
        """Initialize the queries.

        Args:
            database (Database): The open database.
            timeout_s (int): The longest a query may run.
            logger (Optional[Logger]): The queries logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.timeout_s = timeout_s
        self.logger.debug("Price benchmark queries ready (%d s allowed per query).", timeout_s)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _rows(self, statement: str, parameters: Optional[SqlParameters], what: str) -> List[BenchmarkRow]:
        """Run a read query within the time allowed.

        Args:
            statement (str): The SQL (a class attribute).
            parameters (Optional[SqlParameters]): Its parameters.
            what (str): What is read, for the logs and errors.

        Returns:
            List[BenchmarkRow]: The rows.

        Raises:
            StorageReadError: If they cannot be read (or the query runs too long).
        """
        self.logger.debug("Reading the %s.", what)
        started = time.monotonic()
        try:
            async with self.database.connect() as connection:
                await connection.execute(text(self.TIMEOUT.format(milliseconds=self.timeout_s * 1000)))
                result = await connection.execute(text(statement), parameters or {})
                rows = [tuple(row) for row in result.all()]
        except SQLAlchemyError as e:
            self.logger.error("The %s cannot be read: %s", what, e)
            raise StorageReadError(what, str(e)) from e
        elapsed = time.monotonic() - started
        self.logger.debug("%d %s read in %.1f s.", len(rows), what, elapsed)
        if elapsed > self.timeout_s / 2:
            self.logger.warning("Reading the %s took %.0f s, over half the time allowed.", what, elapsed)
        return rows

    ############################
    # Publicly Exposed Methods #
    ############################

    async def instances(self, parameters: InstanceParameters) -> List[InstancePrice]:
        """Read the stored current on-demand hourly instance prices of a provider.

        Args:
            parameters (InstanceParameters): The provider, and which of its prices are kept.

        Returns:
            List[InstancePrice]: Each price's instance type, region, price per hour, currency, key, source kind and
                label.

        Raises:
            StorageReadError: If they cannot be read.
        """
        rows = await self._rows(self.INSTANCES, parameters, f"{parameters['provider']} instance prices")
        if not rows:
            self.logger.warning(
                "No current on-demand instance price of %s matches the filters.", parameters["provider"]
            )
        self.logger.info("%d current on-demand instance prices of %s read.", len(rows), parameters["provider"])
        return [
            (str(row[0]), str(row[1]), Decimal(str(row[2])), str(row[3]), str(row[4]), str(row[5]), str(row[6]))
            for row in rows
        ]

    async def instance_history(self, parameters: InstanceHistoryParameters) -> List[InstanceSpan]:
        """Read every stored on-demand hourly instance price of some regions, current or closed.

        Args:
            parameters (InstanceHistoryParameters): The provider, which of its prices are kept, the regions and the
                instance types.

        Returns:
            List[InstanceSpan]: Each price's instance type, region, price per hour, currency, key, source kind, label,
                start and end (`None` while current), oldest first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug(
            "Reading the %s instance price history of %d regions and %d instance types.",
            parameters["provider"],
            len(parameters["regions"]),
            len(parameters["items"]),
        )
        rows = await self._rows(self.INSTANCE_HISTORY, parameters, f"{parameters['provider']} instance price history")
        if not rows:
            self.logger.warning(
                "No stored %s instance price history in %s.", parameters["provider"], parameters["regions"]
            )
        spans: List[InstanceSpan] = [
            (
                str(row[0]),
                str(row[1]),
                Decimal(str(row[2])),
                str(row[3]),
                str(row[4]),
                str(row[5]),
                str(row[6]),
                row[7],
                row[8] if isinstance(row[8], datetime) else None,
            )
            for row in rows
            if isinstance(row[7], datetime)
        ]
        self.logger.info(
            "%d %s instance prices read over time (%d still current).",
            len(spans),
            parameters["provider"],
            sum(1 for span in spans if span[8] is None),
        )
        return spans

    async def components(self, provider: str) -> List[ComponentPrice]:
        """Read the stored current on-demand core and memory prices of the machine families of a provider.

        Args:
            provider (str): The provider (Google Compute Engine prices its machines by component).

        Returns:
            List[ComponentPrice]: Each price's family, component (`core` or `ram`), region, price, currency, key and
                source kind.

        Raises:
            StorageReadError: If they cannot be read.
        """
        rows = await self._rows(
            self.COMPONENTS, ProviderParameters(provider=provider), f"{provider} machine components"
        )
        unnamed = sum(1 for row in rows if not row[0])
        if unnamed:
            self.logger.warning("%d %s machine component prices have no family and are left out.", unnamed, provider)
        self.logger.info("%d current machine component prices of %s read.", len(rows), provider)
        return [
            (str(row[0]), str(row[1]), str(row[2]), Decimal(str(row[3])), str(row[4]), str(row[5]), str(row[6]))
            for row in rows
            if row[0]
        ]

    async def fx(self) -> Dict[str, Decimal]:
        """Read the latest exchange rate of each currency.

        Returns:
            Dict[str, Decimal]: The US dollars per unit of each currency (US dollars included, at 1).

        Raises:
            StorageReadError: If they cannot be read.
        """
        rates = {str(row[0]): Decimal(str(row[1])) for row in await self._rows(self.FX, None, "exchange rates")}
        if not rates:
            self.logger.warning("No exchange rate stored: only prices in the same currency are compared.")
        rates["USD"] = Decimal(1)
        self.logger.debug("%d exchange rates read.", len(rates))
        return rates

    async def product(self, provider: str, name: str) -> Optional[int]:
        """Find a catalogue service of a provider by its name.

        Args:
            provider (str): The provider.
            name (str): The service's name.

        Returns:
            Optional[int]: The service, `None` when the catalogue has none of that name.

        Raises:
            StorageReadError: If it cannot be read.
        """
        rows = await self._rows(self.PRODUCT, ProductNameParameters(provider=provider, product=name), "service")
        if not rows:
            self.logger.warning("No %s service named %r in the catalogue.", provider, name)
            return None
        return int(str(rows[0][0]))

    async def storage_series(self, parameters: StorageSeriesParameters) -> List[MonthPrice]:
        """Read the monthly stored price of a storage item over time.

        Args:
            parameters (StorageSeriesParameters): The item's provider, services, regions, units, label pattern and
                months.

        Returns:
            List[MonthPrice]: Each month end with a price and the median price then, oldest first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        rows = await self._rows(self.STORAGE_SERIES, parameters, f"{parameters['provider']} storage series")
        if not rows:
            self.logger.warning("No stored price of the %s storage series matches.", parameters["provider"])
        return [(month, Decimal(str(price))) for month, price, *_ in rows if isinstance(month, date)]
