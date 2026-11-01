from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from storage.engine.database import Database
from storage.exception import StorageReadError
from storage.repositories.prices.analysis.price_analysis_queries import PriceAnalysisQueries
from storage.repositories.prices.links.price_link_repository import PriceLinkRepository
from storage.repositories.pricing.internals.profiles.concept_scope_parameters import ConceptScopeParameters
from storage.repositories.pricing.internals.profiles.item_cost_parameters import ItemCostParameters
from storage.repositories.pricing.price_series_queries import PriceSeriesQueries

type ItemCost = Tuple[str, date, Decimal]


class ProfileCostQueries:
    """Read the monthly cheapest price of the items of a usage profile at each provider, over the stored history.

    Attributes:
        TIMEOUT (ClassVar[str]): The statement setting the longest a query may run (`{milliseconds}`).
        SERIAL (ClassVar[str]): The statement keeping a query on one worker (within the resource caps).
        CONCEPT_PRODUCTS (ClassVar[str]): The products of the concept named `:concept` at `:providers`.
        CANDIDATE (ClassVar[str]): The SQL condition of a candidate price (`sp`) of an item.
        CONVERSIONS (ClassVar[str]): The units read and their factors, opening the cost statements.
        COST (ClassVar[str]): Per provider and month end, the cheapest price in US dollars per unit of the item among
            the history of the provider's `:cheapest` cheapest current `candidates`.
        LINKED_COST (ClassVar[str]): `COST` of the candidates found from the concept's products `:products` (linked
            by their service, or by their row): the fastest for a concept of few prices.
        SCANNED_COST (ClassVar[str]): `COST` of the candidates found by scanning the current prices of `:providers`
            in the units and models read, kept when they price `:products` (every price when empty): the fastest
            for a compute item, whose typed minimums narrow the scan.
        timeout_s (int): The longest a query may run, in seconds.
        database (Database): The open database.
        logger (Logger): The queries logger.

    Notes:
        - The candidates of an item are those of the workload costing (`WorkloadCoster`): the prices of its
          concept's products (else of its family), in its unit or one converted to it, its pricing model and term,
          its typed minimums met and its operating system contained, the first tier only (`tier_start = 0`).
        - The cheapest current candidates of each provider are followed back through their keys: the past cost is
          that of the machines still sold (a machine retired since is not read).
        - Every statement is a class attribute: the methods only bind their parameters.
    """

    TIMEOUT: ClassVar[str] = "SET LOCAL statement_timeout = {milliseconds}"
    SERIAL: ClassVar[str] = "SET LOCAL max_parallel_workers_per_gather = 0"
    CONCEPT_PRODUCTS: ClassVar[str] = PriceAnalysisQueries.NAMED_CONCEPT_PRODUCTS.replace(
        "p.provider = :provider", "p.provider = ANY(CAST(:providers AS text[]))"
    )
    CANDIDATE: ClassVar[str] = (
        "sp.price > 0 AND sp.unit_factor > 0 AND sp.tier_start = 0 AND sp.model = ANY(CAST(:models AS text[])) "
        "AND sp.term = :term AND (CAST(:family AS text) IS NULL OR lower(sp.family) = lower(CAST(:family AS text))) "
        "AND (CAST(:vcpu AS numeric) IS NULL OR sp.vcpu >= CAST(:vcpu AS numeric)) "
        "AND (CAST(:memory_gib AS numeric) IS NULL OR sp.memory_gib >= CAST(:memory_gib AS numeric)) "
        "AND (CAST(:storage_gib AS numeric) IS NULL OR sp.storage_gib >= CAST(:storage_gib AS numeric)) "
        "AND (CAST(:os AS text) IS NULL OR sp.os IS NULL OR sp.os ILIKE CAST(:os AS text)) "
        "AND (cardinality(CAST(:regions AS text[])) = 0 OR sp.region = ANY(CAST(:regions AS text[])) "
        "OR sp.region = 'global')"
    )
    CONVERSIONS: ClassVar[str] = (
        "WITH conversions AS (SELECT * FROM unnest(CAST(:units AS text[]), CAST(:factors AS numeric[])) "
        "AS c(unit, factor)), "
    )
    COST: ClassVar[str] = (
        "keys AS (SELECT provider, sku_key FROM (SELECT provider, sku_key, row_number() OVER (PARTITION BY provider "
        "ORDER BY price) AS rank FROM candidates) AS ranked WHERE rank <= :cheapest) "
        "SELECT p.provider, m.month_end, min(p.price / p.unit_factor * c.factor * "
        + PriceSeriesQueries.USD_PER_UNIT
        + ") FROM keys AS k JOIN service_prices AS p ON p.provider = k.provider AND p.sku_key = k.sku_key "
        "JOIN conversions AS c ON c.unit = p.unit " + PriceSeriesQueries.MONTH_ENDS + " "
        "WHERE p.price > 0 AND p.unit_factor > 0 AND p.tier_start = 0 AND m.month_end >= :since "
        "GROUP BY 1, 2 ORDER BY 1, 2"
    )
    LINKED_COST: ClassVar[str] = (
        CONVERSIONS + "candidates AS (SELECT sp.provider, sp.sku_key, sp.price / sp.unit_factor * c.factor AS price "
        "FROM price_links AS pl JOIN service_prices AS sp ON " + PriceLinkRepository.PRICE_KEY + " "
        "JOIN conversions AS c ON c.unit = sp.unit WHERE pl.product_id = ANY(CAST(:products AS bigint[])) "
        "AND " + CANDIDATE + " UNION ALL "
        "SELECT sp.provider, sp.sku_key, sp.price / sp.unit_factor * c.factor FROM service_prices AS sp "
        "JOIN conversions AS c ON c.unit = sp.unit WHERE sp.product_id = ANY(CAST(:products AS bigint[])) "
        "AND sp.valid_to IS NULL AND " + CANDIDATE + "), " + COST
    )
    SCANNED_COST: ClassVar[str] = (
        CONVERSIONS + "candidates AS (SELECT sp.provider, sp.sku_key, sp.price / sp.unit_factor * c.factor AS price "
        "FROM service_prices AS sp JOIN conversions AS c ON c.unit = sp.unit WHERE sp.valid_to IS NULL "
        "AND sp.provider = ANY(CAST(:providers AS text[])) AND (cardinality(CAST(:products AS bigint[])) = 0 OR "
        + PriceLinkRepository.LINKED_FILTER
        + ") AND "
        + CANDIDATE
        + "), "
        + COST
    )

    def __init__(self, database: Database, timeout_s: int = 180, logger: Optional[Logger] = None) -> None:
        """Initialize the queries.

        Args:
            database (Database): The open database.
            timeout_s (int): The longest a query may run, in seconds.
            logger (Optional[Logger]): The queries logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.timeout_s = max(1, int(timeout_s))

    ############################
    # Publicly Exposed Methods #
    ############################

    async def concept_products(self, concept: str, providers: List[str]) -> List[int]:
        """List the products of a concept at some providers.

        Args:
            concept (str): The concept's name (its case ignored).
            providers (List[str]): The providers.

        Returns:
            List[int]: The products, the excluded members left out.

        Raises:
            StorageReadError: If they cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                rows = (
                    await connection.execute(
                        text(self.CONCEPT_PRODUCTS),
                        ConceptScopeParameters(concept=concept, providers=list(providers)),
                    )
                ).all()
        except SQLAlchemyError as e:
            self.logger.error("The products of the concept %r cannot be read: %s", concept, e)
            raise StorageReadError("concept products", str(e)) from e
        if not rows:
            self.logger.warning("The concept %r has no product at %d providers.", concept, len(providers))
        return [int(row[0]) for row in rows]

    async def item_costs(self, parameters: ItemCostParameters, scanned: bool) -> List[ItemCost]:
        """Read the monthly cheapest price of an item at some providers.

        Args:
            parameters (ItemCostParameters): The item's candidates and the first month.
            scanned (bool): Whether the candidates are found by a scan of the current prices (a compute item, or an
                item without concept) rather than from the concept's products.

        Returns:
            List[ItemCost]: Each provider, month end and cheapest price in US dollars per unit of the item,
                oldest first.

        Raises:
            StorageReadError: If they cannot be read (or the query runs too long).
        """
        try:
            async with self.database.connect() as connection:
                await connection.execute(text(self.TIMEOUT.format(milliseconds=self.timeout_s * 1000)))
                await connection.execute(text(self.SERIAL))
                statement = self.SCANNED_COST if scanned else self.LINKED_COST
                rows = (await connection.execute(text(statement), parameters)).all()
        except SQLAlchemyError as e:
            self.logger.error("The monthly item costs cannot be read: %s", e)
            raise StorageReadError("monthly item costs", str(e)) from e
        costs: List[ItemCost] = [
            (
                str(row[0]),
                row[1] if isinstance(row[1], date) else date.fromisoformat(str(row[1])),
                Decimal(str(row[2])),
            )
            for row in rows
            if row[2] is not None
        ]
        if len(costs) < len(rows):
            self.logger.warning("%d monthly item costs without exchange rate left out.", len(rows) - len(costs))
        self.logger.info("%d monthly item costs read over %d providers.", len(costs), len(parameters["providers"]))
        return costs
