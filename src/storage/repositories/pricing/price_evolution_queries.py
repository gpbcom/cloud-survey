from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple, Union

from pydantic import JsonValue

# Third Party Imports.
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.cloud.enums import PriceModel
from storage.engine.database import Database
from storage.exception import StorageReadError
from storage.internals.statements.sql_parameters import SqlParameters
from storage.repositories.prices.analysis.internals.products.ids_parameters import IdsParameters
from storage.repositories.prices.links.price_link_repository import PriceLinkRepository
from storage.repositories.pricing.internals.catalog.equivalent_parameters import EquivalentParameters
from storage.repositories.pricing.internals.catalog.product_scope_parameters import ProductScopeParameters
from storage.repositories.pricing.internals.catalog.provider_scope_parameters import ProviderScopeParameters
from storage.repositories.pricing.internals.evolution.bridge_parameters import BridgeParameters
from storage.repositories.pricing.internals.evolution.detail_parameters import DetailParameters
from storage.repositories.pricing.internals.evolution.item_price_parameters import ItemPriceParameters
from storage.repositories.pricing.internals.evolution.item_sample_parameters import ItemSampleParameters
from storage.repositories.pricing.internals.evolution.unit_sample_parameters import UnitSampleParameters
from storage.repositories.pricing.price_series_queries import PriceSeriesQueries

type EvolutionValue = Optional[Union[str, int, date, Decimal, float, bool, Dict[str, JsonValue]]]
type EvolutionRow = Tuple[EvolutionValue, ...]
type PricedCategory = Tuple[str, str, int]
type ProductRow = Tuple[int, str, str]
type EquivalentRow = Tuple[int, str, str, str, str, int, int]
type UnitCount = Tuple[str, int]
type SampledPrice = Tuple[
    int, str, str, str, str, str, str, Optional[str], Optional[str], Dict[str, JsonValue], Optional[str], str
]
type ItemPrice = Tuple[str, date, Decimal, int, Optional[Decimal], int, bool]
type DetailDimension = Tuple[str, str, str, str, str, int]


class PriceEvolutionQueries:
    """Read the price evolution of catalogue services: the priced services, their equivalents, their monthly prices.

    Attributes:
        TIMEOUT (ClassVar[str]): The statement setting the longest a query may run (`{milliseconds}`).
        SERIAL (ClassVar[str]): The statement keeping a query on one worker (within the resource caps).
        PROVIDERS (ClassVar[str]): The SQL condition keeping the products (`p`) of `:providers` (every provider when
            empty).
        PRICED_MODELS (ClassVar[str]): The SQL array of the charged price models (neither free nor unpriced).
        CURRENT (ClassVar[str]): The SQL condition of a price (`sp`) read: above zero, of a charged model, on demand
            when asked.
        UNIT_FILTER (ClassVar[str]): `CURRENT`, in the units `:units` (those converted to the unit compared).
        ITEM_FILTER (ClassVar[str]): `UNIT_FILTER`, in the regions `:regions` (every region when empty).
        PRICED (ClassVar[str]): The SQL condition of a product (`p`) with a price above zero: linked by a service, or
            by its rows (a product only stated unpriced, quoted or included is not offered).
        KEY_COLUMNS, ITEM_COLUMNS (ClassVar[str]): The columns of a sampled price: its key and unit, or everything
            its comparison key is read from.
        SAMPLE (ClassVar[str]): The query of a sample of the current prices of `:ids` (the product and `{columns}`),
            at most `:sample` per link and among a product's own rows, the prices kept by `{filters}`.
        SAMPLE_CURRENT, SAMPLE_UNIT, SAMPLE_ITEMS (ClassVar[str]): `SAMPLE` of the keys with `CURRENT` and
            `UNIT_FILTER`, and of the items with `ITEM_FILTER`.
        LIVE_KINDS (ClassVar[str]): The source kinds of the live prices, the others being archives.
        ARCHIVED_KEYS (ClassVar[str]): The comparison keys of the archived page prices of `:providers`.
        BRIDGES (ClassVar[str]): `SAMPLE_ITEMS` of the current prices whose comparison key is one of `:archived`
            (the items with an archived history), in the region the pages of their provider show (`:page_regions`).
        CATEGORIES (ClassVar[str]): The taxonomy categories with priced services, `other` left out.
        PRODUCTS (ClassVar[str]): The priced services of some providers in a category, `:limit` per provider.
        NAMED (ClassVar[str]): The provider and name of some services, in the order of `:ids`.
        EQUIVALENTS (ClassVar[str]): The other members of the correspondences of some services.
        UNITS (ClassVar[str]): A sample of the prices of some services counted by unit, the units compared to
            nothing (`other`, `one-time`) left out.
        REGIONS (ClassVar[str]): A sample of the prices of some services counted by region.
        ITEMS (ClassVar[str]): The monthly prices of some priced items (`:groups`, `:providers`, `:sku_keys`,
            `:compare_keys`): an item is a current price, followed back through its key, and through its comparison
            key to the page prices of the same item (archived pages, former page layouts), in
            US dollars per unit compared (`:units` converted by `:factors`): per line and month, the median price of
            its items, its items, the median change of the items also priced the month before, those items, and
            whether archived prices count.
        DIMENSIONS (ClassVar[str]): The priced dimensions of a sample with the most rows (the longest history).
        timeout_s (int): The longest a query may run, in seconds.
        database (Database): The open database.
        logger (Logger): The queries logger.

    Notes:
        - A service's prices are its current ones (its own rows and those of its price links), each followed back
          through its key (`ix_service_prices_history`) and through its comparison key (`ix_service_prices_compare`,
          the prices of the archived pricing pages of the same item): the closed rows make its history.
        - An item's price of a month is its median over the regions read, that of the region its provider's pages
          show (`:page_regions`) when it is priced there, so that the archived and live prices compare like regions.
        - A service may have millions of prices (EC2): at most `sample` are read per link (a link is a price file or
          page, e.g. a region) and among its own rows, so a median is that of a sample spread over the links.
        - The monthly medians and changes are taken in the database, in US dollars per unit compared (`price /
          unit_factor`, converted to the unit by its factor and at the month end as `PriceSeriesQueries`), rounded
          to 10 decimals, never over rows held in memory.
        - The equivalent services are the other members of the correspondences of a service (`concept_members`),
          the excluded ones left out.
        - `PRICED` probes each price link with `LIMIT 1`: as a plain `EXISTS` join, PostgreSQL hashes the whole join
          of the links with their current prices (millions of rows for EC2) and the categories query timed out.
        - `CURRENT` names the models read as an array, so `ix_service_prices_link` (which ends by model and unit)
          skips the reserved and free prices of a link instead of reading them from the table (EC2: 89% of them).
        - Every statement is a class attribute: the methods only bind their parameters.
        - It only reads: it is not a repository of its own.
    """

    TIMEOUT: ClassVar[str] = "SET LOCAL statement_timeout = {milliseconds}"
    SERIAL: ClassVar[str] = "SET LOCAL max_parallel_workers_per_gather = 0"
    PROVIDERS: ClassVar[str] = (
        "(cardinality(CAST(:providers AS text[])) = 0 OR p.provider = ANY(CAST(:providers AS text[])))"
    )
    PRICED_MODELS: ClassVar[str] = "ARRAY['{}']".format(
        "', '".join(
            (PriceModel.ON_DEMAND, PriceModel.SPOT, PriceModel.RESERVED, PriceModel.SAVINGS_PLAN, PriceModel.COMMITMENT)
        )
    )
    CURRENT: ClassVar[str] = (
        "sp.price > 0 AND sp.model = ANY(CASE WHEN CAST(:on_demand AS boolean) THEN ARRAY['on-demand'] ELSE "
        + PRICED_MODELS
        + " END)"
    )
    UNIT_FILTER: ClassVar[str] = CURRENT + " AND sp.unit = ANY(CAST(:units AS text[]))"
    ITEM_FILTER: ClassVar[str] = (
        UNIT_FILTER + " AND (cardinality(CAST(:regions AS text[])) = 0 OR sp.region = ANY(CAST(:regions AS text[])))"
    )
    PRICED: ClassVar[str] = (
        "(EXISTS (SELECT 1 FROM price_links AS pl CROSS JOIN LATERAL (SELECT 1 FROM service_prices AS sp "
        "WHERE " + PriceLinkRepository.PRICE_KEY + " AND sp.price > 0 LIMIT 1) AS priced WHERE pl.product_id = p.id) "
        "OR EXISTS (SELECT 1 FROM service_prices AS sp WHERE sp.product_id = p.id AND sp.valid_to IS NULL "
        "AND sp.price > 0))"
    )
    KEY_COLUMNS: ClassVar[str] = "sp.provider, sp.sku_key, sp.unit"
    ITEM_COLUMNS: ClassVar[str] = (
        "sp.provider, sp.sku_key, sp.unit, sp.source_kind, sp.model, sp.term, sp.instance_type, sp.os, sp.attributes, "
        "sp.compare_key, sp.region"
    )
    SAMPLE: ClassVar[str] = (
        "SELECT i.id AS product, s.* FROM unnest(CAST(:ids AS bigint[])) AS i(id) "
        "CROSS JOIN LATERAL ((SELECT {columns} FROM service_prices AS sp "
        "WHERE sp.product_id = i.id AND sp.valid_to IS NULL AND {filters} LIMIT :sample) UNION ALL "
        "(SELECT l.* FROM price_links AS pl CROSS JOIN LATERAL (SELECT {columns} "
        "FROM service_prices AS sp WHERE " + PriceLinkRepository.PRICE_KEY + " AND {filters} "
        "LIMIT :sample) AS l WHERE pl.product_id = i.id)) AS s"
    )
    SAMPLE_CURRENT: ClassVar[str] = SAMPLE.format(columns=KEY_COLUMNS, filters=CURRENT)
    SAMPLE_UNIT: ClassVar[str] = SAMPLE.format(columns=KEY_COLUMNS, filters=UNIT_FILTER)
    SAMPLE_ITEMS: ClassVar[str] = SAMPLE.format(columns=ITEM_COLUMNS, filters=ITEM_FILTER)
    LIVE_KINDS: ClassVar[str] = "('api', 'calculator', 'page', 'docs', 'document', 'user')"
    ARCHIVED_KEYS: ClassVar[str] = (
        "SELECT DISTINCT compare_key FROM service_prices WHERE provider = ANY(CAST(:providers AS text[])) "
        "AND compare_key <> '' AND source_kind IN ('wayback', 'commoncrawl')"
    )
    BRIDGES: ClassVar[str] = SAMPLE.format(
        columns=ITEM_COLUMNS,
        filters=ITEM_FILTER + " AND sp.compare_key = ANY(CAST(:archived AS text[])) AND (sp.region = 'global' "
        "OR NOT sp.provider = ANY(CAST(:page_providers AS text[])) OR sp.region = ANY(CAST(:page_regions AS text[])))",
    )
    CATEGORIES: ClassVar[str] = (
        "SELECT t.slug, t.name_en, count(DISTINCT p.id) FROM products AS p CROSS JOIN LATERAL "
        "unnest(p.service_categories) AS c(slug) JOIN taxonomy_nodes AS t ON t.slug = c.slug "
        "WHERE p.deleted_at IS NULL AND t.slug <> 'other' AND " + PROVIDERS + " AND " + PRICED + " "
        "GROUP BY t.slug, t.name_en ORDER BY t.name_en"
    )
    PRODUCTS: ClassVar[str] = (
        "SELECT id, provider, name FROM (SELECT p.id, p.provider, p.name, row_number() OVER (PARTITION BY "
        "p.provider ORDER BY p.name, p.id) AS rank FROM products AS p WHERE p.deleted_at IS NULL AND " + PROVIDERS + " "
        "AND (:category = '' OR :category = ANY(p.service_categories)) AND " + PRICED + ") AS ranked "
        "WHERE rank <= :limit ORDER BY provider, name, id"
    )
    NAMED: ClassVar[str] = (
        "SELECT p.id, p.provider, p.name FROM unnest(CAST(:ids AS bigint[])) WITH ORDINALITY AS i(id, rank) "
        "JOIN products AS p ON p.id = i.id ORDER BY i.rank"
    )
    EQUIVALENTS: ClassVar[str] = (
        "SELECT id, provider, name, concept, role, confidence, of FROM (SELECT DISTINCT ON (p.id) p.id, "
        "p.provider, p.name, c.name AS concept, m2.role, m2.confidence, m1.product_id AS of "
        "FROM concept_members AS m1 JOIN concept_members AS m2 ON m2.concept_id = m1.concept_id "
        "JOIN service_concepts AS c ON c.id = m1.concept_id JOIN products AS p ON p.id = m2.product_id "
        "WHERE m1.product_id = ANY(CAST(:ids AS bigint[])) AND p.id <> ALL(CAST(:ids AS bigint[])) "
        "AND NOT m1.excluded AND NOT m2.excluded AND p.deleted_at IS NULL "
        "AND (CAST(:partial AS boolean) OR (m1.role = 'equivalent' AND m2.role = 'equivalent')) AND " + PROVIDERS + " "
        "ORDER BY p.id, m2.confidence DESC, m1.confidence DESC) AS matched ORDER BY provider, name, id"
    )
    UNITS: ClassVar[str] = (
        "SELECT unit, count(*) FROM (" + SAMPLE_CURRENT + ") AS s WHERE unit NOT IN ('other', 'one-time') "
        "GROUP BY 1 ORDER BY 2 DESC, 1"
    )
    REGIONS: ClassVar[str] = (
        "SELECT sp.region, count(*) FROM (" + SAMPLE_CURRENT + ") AS s JOIN service_prices AS sp "
        "ON sp.provider = s.provider AND sp.sku_key = s.sku_key AND sp.valid_to IS NULL "
        "WHERE sp.region IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1"
    )
    ITEMS: ClassVar[str] = (
        "WITH items AS (SELECT * FROM unnest(CAST(:groups AS text[]), CAST(:providers AS text[]), "
        "CAST(:sku_keys AS text[]), CAST(:compare_keys AS text[])) AS i(grp, provider, sku_key, compare_key)), "
        "conversions AS (SELECT * FROM unnest(CAST(:units AS text[]), CAST(:factors AS numeric[])) "
        "AS c(unit, factor)), "
        "shown AS (SELECT * FROM unnest(CAST(:page_providers AS text[]), CAST(:page_regions AS text[])) "
        "AS r(provider, region)), "
        "matched AS (SELECT i.grp, i.sku_key AS item, s.id FROM items AS i "
        "JOIN service_prices AS s ON s.provider = i.provider AND s.sku_key = i.sku_key UNION "
        "SELECT i.grp, i.sku_key, s.id FROM items AS i JOIN service_prices AS s ON s.provider = i.provider "
        "AND s.compare_key = i.compare_key AND s.compare_key <> '' AND s.sku_key <> i.sku_key "
        "WHERE i.compare_key <> ''), "
        "priced AS (SELECT k.grp, k.item, m.month_end, p.price / p.unit_factor * c.factor * "
        + PriceSeriesQueries.USD_PER_UNIT
        + " AS usd, (p.region = r.region OR (p.source_kind NOT IN "
        + LIVE_KINDS
        + " AND p.region = 'global')) "
        "AS shown, p.source_kind NOT IN " + LIVE_KINDS + " AS archived FROM matched AS k "
        "JOIN service_prices AS p ON p.id = k.id JOIN conversions AS c ON c.unit = p.unit "
        "LEFT JOIN shown AS r ON r.provider = p.provider " + PriceSeriesQueries.MONTH_ENDS + " "
        "WHERE p.price > 0 AND p.unit_factor > 0 AND p.model <> 'free' "
        "AND (NOT CAST(:on_demand AS boolean) OR p.model = 'on-demand') AND (cardinality(CAST(:regions AS text[])) = 0 "
        "OR p.region = ANY(CAST(:regions AS text[])) OR p.region = 'global') AND m.month_end >= :since), "
        "monthly AS (SELECT grp, item, month_end, coalesce(percentile_cont(0.5) WITHIN GROUP (ORDER BY usd) "
        "FILTER (WHERE shown), percentile_cont(0.5) WITHIN GROUP (ORDER BY usd)) AS price, bool_or(archived) "
        "AS archived FROM priced WHERE usd IS NOT NULL GROUP BY 1, 2, 3), "
        "changes AS (SELECT grp, month_end, price, archived, price / nullif(lag(price) OVER w, 0) AS ratio, "
        "lag(month_end) OVER w = (date_trunc('month', month_end) - interval '1 day')::date AS chained "
        "FROM monthly WINDOW w AS (PARTITION BY grp, item ORDER BY month_end)) "
        "SELECT grp, month_end, round(CAST(percentile_cont(0.5) WITHIN GROUP (ORDER BY price) AS numeric), 10), "
        "count(*), round(CAST(percentile_cont(0.5) WITHIN GROUP (ORDER BY ratio) FILTER (WHERE chained) "
        "AS numeric), 10), count(*) FILTER (WHERE chained), bool_or(archived) FROM changes GROUP BY 1, 2 "
        "ORDER BY 1, 2"
    )
    DIMENSIONS: ClassVar[str] = (
        "WITH keys AS (SELECT DISTINCT provider, sku_key FROM (" + SAMPLE_UNIT + ") AS s) SELECT k.provider, "
        "k.sku_key, left(concat_ws(' ', c.service, c.instance_type, c.os, nullif(c.region, 'global'), "
        "c.attributes->>'productName', c.attributes->>'row', c.attributes->>'column'), 300), c.unit, c.currency, "
        "(SELECT count(*) FROM service_prices AS h WHERE h.provider = k.provider AND h.sku_key = k.sku_key) AS rows "
        "FROM keys AS k JOIN service_prices AS c ON c.provider = k.provider AND c.sku_key = k.sku_key "
        "AND c.valid_to IS NULL ORDER BY rows DESC, k.sku_key LIMIT :limit"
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

    async def _rows(self, statement: str, parameters: SqlParameters, what: str) -> List[EvolutionRow]:
        """Run a read query within the time allowed.

        Args:
            statement (str): The SQL (a class attribute).
            parameters (SqlParameters): Its parameters.
            what (str): What is read, for the logs and errors.

        Returns:
            List[EvolutionRow]: The rows.

        Raises:
            StorageReadError: If they cannot be read (or the query runs too long).
        """
        try:
            async with self.database.connect() as connection:
                await connection.execute(text(self.TIMEOUT.format(milliseconds=self.timeout_s * 1000)))
                await connection.execute(text(self.SERIAL))
                rows = [tuple(row) for row in (await connection.execute(text(statement), parameters)).all()]
        except SQLAlchemyError as e:
            self.logger.error("The %s cannot be read: %s", what, e)
            raise StorageReadError(what, str(e)) from e
        self.logger.debug("%d %s read.", len(rows), what)
        return rows

    def _sampled(self, rows: List[EvolutionRow]) -> List[SampledPrice]:
        """Read the sampled prices of some rows.

        Args:
            rows (List[EvolutionRow]): The rows, with the service and the columns of `ITEM_COLUMNS` first.

        Returns:
            List[SampledPrice]: The prices.
        """
        sampled: List[SampledPrice] = []
        for row in rows:
            attributes = row[9] if isinstance(row[9], dict) else {}
            sampled.append(
                (
                    int(str(row[0])),
                    str(row[1]),
                    str(row[2]),
                    str(row[3]),
                    str(row[4]),
                    str(row[5]),
                    str(row[6]),
                    None if row[7] is None else str(row[7]),
                    None if row[8] is None else str(row[8]),
                    attributes,
                    None if row[10] is None else str(row[10]),
                    str(row[11]),
                )
            )
        return sampled

    ############################
    # Publicly Exposed Methods #
    ############################

    async def categories(self, providers: Sequence[str]) -> List[PricedCategory]:
        """List the taxonomy categories with priced services.

        Args:
            providers (Sequence[str]): The providers, every provider when empty.

        Returns:
            List[PricedCategory]: Each category's slug, name and priced services, by name.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = ProviderScopeParameters(providers=list(providers))
        rows = await self._rows(self.CATEGORIES, parameters, "priced categories")
        return [(str(row[0]), str(row[1]), int(str(row[2]))) for row in rows]

    async def products(self, providers: Sequence[str], category: str, limit: int) -> List[ProductRow]:
        """List the priced services of some providers in a category.

        Args:
            providers (Sequence[str]): The providers, every provider when empty.
            category (str): The taxonomy category, every category when empty.
            limit (int): The most services listed per provider.

        Returns:
            List[ProductRow]: Each service's id, provider and name, by provider and name.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = ProductScopeParameters(providers=list(providers), category=category, limit=limit)
        rows = await self._rows(self.PRODUCTS, parameters, "priced services")
        return [(int(str(row[0])), str(row[1]), str(row[2])) for row in rows]

    async def named(self, ids: Sequence[int]) -> List[ProductRow]:
        """Read the provider and name of some services.

        Args:
            ids (Sequence[int]): The services.

        Returns:
            List[ProductRow]: Each service's id, provider and name, in the order of `ids` (those missing left out).

        Raises:
            StorageReadError: If they cannot be read.
        """
        rows = await self._rows(self.NAMED, IdsParameters(ids=list(ids)), "services")
        return [(int(str(row[0])), str(row[1]), str(row[2])) for row in rows]

    async def equivalents(self, ids: Sequence[int], providers: Sequence[str], partial: bool) -> List[EquivalentRow]:
        """List the equivalent services of some services, from the correspondences.

        Args:
            ids (Sequence[int]): The services.
            providers (Sequence[str]): The providers of the equivalents, every provider when empty.
            partial (bool): Whether the partial correspondences count too.

        Returns:
            List[EquivalentRow]: Each equivalent's id, provider, name, correspondence, role, confidence and the
                service it matches (its most confident match), by provider and name.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = EquivalentParameters(ids=list(ids), providers=list(providers), partial=partial)
        rows = await self._rows(self.EQUIVALENTS, parameters, "equivalent services")
        return [
            (
                int(str(row[0])),
                str(row[1]),
                str(row[2]),
                str(row[3]),
                str(row[4]),
                int(str(row[5])),
                int(str(row[6])),
            )
            for row in rows
        ]

    async def units(self, ids: Sequence[int], on_demand: bool, sample: int) -> List[UnitCount]:
        """Count a sample of the current prices of some services by normalised unit.

        Args:
            ids (Sequence[int]): The services.
            on_demand (bool): Whether only the on-demand prices are counted.
            sample (int): The most prices read per priced service of a product.

        Returns:
            List[UnitCount]: Each unit and its prices, the most common first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = UnitSampleParameters(ids=list(ids), on_demand=on_demand, sample=sample)
        rows = await self._rows(self.UNITS, parameters, "price units")
        return [(str(row[0]), int(str(row[1]))) for row in rows]

    async def regions(self, ids: Sequence[int], on_demand: bool, sample: int) -> List[UnitCount]:
        """Count a sample of the current prices of some services by region, for the region picker.

        Args:
            ids (Sequence[int]): The services.
            on_demand (bool): Whether only the on-demand prices are counted.
            sample (int): The most prices read per priced service of a product.

        Returns:
            List[UnitCount]: Each region and its prices, the most common first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = UnitSampleParameters(ids=list(ids), on_demand=on_demand, sample=sample)
        rows = await self._rows(self.REGIONS, parameters, "price regions")
        return [(str(row[0]), int(str(row[1]))) for row in rows]

    async def sample(
        self, ids: Sequence[int], units: Sequence[str], regions: Sequence[str], on_demand: bool, sample: int
    ) -> List[SampledPrice]:
        """Read a sample of the current prices of some services, with what their priced items are read from.

        Args:
            ids (Sequence[int]): The services.
            units (Sequence[str]): The units read (those converted to the unit compared).
            regions (Sequence[str]): The only regions read, every region when empty.
            on_demand (bool): Whether only the on-demand prices are read.
            sample (int): The most prices read per priced service of a product.

        Returns:
            List[SampledPrice]: Each price's service, provider, key, unit, source kind, model, term, instance type,
                operating system, attributes, stored comparison key and region.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = ItemSampleParameters(
            ids=list(ids), units=list(units), regions=list(regions), on_demand=on_demand, sample=sample
        )
        return self._sampled(await self._rows(self.SAMPLE_ITEMS, parameters, "sampled service prices"))

    async def bridges(
        self,
        ids: Sequence[int],
        providers: Sequence[str],
        units: Sequence[str],
        regions: Sequence[str],
        on_demand: bool,
        bridges: int,
        shown: Dict[str, str],
    ) -> List[SampledPrice]:
        """Read the current prices of some services whose item has archived page prices.

        Args:
            ids (Sequence[int]): The services.
            providers (Sequence[str]): Their providers.
            units (Sequence[str]): The units read (those converted to the unit compared).
            regions (Sequence[str]): The only regions read, every region when empty.
            on_demand (bool): Whether only the on-demand prices are read.
            bridges (int): The most prices read per price file or page of a service.
            shown (Dict[str, str]): The region each provider's pricing pages show, only its prices there read.

        Returns:
            List[SampledPrice]: The prices, as `sample` reads them.

        Raises:
            StorageReadError: If they cannot be read.
        """
        if not ids:
            self.logger.debug("No service whose prices bridge to an archive.")
            return []
        archived = await self._rows(
            self.ARCHIVED_KEYS, ProviderScopeParameters(providers=list(providers)), "archived keys"
        )
        if not archived:
            self.logger.debug("No archived page price of %d providers.", len(providers))
            return []
        parameters = BridgeParameters(
            ids=list(ids),
            units=list(units),
            regions=list(regions),
            on_demand=on_demand,
            sample=bridges,
            archived=[str(row[0]) for row in archived],
            page_providers=list(shown),
            page_regions=list(shown.values()),
        )
        return self._sampled(await self._rows(self.BRIDGES, parameters, "service prices with archived items"))

    async def items(self, parameters: ItemPriceParameters) -> List[ItemPrice]:
        """Read the monthly prices of some priced items, followed back across their sources.

        Args:
            parameters (ItemPriceParameters): The items, their lines, the units read and their factors, the regions
                the pages show, the regions read, the pricing model and the first month.

        Returns:
            List[ItemPrice]: Each line, month end, median price of its items, items, median change of the items
                priced the month before too (`None` for none), those items, and whether archived prices count,
                oldest first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        if not parameters["groups"]:
            self.logger.warning("No priced item to follow.")
            return []
        rows = await self._rows(self.ITEMS, parameters, "monthly item prices")
        prices: List[ItemPrice] = [
            (
                str(row[0]),
                row[1] if isinstance(row[1], date) else date.fromisoformat(str(row[1])),
                Decimal(str(row[2])),
                int(str(row[3])),
                None if row[4] is None else Decimal(str(row[4])),
                int(str(row[5])),
                bool(row[6]),
            )
            for row in rows
            if row[2] is not None
        ]
        if len(prices) < len(rows):
            self.logger.warning("%d monthly prices without exchange rate left out.", len(rows) - len(prices))
        self.logger.info("%d monthly prices of %d items read.", len(prices), len(parameters["groups"]))
        return prices

    async def dimensions(
        self, ids: Sequence[int], units: Sequence[str], on_demand: bool, sample: int, limit: int
    ) -> List[DetailDimension]:
        """List the priced dimensions of some services with the longest history (the most rows).

        Args:
            ids (Sequence[int]): The services.
            units (Sequence[str]): The normalised units of the dimensions.
            on_demand (bool): Whether only the on-demand prices are read.
            sample (int): The most prices read per priced service of a product.
            limit (int): The most dimensions listed.

        Returns:
            List[DetailDimension]: Each dimension's provider, key, label, unit and currency, and its rows, the most
                rows first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        parameters = DetailParameters(ids=list(ids), units=list(units), on_demand=on_demand, sample=sample, limit=limit)
        rows = await self._rows(self.DIMENSIONS, parameters, "priced dimensions")
        return [(str(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[4]), int(str(row[5]))) for row in rows]
