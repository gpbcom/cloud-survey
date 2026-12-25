from __future__ import annotations

# Standard Library Imports.
from datetime import datetime
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Mapping, Optional, Sequence, Tuple, Union

# Third Party Imports.
from sqlalchemy import TextClause, text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.cloud.prices.stored.price import StoredPrice
from storage.engine.database import Database
from storage.exception import StorageReadError
from storage.internals.statements.sql_parameters import SqlParameters
from storage.repositories.prices.analysis.internals.concepts.concept_parameters import ConceptParameters
from storage.repositories.prices.analysis.internals.concepts.named_concept_parameters import NamedConceptParameters
from storage.repositories.prices.analysis.internals.prices.candidate_parameters import CandidateParameters
from storage.repositories.prices.analysis.internals.prices.history_point_parameters import HistoryPointParameters
from storage.repositories.prices.analysis.internals.prices.tier_group_parameters import TierGroupParameters
from storage.repositories.prices.analysis.internals.products.dimension_parameters import DimensionParameters
from storage.repositories.prices.analysis.internals.products.ids_parameters import IdsParameters
from storage.repositories.prices.analysis.internals.products.zero_price_parameters import ZeroPriceParameters
from storage.repositories.prices.links.price_link_repository import PriceLinkRepository

type QueryValue = Optional[Union[str, int, Decimal, bool, datetime, List[int], List[str]]]
type Dimension = Tuple[str, str, str, str, Optional[str]]
type UnitStat = Tuple[int, str, Optional[str], int, Decimal, Decimal, str]
type ZeroPrice = Tuple[int, str, str, str, int, Optional[Decimal], str, bool, Optional[str]]


class PriceAnalysisQueries:
    """Read the aggregates the price analyses need (history, unit prices, workload candidates, free offers).

    Attributes:
        GROUP_KEY (ClassVar[str]): The SQL expression of the tier group of a price: its `sku_key` without its last
            segment (after the last `/`, else the last `.`), which holds the tier.
        UNAVAILABLE (ClassVar[Tuple[str, ...]]): The statuses of a price that cannot be ordered any more (its
            `status` attribute, case ignored), left out of the workload candidates.
        STATEMENT_FRAGMENT (ClassVar[str]): The fragment of the source of a curated statement.
        CANDIDATE_CLAUSES (ClassVar[Tuple[str, ...]]): The conditions of every workload candidate.
        CANDIDATE_FAMILY (ClassVar[str]): The condition of a candidate of a price family.
        CANDIDATE_MINIMUM (ClassVar[str]): The condition of a least value of a typed column (`{name}`).
        CANDIDATE_OS (ClassVar[str]): The condition of a candidate of an operating system.
        CANDIDATE_REGION (ClassVar[str]): The condition of a candidate of a region (a global price qualifies).
        CLAUSE_JOIN (ClassVar[str]): Joins the conditions of a candidate.
        CANDIDATES (ClassVar[str]): The workload candidates meeting the conditions (`{clauses}`), the cheapest per
            normalized unit first.
        DIMENSIONS (ClassVar[str]): The priced dimensions of a product, the most recently changed first.
        HISTORY_POINTS (ClassVar[str]): Every price of some priced dimensions over time, the oldest first.
        CONCEPT_PRODUCTS (ClassVar[str]): The live catalogue products equivalent to a concept.
        NAMED_CONCEPT_PRODUCTS (ClassVar[str]): The live products of a provider equivalent to a concept named (case
            ignored).
        PRODUCTS (ClassVar[str]): The name and provider of catalogue products.
        UNIT_STATS (ClassVar[str]): The current on-demand prices per normalized unit of products, by unit and currency.
        TIER_GROUP (ClassVar[str]): The current tiers of a priced item: the prices of its service and region in its tier
            group.
        ZERO_PRICES (ClassVar[str]): The current prices of 0 of products (free usage tiers, free plans, free
            statements).
        database (Database): The open database.
        logger (Logger): The queries logger.

    Notes:
        Every query reads the current prices (`valid_to IS NULL`) through the partial indexes of `service_prices`
        (by product, by provider, service and region, by provider and key), and aggregates in the database: a
        product may have hundreds of thousands of prices (EC2), never loaded whole. The prices of a product are
        those linked by their row and those of the services linked to it (`PriceLinkRepository.LINKED`).
        It only reads: it is not a repository of its own (the prices are written by `ServicePriceRepository`).
    """

    GROUP_KEY: ClassVar[str] = (
        "CASE WHEN strpos(sku_key, '/') > 0 THEN regexp_replace(sku_key, '/[^/]*$', '') "
        "ELSE regexp_replace(sku_key, '\\.[^.]*$', '') END"
    )
    UNAVAILABLE: ClassVar[Tuple[str, ...]] = ("end_of_sale", "sold_out", "soldout", "deprecated", "unavailable")
    STATEMENT_FRAGMENT: ClassVar[str] = "#price-coverage"
    CANDIDATE_CLAUSES: ClassVar[Tuple[str, ...]] = (
        "provider = :provider",
        "valid_to IS NULL",
        "unit = :unit",
        "model = ANY(:models)",
        "term = :term",
        "price > 0",
        "unit_factor > 0",
        "coalesce(lower(attributes->>'status'), '') <> ALL(:unavailable)",
        "attributes->>'component' IS NULL",
    )
    CANDIDATE_FAMILY: ClassVar[str] = "lower(family) = lower(:family)"
    CANDIDATE_MINIMUM: ClassVar[str] = "{name} >= :minimum_{name}"
    CANDIDATE_OS: ClassVar[str] = "(os IS NULL OR os ILIKE :os)"
    CANDIDATE_REGION: ClassVar[str] = "region IN (:region, 'global')"
    CLAUSE_JOIN: ClassVar[str] = " AND "
    CANDIDATES: ClassVar[str] = (
        "SELECT * FROM service_prices WHERE {clauses} ORDER BY price / unit_factor, sku_key LIMIT :limit"
    )
    DIMENSIONS: ClassVar[str] = (
        "SELECT provider, sku_key, left(concat_ws(' ', service, instance_type, os, nullif(region, 'global'), "
        "attributes->>'productName', attributes->>'row', attributes->>'column'), 300), unit, currency "
        f"FROM {PriceLinkRepository.LINKED} AS lp WHERE price IS NOT NULL "
        "ORDER BY valid_from DESC, sku_key LIMIT :limit"
    )
    HISTORY_POINTS: ClassVar[str] = (
        "SELECT sku_key, valid_from, price FROM service_prices WHERE provider = :provider "
        "AND sku_key = ANY(:keys) AND price IS NOT NULL ORDER BY sku_key, valid_from"
    )
    CONCEPT_PRODUCTS: ClassVar[str] = (
        "SELECT p.id, p.name, p.provider FROM concept_members AS cm JOIN products AS p ON p.id = cm.product_id "
        "WHERE cm.concept_id = :concept AND NOT cm.excluded AND p.deleted_at IS NULL ORDER BY p.provider, p.name"
    )
    NAMED_CONCEPT_PRODUCTS: ClassVar[str] = (
        "SELECT p.id FROM service_concepts AS sc JOIN concept_members AS cm ON cm.concept_id = sc.id "
        "JOIN products AS p ON p.id = cm.product_id WHERE lower(sc.name) = lower(:concept) "
        "AND p.provider = :provider AND NOT cm.excluded AND p.deleted_at IS NULL"
    )
    PRODUCTS: ClassVar[str] = "SELECT id, name, provider FROM products WHERE id = ANY(:ids)"
    UNIT_STATS: ClassVar[str] = (
        "SELECT product, unit, currency, count(*), min(price / unit_factor), "
        "percentile_cont(0.5) WITHIN GROUP (ORDER BY price / unit_factor)::numeric, "
        f"(array_agg(region ORDER BY price / unit_factor))[1] FROM {PriceLinkRepository.LINKED} AS lp "
        "WHERE model = 'on-demand' AND price > 0 AND unit_factor > 0 GROUP BY product, unit, currency"
    )
    TIER_GROUP: ClassVar[str] = (
        "SELECT * FROM service_prices WHERE provider = :provider AND service = :service AND region = :region "
        f"AND valid_to IS NULL AND {GROUP_KEY} = :group ORDER BY tier_start NULLS FIRST, sku_key"
    )
    ZERO_PRICES: ClassVar[str] = (
        "SELECT product, service, unit, model, count(*), max(tier_end), min(source_url), "
        "strpos(source_url, :fragment) > 0 AS stated, max(attributes->>'statement') "
        f"FROM {PriceLinkRepository.LINKED} AS lp WHERE price = 0 "
        "GROUP BY product, service, unit, model, stated ORDER BY product, service"
    )

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the queries.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The queries logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.logger.debug("Price analysis queries ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    async def _tuples(
        self, statement: TextClause, parameters: SqlParameters, what: str
    ) -> List[Tuple[QueryValue, ...]]:
        """Run a read query and give its rows as tuples.

        Args:
            statement (TextClause): The query.
            parameters (SqlParameters): Its parameters.
            what (str): What it reads, in the logs and errors.

        Returns:
            List[Tuple[QueryValue, ...]]: Its rows.

        Raises:
            StorageReadError: If they cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement, parameters)).all()
        except SQLAlchemyError as e:
            self.logger.error("The %s cannot be read: %s", what, e)
            raise StorageReadError(what, str(e)) from e
        self.logger.debug("%d %s read.", len(rows), what)
        return [tuple(row) for row in rows]

    async def _prices(self, statement: TextClause, parameters: SqlParameters, what: str) -> List[StoredPrice]:
        """Run a query of whole price rows and validate them.

        Args:
            statement (TextClause): The query, selecting every column of `service_prices`.
            parameters (SqlParameters): Its parameters.
            what (str): What it reads, in the logs and errors.

        Returns:
            List[StoredPrice]: The prices.

        Raises:
            StorageReadError: If they cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement, parameters)).mappings().all()
        except SQLAlchemyError as e:
            self.logger.error("The %s cannot be read: %s", what, e)
            raise StorageReadError(what, str(e)) from e
        prices = [StoredPrice.model_validate(dict(row)) for row in rows]
        self.logger.debug("%d %s read.", len(prices), what)
        return prices

    ############################
    # Publicly Exposed Methods #
    ############################

    async def product_dimensions(self, product_id: int, limit: int) -> List[Dimension]:
        """List the priced dimensions of a product, the most recently changed first.

        Args:
            product_id (int): The catalogue product.
            limit (int): The most dimensions listed.

        Returns:
            List[Dimension]: Each dimension: its provider, `sku_key`, a label, its unit and its currency.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = text(self.DIMENSIONS)
        rows = await self._tuples(statement, DimensionParameters(ids=[product_id], limit=limit), "priced dimensions")
        if not rows:
            self.logger.info("The product %d has no current price.", product_id)
        return [(str(a), str(b), str(c) or str(b), str(d), str(e) if e else None) for a, b, c, d, e in rows]

    async def history_points(self, provider: str, sku_keys: Sequence[str]) -> List[Tuple[str, datetime, Decimal]]:
        """Read every price of priced dimensions over time, the oldest first.

        Args:
            provider (str): The provider.
            sku_keys (Sequence[str]): The dimensions.

        Returns:
            List[Tuple[str, datetime, Decimal]]: Each row: its `sku_key`, since when, its price.

        Raises:
            StorageReadError: If they cannot be read.
        """
        if not sku_keys:
            self.logger.warning("No dimension of %s asked for its history.", provider)
            return []
        statement = text(self.HISTORY_POINTS)
        rows = await self._tuples(
            statement, HistoryPointParameters(provider=provider, keys=list(sku_keys)), "price history"
        )
        points: List[Tuple[str, datetime, Decimal]] = []
        for key, when, price in rows:
            if isinstance(when, datetime) and isinstance(price, Decimal):
                points.append((str(key), when, price))
        return points

    async def concept_products(self, concept_id: int) -> List[Tuple[int, str, str]]:
        """List the live catalogue products equivalent to a concept.

        Args:
            concept_id (int): The concept.

        Returns:
            List[Tuple[int, str, str]]: Each product: its identifier, its name and its provider.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = text(self.CONCEPT_PRODUCTS)
        rows = await self._tuples(statement, ConceptParameters(concept=concept_id), "concept products")
        if not rows:
            self.logger.warning("The concept %d has no live product.", concept_id)
        return [(int(str(a)), str(b), str(c)) for a, b, c in rows]

    async def named_concept_products(self, concept: str, provider: str) -> List[int]:
        """List the live products of a provider equivalent to a concept named (case ignored).

        Args:
            concept (str): The concept name.
            provider (str): The provider.

        Returns:
            List[int]: The product identifiers.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = text(self.NAMED_CONCEPT_PRODUCTS)
        self.logger.debug("Reading the %s products of the concept named %r.", provider, concept)
        rows = await self._tuples(
            statement, NamedConceptParameters(concept=concept, provider=provider), "named concept products"
        )
        if not rows:
            self.logger.warning("No live %s product is equivalent to the concept %r.", provider, concept)
        return [int(str(row[0])) for row in rows]

    async def products(self, product_ids: Sequence[int]) -> Dict[int, Tuple[str, str]]:
        """Read the name and provider of catalogue products.

        Args:
            product_ids (Sequence[int]): The products.

        Returns:
            Dict[int, Tuple[str, str]]: The name and provider of each product found, by identifier.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = text(self.PRODUCTS)
        self.logger.debug("Reading the names of %d products.", len(product_ids))
        rows = await self._tuples(statement, IdsParameters(ids=list(product_ids)), "products")
        if len(rows) < len(set(product_ids)):
            self.logger.warning(
                "%d of %d products asked for are unknown.", len(set(product_ids)) - len(rows), len(set(product_ids))
            )
        return {int(str(a)): (str(b), str(c)) for a, b, c in rows}

    async def unit_stats(self, product_ids: Sequence[int]) -> List[UnitStat]:
        """Summarize the current on-demand prices per normalized unit of products, by unit and currency.

        Args:
            product_ids (Sequence[int]): The products.

        Returns:
            List[UnitStat]: Each group: product, unit, currency, prices, cheapest and median per normalized unit,
                and the region of the cheapest.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = text(self.UNIT_STATS)
        self.logger.debug("Summarizing the on-demand unit prices of %d products.", len(product_ids))
        rows = await self._tuples(statement, IdsParameters(ids=list(product_ids)), "unit prices")
        if not rows:
            self.logger.warning("None of the %d products has a current on-demand price.", len(product_ids))
        return [
            (int(str(a)), str(b), str(c) if c else None, int(str(d)), Decimal(str(e)), Decimal(str(f)), str(g))
            for a, b, c, d, e, f, g in rows
        ]

    async def candidates(
        self,
        provider: str,
        product_ids: Optional[Sequence[int]],
        family: Optional[str],
        unit: str,
        models: Sequence[str],
        term: str,
        minimums: Mapping[str, Decimal],
        os: Optional[str],
        region: Optional[str],
        limit: int,
    ) -> List[StoredPrice]:
        """List the cheapest current prices of a provider that can price a usage item.

        Args:
            provider (str): The provider.
            product_ids (Optional[Sequence[int]]): The products of the item's concept, `None` when it has none.
            family (Optional[str]): The price family of the item (case ignored), `None` when it has none.
            unit (str): The unit of the item.
            models (Sequence[str]): The pricing models wanted (several for a commitment: reserved, savings plan...).
            term (str): The commitment term wanted.
            minimums (Mapping[str, Decimal]): The least value of typed columns (`vcpu`, `memory_gib`, `storage_gib`).
            os (Optional[str]): The operating system or engine required (contained, case ignored), a price without
                operating system qualifying.
            region (Optional[str]): The region wanted (a global price qualifies), `None` for any.
            limit (int): The most candidates.

        Returns:
            List[StoredPrice]: The candidates, the cheapest per normalized unit first, those that cannot be ordered
                any more (`UNAVAILABLE` status) left out.

        Raises:
            StorageReadError: If they cannot be read.
        """
        clauses = list(self.CANDIDATE_CLAUSES)
        parameters = CandidateParameters(
            provider=provider,
            unit=unit,
            models=list(models),
            term=term,
            limit=limit,
            unavailable=list(self.UNAVAILABLE),
        )
        if product_ids is not None:
            clauses.append(PriceLinkRepository.LINKED_FILTER)
            parameters["products"] = list(product_ids)
        if family:
            clauses.append(self.CANDIDATE_FAMILY)
            parameters["family"] = family
        for name, value in minimums.items():
            match name:
                case "vcpu":
                    parameters["minimum_vcpu"] = value
                case "memory_gib":
                    parameters["minimum_memory_gib"] = value
                case "storage_gib":
                    parameters["minimum_storage_gib"] = value
                case _:
                    self.logger.warning("The minimum %r names no typed column: ignored.", name)
                    continue
            clauses.append(self.CANDIDATE_MINIMUM.format(name=name))
        if os:
            clauses.append(self.CANDIDATE_OS)
            parameters["os"] = f"%{os}%"
        if region:
            clauses.append(self.CANDIDATE_REGION)
            parameters["region"] = region
        statement = text(self.CANDIDATES.format(clauses=self.CLAUSE_JOIN.join(clauses)))
        return await self._prices(statement, parameters, "workload candidates")

    async def tier_group(self, provider: str, service: str, region: str, group: str) -> List[StoredPrice]:
        """List the current tiers of a priced item: the prices of its service and region in its tier group.

        Args:
            provider (str): The provider.
            service (str): The service of the item.
            region (str): Its region.
            group (str): Its tier group (`GROUP_KEY` of its `sku_key`).

        Returns:
            List[StoredPrice]: Its tiers, from the first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = text(self.TIER_GROUP)
        parameters = TierGroupParameters(provider=provider, service=service, region=region, group=group)
        self.logger.debug("Reading the %s tiers of %s in %s (group %s).", provider, service, region, group)
        return await self._prices(statement, parameters, "price tiers")

    async def zero_prices(self, product_ids: Sequence[int]) -> List[ZeroPrice]:
        """Summarize the current prices of 0 of products (free usage tiers, free plans, free statements).

        Args:
            product_ids (Sequence[int]): The products.

        Returns:
            List[ZeroPrice]: Each group: product, service, unit, model, prices, the largest free quantity (tier end),
                a source, whether it is a curated statement, and the statement reason.

        Raises:
            StorageReadError: If they cannot be read.
        """
        statement = text(self.ZERO_PRICES)
        parameters = ZeroPriceParameters(ids=list(product_ids), fragment=self.STATEMENT_FRAGMENT)
        self.logger.debug("Summarizing the prices of 0 of %d products.", len(product_ids))
        rows = await self._tuples(statement, parameters, "free prices")
        return [
            (
                int(str(a)),
                str(b),
                str(c),
                str(d),
                int(str(e)),
                Decimal(str(f)) if f is not None else None,
                str(g),
                bool(h),
                str(i) if i else None,
            )
            for a, b, c, d, e, f, g, h, i in rows
        ]
