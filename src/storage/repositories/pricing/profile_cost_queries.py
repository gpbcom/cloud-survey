from __future__ import annotations

# Standard Library Imports.
from datetime import date, datetime
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple, Union

# Third Party Imports.
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from storage.engine.database import Database
from storage.exception import StorageReadError
from storage.repositories.prices.analysis.price_analysis_queries import PriceAnalysisQueries
from storage.repositories.prices.links.price_link_repository import PriceLinkRepository
from storage.repositories.pricing.internals.catalog.provider_scope_parameters import ProviderScopeParameters
from storage.repositories.pricing.internals.profiles.concept_scope_parameters import ConceptScopeParameters
from storage.repositories.pricing.internals.profiles.item_cost_parameters import ItemCostParameters
from storage.repositories.pricing.internals.profiles.offer_candidate_parameters import OfferCandidateParameters
from storage.repositories.pricing.internals.profiles.offer_row import OfferRow
from storage.repositories.pricing.price_series_queries import PriceSeriesQueries

type CostValue = Optional[Union[str, date, datetime, Decimal]]
type ItemCost = Tuple[str, date, Decimal]
type ItemRegionCost = Tuple[str, str, date, Decimal]
type ConceptProduct = Tuple[str, str, Optional[date]]
type StoredRegion = Tuple[str, str, int]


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
        REGIONAL_LINKED_COST (ClassVar[str]): `LINKED_COST` per region: the cheapest candidates of each provider and
            region, the cost of each provider, region and month end.
        REGIONAL_SCANNED_COST (ClassVar[str]): `SCANNED_COST` per region.
        STORED_REGIONS (ClassVar[str]): The regions of the current prices of `:providers` and their prices, the most
            priced first (`global` for a price of every region).
        TERM_HOURS (ClassVar[str]): The hours of each commitment term (a `CASE` on the term).
        UPFRONT_RATE (ClassVar[str]): The rate code of AWS's upfront fee rows.
        ARM_PATTERN (ClassVar[str]): The ARM processors named in a price's attributes.
        BYOL_PATTERN (ClassVar[str]): A bring-your-own-licence price named in its attributes.
        ARCHIVE_PATTERN (ClassVar[str]): The archive and cold storage classes.
        INFREQUENT_PATTERN (ClassVar[str]): The infrequent-access storage classes.
        OFFER_CANDIDATES (ClassVar[str]): The current offers an item may use, matched by capability: a price of a
            product of the item's concept (by its row or its service), of a product in one of the concept's taxonomy
            categories, or (at a provider without product of the concept) of one of its price families, in a unit
            converted to the item's, its pricing models and terms, minimums and operating system met, the
            `:cheapest` cheapest per provider, region, model, payment option, architecture, licence and storage
            class. A partial or all upfront commitment is priced with its upfront fee (AWS: the row of the same SKU
            and offer term, rate code `UPFRONT_RATE`) spread over the hours of its term. ARM machines, own-licence
            prices (and an Azure Windows item's Linux price, Azure Hybrid Benefit) and infrequent or archive storage
            classes are read only when asked (`:arm`, `:byol`, `:storage_classes`). A dedicated host's price
            (AWS `Tenancy: Host`, a licence fee per host hour) is never an offer.
        CONCEPT_PRODUCT_NAMES (ClassVar[str]): The provider, name and launch (added date) of the products of the
            concept named `:concept` at `:providers` (the free tiers and the launch dates of a growth scenario).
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

    REGIONAL_LINKED_COST: ClassVar[str] = (
        LINKED_COST.replace("sp.provider, sp.sku_key,", "sp.provider, sp.region, sp.sku_key,")
        .replace(
            "SELECT provider, sku_key FROM (SELECT provider, sku_key, row_number() OVER (PARTITION BY provider ",
            "SELECT provider, region, sku_key FROM (SELECT provider, region, sku_key, row_number() OVER "
            "(PARTITION BY provider, region ",
        )
        .replace("SELECT p.provider, m.month_end,", "SELECT p.provider, p.region, m.month_end,")
        .replace("GROUP BY 1, 2 ORDER BY 1, 2", "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3")
    )
    REGIONAL_SCANNED_COST: ClassVar[str] = (
        SCANNED_COST.replace("sp.provider, sp.sku_key,", "sp.provider, sp.region, sp.sku_key,")
        .replace(
            "SELECT provider, sku_key FROM (SELECT provider, sku_key, row_number() OVER (PARTITION BY provider ",
            "SELECT provider, region, sku_key FROM (SELECT provider, region, sku_key, row_number() OVER "
            "(PARTITION BY provider, region ",
        )
        .replace("SELECT p.provider, m.month_end,", "SELECT p.provider, p.region, m.month_end,")
        .replace("GROUP BY 1, 2 ORDER BY 1, 2", "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3")
    )
    STORED_REGIONS: ClassVar[str] = (
        "SELECT provider, coalesce(region, 'global'), count(*) FROM service_prices WHERE valid_to IS NULL "
        "AND provider = ANY(CAST(:providers AS text[])) GROUP BY 1, 2 ORDER BY 1, 3 DESC"
    )
    TERM_HOURS: ClassVar[str] = (
        "WHEN '1m' THEN 730 WHEN '3m' THEN 2190 WHEN '6m' THEN 4380 WHEN '1y' THEN 8760 WHEN '2y' THEN 17520 "
        "WHEN '3y' THEN 26280 WHEN '4y' THEN 35040 WHEN '5y' THEN 43800 WHEN '6y' THEN 52560 WHEN '10y' THEN 87600"
    )
    UPFRONT_RATE: ClassVar[str] = "2TG2D8R56U"
    ARM_PATTERN: ClassVar[str] = "graviton|arm64|aarch64|ampere|cobalt|axion|kunpeng|yitian"
    BYOL_PATTERN: ClassVar[str] = "bring your own licen[cs]e|byol"
    ARCHIVE_PATTERN: ClassVar[str] = (
        "glacier|deep archive|archive|coldline|cold storage|\\mcold\\M|int-daa|int-aa-|archiveaccess|daastorage"
    )
    INFREQUENT_PATTERN: ClassVar[str] = (
        "infrequent|nearline|\\mcool\\M|standard-ia|one zone-ia|onezone_ia|standard_ia|int-ia-|int-aia|iastorage"
    )
    OFFER_CANDIDATES: ClassVar[str] = (
        CONVERSIONS + "members AS (SELECT p.id, p.service_categories FROM service_concepts AS sc "
        "JOIN concept_members AS cm ON cm.concept_id = sc.id JOIN products AS p ON p.id = cm.product_id "
        "WHERE CAST(:concept AS text) IS NOT NULL AND lower(sc.name) = lower(CAST(:concept AS text)) "
        "AND NOT cm.excluded AND p.deleted_at IS NULL), "
        "categories AS (SELECT DISTINCT unnest(service_categories) AS slug FROM members), "
        "covered AS (SELECT DISTINCT p.provider FROM members AS m JOIN products AS p ON p.id = m.id), "
        "families AS (SELECT DISTINCT lower(sp.family) AS family FROM service_prices AS sp "
        "WHERE sp.product_id IN (SELECT id FROM members) AND sp.valid_to IS NULL AND sp.family IS NOT NULL "
        "UNION SELECT lower(CAST(:family AS text)) WHERE CAST(:family AS text) IS NOT NULL), "
        "offers AS (SELECT sp.provider, coalesce(sp.region, 'global') AS region, sp.sku_key, sp.service, "
        "coalesce(sp.instance_type, sp.family, sp.service) AS offer, sp.vcpu, sp.memory_gib, sp.storage_gib, "
        "sp.model, sp.term, (sp.price / sp.unit_factor + coalesce(up.price, 0) / CASE sp.term "
        + TERM_HOURS
        + " ELSE 1 END) * c.factor * fx.rate AS usd, "
        "CASE WHEN sp.term = 'none' THEN '' ELSE coalesce(sp.attributes ->> 'PurchaseOption', '') END AS payment, "
        "coalesce(up.price, 0) * fx.rate AS upfront_usd, "
        "(sp.attributes::text ~* :arm_pattern OR (sp.provider = 'amazon-web-services' "
        "AND coalesce(sp.instance_type, '') ~ '^[a-z]+[0-9]+g[a-z]*\\.')) AS arm, "
        "(sp.attributes::text ~* :byol_pattern OR (sp.provider = 'microsoft-azure' AND CAST(:os AS text) ILIKE "
        "'%windows%' AND coalesce(sp.os, '') NOT ILIKE '%windows%')) AS byol, "
        "CASE WHEN concat_ws(' ', sp.service, sp.family, sp.attributes::text) ~* :archive_pattern THEN 'archive' "
        "WHEN concat_ws(' ', sp.service, sp.family, sp.attributes::text) ~* :infrequent_pattern THEN 'infrequent' "
        "ELSE 'frequent' END AS storage, "
        "coalesce(sp.attributes ->> 'description', sp.attributes ->> 'productName', sp.attributes ->> 'skuName', "
        "'') AS detail "
        "FROM service_prices AS sp JOIN conversions AS c ON c.unit = sp.unit "
        "LEFT JOIN products AS pr ON pr.id = sp.product_id "
        "LEFT JOIN service_prices AS up ON up.provider = sp.provider AND up.valid_to IS NULL "
        "AND up.unit = 'one-time' AND sp.attributes ->> 'PurchaseOption' IN ('Partial Upfront', 'All Upfront') "
        "AND up.sku_key = split_part(sp.sku_key, '.', 1) || '.' || split_part(sp.sku_key, '.', 2) || '.' "
        "|| :upfront_rate "
        "CROSS JOIN LATERAL (SELECT CASE WHEN sp.currency = 'USD' THEN 1 ELSE (SELECT f.usd_per_unit "
        "FROM fx_rates AS f WHERE f.currency = sp.currency ORDER BY f.day DESC LIMIT 1) END AS rate) AS fx "
        "WHERE sp.valid_to IS NULL AND sp.unit_factor > 0 AND sp.tier_start = 0 "
        "AND (sp.price > 0 OR sp.attributes ->> 'PurchaseOption' = 'All Upfront') "
        "AND coalesce(sp.attributes ->> 'Tenancy', '') <> 'Host' "
        "AND sp.attributes ->> 'component' IS NULL "
        "AND sp.provider = ANY(CAST(:providers AS text[])) AND sp.model = ANY(CAST(:models AS text[])) "
        "AND sp.term = ANY(CAST(:terms AS text[])) "
        "AND (CAST(:vcpu AS numeric) IS NULL OR sp.vcpu >= CAST(:vcpu AS numeric)) "
        "AND (CAST(:memory_gib AS numeric) IS NULL OR sp.memory_gib >= CAST(:memory_gib AS numeric)) "
        "AND (CAST(:storage_gib AS numeric) IS NULL OR sp.storage_gib >= CAST(:storage_gib AS numeric)) "
        "AND (CAST(:os AS text) IS NULL OR sp.os IS NULL OR sp.os ILIKE CAST(:os AS text) "
        "OR (CAST(:byol AS boolean) AND sp.provider = 'microsoft-azure' AND sp.os ILIKE '%linux%')) "
        "AND (cardinality(CAST(:regions AS text[])) = 0 OR sp.region = ANY(CAST(:regions AS text[])) "
        "OR sp.region = 'global') "
        "AND (sp.product_id IN (SELECT id FROM members) "
        "OR pr.service_categories && ARRAY(SELECT slug FROM categories) "
        "OR (lower(sp.family) IN (SELECT family FROM families) AND sp.provider NOT IN (SELECT provider FROM covered)) "
        "OR (sp.product_id IS NULL AND (sp.provider, sp.service, sp.source_url, "
        "coalesce(sp.attributes ->> 'productName', '')) IN (SELECT pl.provider, pl.service, pl.source_url, pl.detail "
        "FROM price_links AS pl WHERE pl.product_id IN (SELECT id FROM members))))), "
        "ranked AS (SELECT *, row_number() OVER (PARTITION BY provider, region, model, payment, arm, byol, storage "
        "ORDER BY usd) AS rank FROM offers WHERE usd IS NOT NULL AND (arm = false OR CAST(:arm AS boolean)) "
        "AND (byol = false OR CAST(:byol AS boolean)) AND storage = ANY(CAST(:storage_classes AS text[]))) "
        "SELECT provider, region, sku_key, service, offer, vcpu, memory_gib, storage_gib, model, term, usd, payment, "
        "upfront_usd, arm, byol, storage, detail FROM ranked WHERE rank <= :cheapest ORDER BY provider, region, usd"
    )
    CONCEPT_PRODUCT_NAMES: ClassVar[str] = (
        "SELECT p.provider, p.name, p.added_at FROM service_concepts AS sc "
        "JOIN concept_members AS cm ON cm.concept_id = sc.id JOIN products AS p ON p.id = cm.product_id "
        "WHERE lower(sc.name) = lower(:concept) AND p.provider = ANY(CAST(:providers AS text[])) "
        "AND NOT cm.excluded AND p.deleted_at IS NULL ORDER BY p.provider, p.added_at"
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
    # Internal Helpers Methods #
    ############################

    def _day(self, value: CostValue) -> date:
        """Read a day of a row.

        Args:
            value (CostValue): The day, as the driver returns it (a date, a moment or its text).

        Returns:
            date: The day.

        Raises:
            StorageReadError: If the row holds no day.
        """
        if value is None:
            self.logger.error("A monthly item cost row holds no month.")
            raise StorageReadError("monthly item costs", "a cost row holds no month")
        if isinstance(value, datetime):
            return value.date()
        return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])

    async def _rows(self, statement: str, parameters: ItemCostParameters) -> List[Tuple[CostValue, ...]]:
        """Run a cost statement, within the time limit and on one worker.

        Args:
            statement (str): The statement.
            parameters (ItemCostParameters): Its parameters.

        Returns:
            List[Tuple[CostValue, ...]]: Its rows.

        Raises:
            StorageReadError: If they cannot be read (or the query runs too long).
        """
        try:
            async with self.database.connect() as connection:
                await connection.execute(text(self.TIMEOUT.format(milliseconds=self.timeout_s * 1000)))
                await connection.execute(text(self.SERIAL))
                return [tuple(row) for row in (await connection.execute(text(statement), parameters)).all()]
        except SQLAlchemyError as e:
            self.logger.error("The monthly item costs cannot be read: %s", e)
            raise StorageReadError("monthly item costs", str(e)) from e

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
        rows = await self._rows(self.SCANNED_COST if scanned else self.LINKED_COST, parameters)
        costs: List[ItemCost] = [
            (str(row[0]), self._day(row[1]), Decimal(str(row[2]))) for row in rows if row[2] is not None
        ]
        if len(costs) < len(rows):
            self.logger.warning("%d monthly item costs without exchange rate left out.", len(rows) - len(costs))
        self.logger.info("%d monthly item costs read over %d providers.", len(costs), len(parameters["providers"]))
        return costs

    async def item_region_costs(self, parameters: ItemCostParameters, scanned: bool) -> List[ItemRegionCost]:
        """Read the monthly cheapest price of an item at some providers, region by region.

        Args:
            parameters (ItemCostParameters): The item's candidates and the first month.
            scanned (bool): Whether the candidates are found by a scan of the current prices.

        Returns:
            List[ItemRegionCost]: Each provider, region (`global` for a price of every region), month end and
                cheapest price in US dollars per unit of the item, oldest first.

        Raises:
            StorageReadError: If they cannot be read (or the query runs too long).
        """
        rows = await self._rows(self.REGIONAL_SCANNED_COST if scanned else self.REGIONAL_LINKED_COST, parameters)
        costs: List[ItemRegionCost] = [
            (str(row[0]), str(row[1] or "global"), self._day(row[2]), Decimal(str(row[3])))
            for row in rows
            if row[3] is not None
        ]
        if len(costs) < len(rows):
            self.logger.warning("%d monthly item costs without exchange rate left out.", len(rows) - len(costs))
        self.logger.info(
            "%d monthly item region costs read over %d providers.", len(costs), len(parameters["providers"])
        )
        return costs

    async def concept_product_names(self, concept: str, providers: List[str]) -> List[ConceptProduct]:
        """List the products of a concept at some providers, with their launch.

        Args:
            concept (str): The concept's name (its case ignored).
            providers (List[str]): The providers.

        Returns:
            List[ConceptProduct]: The provider, name and launch (`None` when unknown) of each product, by provider
                and launch.

        Raises:
            StorageReadError: If they cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                rows = (
                    await connection.execute(
                        text(self.CONCEPT_PRODUCT_NAMES),
                        ConceptScopeParameters(concept=concept, providers=list(providers)),
                    )
                ).all()
        except SQLAlchemyError as e:
            self.logger.error("The products of the concept %r cannot be read: %s", concept, e)
            raise StorageReadError("concept products", str(e)) from e
        self.logger.debug("%d products of the concept %r read.", len(rows), concept)
        return [(str(row[0]), str(row[1]), self._day(row[2]) if row[2] is not None else None) for row in rows]

    async def stored_regions(self, providers: List[str]) -> List[StoredRegion]:
        """List the regions of the current prices of some providers.

        Args:
            providers (List[str]): The providers.

        Returns:
            List[StoredRegion]: The provider, region (`global` for a price of every region) and prices of each region,
                by provider, the most priced first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                await connection.execute(text(self.TIMEOUT.format(milliseconds=self.timeout_s * 1000)))
                rows = (
                    await connection.execute(
                        text(self.STORED_REGIONS), ProviderScopeParameters(providers=list(providers))
                    )
                ).all()
        except SQLAlchemyError as e:
            self.logger.error("The stored regions cannot be read: %s", e)
            raise StorageReadError("stored regions", str(e)) from e
        regions: List[StoredRegion] = [(str(row[0]), str(row[1]), int(row[2])) for row in rows]
        self.logger.info("%d stored regions of %d providers read.", len(regions), len({row[0] for row in regions}))
        return regions

    async def offer_candidates(self, parameters: OfferCandidateParameters) -> List[OfferRow]:
        """Read the current offers an item may use, matched by capability.

        Args:
            parameters (OfferCandidateParameters): The item's requirements and the providers and regions read.

        Returns:
            List[OfferRow]: Each offer (its price in US dollars per unit of the item, a commitment's upfront fee
                spread over its term, and what it is: payment, ARM, own licence, storage class), by provider, region
                and price.

        Raises:
            StorageReadError: If they cannot be read (or the query runs too long).
        """
        try:
            async with self.database.connect() as connection:
                await connection.execute(text(self.TIMEOUT.format(milliseconds=self.timeout_s * 1000)))
                bound = {
                    **parameters,
                    "upfront_rate": self.UPFRONT_RATE,
                    "arm_pattern": self.ARM_PATTERN,
                    "byol_pattern": self.BYOL_PATTERN,
                    "archive_pattern": self.ARCHIVE_PATTERN,
                    "infrequent_pattern": self.INFREQUENT_PATTERN,
                }
                rows = (await connection.execute(text(self.OFFER_CANDIDATES), bound)).all()
        except SQLAlchemyError as e:
            self.logger.error("The offer candidates cannot be read: %s", e)
            raise StorageReadError("offer candidates", str(e)) from e
        offers: List[OfferRow] = [
            OfferRow(
                provider=str(row.provider),
                region=str(row.region),
                sku_key=str(row.sku_key),
                service=str(row.service),
                offer=str(row.offer),
                vcpu=float(row.vcpu) if row.vcpu is not None else None,
                memory_gib=float(row.memory_gib) if row.memory_gib is not None else None,
                storage_gib=float(row.storage_gib) if row.storage_gib is not None else None,
                model=str(row.model),
                term=str(row.term),
                usd=float(row.usd),
                payment=str(row.payment or ""),
                upfront_usd=float(row.upfront_usd or 0),
                arm=bool(row.arm),
                byol=bool(row.byol),
                storage=str(row.storage),
                detail=str(row.detail or ""),
            )
            for row in rows
        ]
        self.logger.info(
            "%d offer candidates read for the concept %r at %d providers.",
            len(offers),
            parameters["concept"],
            len(parameters["providers"]),
        )
        return offers
