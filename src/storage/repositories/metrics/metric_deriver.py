from __future__ import annotations

# Standard Library Imports.
from datetime import UTC, datetime
from logging import Logger, getLogger
from typing import ClassVar, Dict, FrozenSet, List, Optional, Sequence, Tuple

# Third Party Imports.
from sqlalchemy import ColumnElement, Row, Select, Table, and_, exists, func, literal_column, select
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.cloud.enums import CloudProvider, DeliveryMethod, SoftwareCategory
from models.drivers.enums import MetricSource, ProviderMetric
from models.drivers.metrics.provider_metric_value import ProviderMetricValue
from models.stats.market_statistics import MarketStatistics
from storage.engine.database import Database
from storage.exception import StorageReadError
from storage.repositories.statistics_repository import StatisticsRepository
from storage.tables.base import Base
from storage.tables.correspondence.concept_member_row import ConceptMemberRow
from storage.tables.datasets.crawl_row import CrawlRow
from storage.tables.items.product_row import ProductRow
from storage.tables.items.software_row import SoftwareRow

type ProductSpan = Tuple[str, int, int, FrozenSet[str], FrozenSet[str], bool, bool]
type SoftwareSpan = Tuple[str, str, int, int, int]


class MetricDeriver:
    """Compute the criteria and targets of the driver analysis from the crawled data, with their history.

    Attributes:
        STATISTICS_SOURCE (ClassVar[str]): The market statistics read (Synergy Research Group).
        IGNORED_NODES (ClassVar[FrozenSet[str]]): The taxonomy nodes not counted as breadth.
        DOMAIN_SHARES (ClassVar[Dict[ProviderMetric, FrozenSet[str]]]): The domains of each catalogue share.
        DELIVERY_SHARES (ClassVar[Dict[ProviderMetric, DeliveryMethod]]): The delivery of each marketplace share.
        LEADERS (ClassVar[Tuple[CloudProvider, ...]]): The providers the parity is measured against.
        MENTION_PROVIDERS (ClassVar[Dict[str, CloudProvider]]): The provider of each name the articles mention.
        FIRST_INDEX (ClassVar[int]): The number of the first quarter a measure can go on (1900Q1).
        OPEN (ClassVar[int]): The quarter number of an item never deleted (past every quarter).
        QUARTER (ClassVar[str]): The `date_trunc` unit of a quarter, quoted for SQL.
        UTC_ZONE (ClassVar[str]): The time zone the quarters are read in, quoted for SQL.
        database (Database): The open database.
        statistics (StatisticsRepository): The market statistics.
        products (Table): The `products` table.
        software (Table): The `software` table.
        members (Table): The `concept_members` table.
        crawls (Table): The `crawls` table, dating the items without a published added date.
        logger (Logger): The deriver logger.

    Notes:
        - The catalogue and marketplace measures (breadth, mixes, delivery shares, parity) are rebuilt for every
          quarter from the dates the items were added and deleted: an item counts in a quarter when it was added
          by its end and not deleted by then. An item without a published date counts from the first crawl that
          found it, as in the trend charts. Each refresh computes the whole history again, so nothing is lost when
          the former measures are replaced. An item without any date counts from the current quarter, where it is
          certainly listed.
        - Today's taxonomy and today's service matching are applied to the past quarters: a product filed under AI
          now counts as AI in 2015, and the parity of a past quarter uses today's matches.
        - The sizes, the publishers, the added and deleted items, the market share and the revenue are measured by the
          trend charts' own pipeline instead (`TrendMetricBridge`, source `trends`).
        - The mentions are counted from the Synergy articles, per quarter.
    """

    STATISTICS_SOURCE: ClassVar[str] = "synergy"
    IGNORED_NODES: ClassVar[FrozenSet[str]] = frozenset({"other", "unclassified"})
    DOMAIN_SHARES: ClassVar[Dict[ProviderMetric, FrozenSet[str]]] = {
        ProviderMetric.AI_SHARE: frozenset({"ai-machine-learning"}),
        ProviderMetric.DATA_SHARE: frozenset({"databases", "data-analytics"}),
        ProviderMetric.SECURITY_SHARE: frozenset({"security-services", "identity-access"}),
        ProviderMetric.COMPUTE_SHARE: frozenset({"compute", "containers-kubernetes"}),
    }
    DELIVERY_SHARES: ClassVar[Dict[ProviderMetric, DeliveryMethod]] = {
        ProviderMetric.SAAS_SHARE: DeliveryMethod.SAAS,
        ProviderMetric.VM_SHARE: DeliveryMethod.VIRTUAL_MACHINE,
        ProviderMetric.AI_MODEL_SHARE: DeliveryMethod.AI_MODEL,
    }
    LEADERS: ClassVar[Tuple[CloudProvider, ...]] = (CloudProvider.AWS, CloudProvider.AZURE, CloudProvider.GCP)
    MENTION_PROVIDERS: ClassVar[Dict[str, CloudProvider]] = {
        "amazon": CloudProvider.AWS,
        "aws": CloudProvider.AWS,
        "microsoft": CloudProvider.AZURE,
        "azure": CloudProvider.AZURE,
        "google": CloudProvider.GCP,
        "ibm": CloudProvider.IBM,
        "oracle": CloudProvider.ORACLE,
        "alibaba": CloudProvider.ALIBABA,
        "huawei": CloudProvider.HUAWEI,
        "tencent": CloudProvider.TENCENT,
        "baidu": CloudProvider.BAIDU,
        "china telecom": CloudProvider.CTYUN,
        "china mobile": CloudProvider.ECLOUD,
        "ovhcloud": CloudProvider.OVH,
        "scaleway": CloudProvider.SCALEWAY,
        "deutsche telekom": CloudProvider.TCLOUD,
        "yandex": CloudProvider.YANDEX_CLOUD,
    }
    FIRST_INDEX: ClassVar[int] = 1900 * 4
    OPEN: ClassVar[int] = 10_000 * 4
    QUARTER: ClassVar[str] = "'quarter'"
    UTC_ZONE: ClassVar[str] = "'UTC'"

    def __init__(self, database: Database, statistics: StatisticsRepository, logger: Optional[Logger] = None) -> None:
        """Initialize the deriver.

        Args:
            database (Database): The open database.
            statistics (StatisticsRepository): The market statistics.
            logger (Optional[Logger]): The deriver logger.
        """
        self.database = database
        self.statistics = statistics
        self.logger = logger if logger else getLogger(__name__)
        self.products: Table = Base.metadata.tables[ProductRow.__tablename__]
        self.software: Table = Base.metadata.tables[SoftwareRow.__tablename__]
        self.members: Table = Base.metadata.tables[ConceptMemberRow.__tablename__]
        self.crawls: Table = Base.metadata.tables[CrawlRow.__tablename__]
        self.logger.debug("Metric deriver ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _index(self, moment: datetime) -> int:
        """Number the quarter of a moment, read in UTC.

        Args:
            moment (datetime): The moment (a naive one is taken as UTC).

        Returns:
            int: `4 × year + (quarter - 1)`, so that consecutive quarters have consecutive numbers.
        """
        utc = moment.astimezone(UTC) if moment.tzinfo else moment
        return 4 * utc.year + (utc.month - 1) // 3

    def _period(self, index: int) -> str:
        """Write a quarter number.

        Args:
            index (int): The quarter number.

        Returns:
            str: The quarter, `YYYYQn`.
        """
        return f"{index // 4}Q{index % 4 + 1}"

    def _value(self, provider: str, period: str, metric: ProviderMetric, value: float) -> Optional[ProviderMetricValue]:
        """Build a derived measure, for a known provider only.

        Args:
            provider (str): The provider value.
            period (str): The quarter.
            metric (ProviderMetric): The metric.
            value (float): The measure.

        Returns:
            Optional[ProviderMetricValue]: The measure, `None` for an unknown provider.
        """
        if provider not in {known.value for known in CloudProvider}:
            self.logger.warning("The %s of the unknown provider %r is left out.", metric.value, provider)
            return None
        return ProviderMetricValue(
            provider=CloudProvider(provider), period=period, metric=metric, value=value, source=MetricSource.DERIVED
        )

    def _matched(self) -> ColumnElement[bool]:
        """Select the products sharing a service concept with a product of a leader (the parity).

        Returns:
            ColumnElement[bool]: Whether a product has an equivalent at AWS, Azure or Google Cloud.
        """
        products, members = self.products, self.members
        own, other = members.alias("own_member"), members.alias("other_member")
        leader = products.alias("leader_product")
        self.logger.debug("Parity condition built against %s.", ", ".join(provider.value for provider in self.LEADERS))
        return exists(
            select(own.c.product_id)
            .join(other, and_(other.c.concept_id == own.c.concept_id, other.c.product_id != own.c.product_id))
            .join(leader, leader.c.id == other.c.product_id)
            .where(
                own.c.product_id == products.c.id,
                own.c.excluded.is_(False),
                other.c.excluded.is_(False),
                leader.c.deleted_at.is_(None),
                leader.c.provider.in_([provider.value for provider in self.LEADERS]),
                leader.c.provider != products.c.provider,
            )
        )

    def _product_statement(self) -> Select[str, datetime, datetime, List[str], List[str], bool, bool]:
        """Build the statement reading what the catalogue history needs of each product.

        Returns:
            Select[str, datetime, datetime, List[str], List[str], bool, bool]: The provider, the added date (or the
                first crawl), the deleted date, the domains, the categories, whether it is a developer tool and
                whether it has an equivalent at a leader.
        """
        products = self.products
        added = func.coalesce(products.c.added_at, self.crawls.c.started_at).label("added")
        developer = (products.c.categories.any_() == SoftwareCategory.DEVELOPER_TOOL.value).label("developer")
        self.logger.debug("Product history statement built.")
        return select(
            products.c.provider,
            added,
            products.c.deleted_at,
            products.c.service_domains,
            products.c.service_categories,
            developer,
            self._matched().label("matched"),
        ).select_from(products.outerjoin(self.crawls, self.crawls.c.id == products.c.first_crawl_id))

    def _software_statement(self) -> Select[str, str, datetime, datetime, int]:
        """Build the statement counting the marketplace software per provider, delivery and quarters of their dates.

        Returns:
            Select[str, str, datetime, datetime, int]: The provider, the delivery, the quarter it was added (or first
                crawled), the quarter it was deleted (none when listed) and the number of software.
        """
        software = self.software
        unit: ColumnElement[str] = literal_column(self.QUARTER)
        zone: ColumnElement[str] = literal_column(self.UTC_ZONE)
        added = func.date_trunc(unit, func.timezone(zone, func.coalesce(software.c.added_at, self.crawls.c.started_at)))
        deleted = func.date_trunc(unit, func.timezone(zone, software.c.deleted_at))
        self.logger.debug("Software history statement built.")
        return (
            select(
                software.c.provider, software.c.delivery, added.label("added"), deleted.label("deleted"), func.count()
            )
            .select_from(software.outerjoin(self.crawls, self.crawls.c.id == software.c.first_crawl_id))
            .group_by(software.c.provider, software.c.delivery, added, deleted)
        )

    def _product_spans(
        self, rows: Sequence[Row[str, datetime, datetime, List[str], List[str], bool, bool]], now: int
    ) -> List[ProductSpan]:
        """Turn the product rows into the quarters each product is listed in.

        Args:
            rows (Sequence[Row[...]]): The rows of `_product_statement`.
            now (int): The number of the current quarter (the first one of an undated product).

        Returns:
            List[ProductSpan]: The provider, the first quarter it is listed at the end of, the quarter it is gone at
                the end of (`OPEN` when listed), its domains and categories (the ignored nodes left out), and its
                developer and parity flags.
        """
        spans: List[ProductSpan] = []
        undated = 0
        for provider, added, deleted, domains, categories, developer, matched in rows:
            undated += int(added is None)
            spans.append(
                (
                    str(provider),
                    max(self._index(added), self.FIRST_INDEX) if added is not None else now,
                    self._index(deleted) if deleted is not None else self.OPEN,
                    frozenset(domains or ()) - self.IGNORED_NODES,
                    frozenset(categories or ()) - self.IGNORED_NODES,
                    bool(developer),
                    bool(matched),
                )
            )
        if undated:
            self.logger.warning(
                "%d products have neither an added date nor a first crawl: they count from the current quarter.",
                undated,
            )
        self.logger.debug("%d products dated for the catalogue history.", len(spans))
        return spans

    def _catalogue_history(self, spans: List[ProductSpan], now: int, parity: bool) -> List[ProviderMetricValue]:
        """Measure the breadth and the mix of each catalogue at the end of every quarter it is listed in.

        Args:
            spans (List[ProductSpan]): The quarters each product is listed in.
            now (int): The number of the current quarter (the last one measured).
            parity (bool): Whether the services were matched, so that the parity is measured too.

        Returns:
            List[ProviderMetricValue]: The domains, the categories, the domain and developer shares and the parity of
                each provider and quarter.
        """
        by_provider: Dict[str, List[ProductSpan]] = {}
        for span in spans:
            by_provider.setdefault(span[0], []).append(span)
        values: List[ProviderMetricValue] = []
        for provider, owned in sorted(by_provider.items()):
            for index in range(min(span[1] for span in owned), now + 1):
                listed = [span for span in owned if span[1] <= index < span[2]]
                if not listed:
                    continue
                count = len(listed)
                measures: Dict[ProviderMetric, float] = {
                    ProviderMetric.DOMAINS: len(frozenset().union(*(span[3] for span in listed))),
                    ProviderMetric.CATEGORIES: len(frozenset().union(*(span[4] for span in listed))),
                    ProviderMetric.DEVELOPER_SHARE: sum(span[5] for span in listed) / count,
                }
                for metric, slugs in self.DOMAIN_SHARES.items():
                    measures[metric] = sum(1 for span in listed if span[3] & slugs) / count
                if parity:
                    measures[ProviderMetric.PARITY] = sum(span[6] for span in listed) / count
                period = self._period(index)
                values += [
                    measure
                    for metric, value in measures.items()
                    if (measure := self._value(provider, period, metric, float(value))) is not None
                ]
        self.logger.info("Catalogue history of %d providers: %d measures.", len(by_provider), len(values))
        return values

    def _marketplace_history(
        self, rows: Sequence[Row[str, str, datetime, datetime, int]], now: int
    ) -> List[ProviderMetricValue]:
        """Measure the delivery mix of each marketplace at the end of every quarter it is listed in.

        Args:
            rows (Sequence[Row[...]]): The rows of `_software_statement`.
            now (int): The number of the current quarter (the last one measured).

        Returns:
            List[ProviderMetricValue]: The SaaS, VM and AI-model shares of each provider and quarter.
        """
        by_provider: Dict[str, List[SoftwareSpan]] = {}
        undated = 0
        for provider, delivery, added, deleted, count in rows:
            undated += int(count) if added is None else 0
            first = max(self._index(added), self.FIRST_INDEX) if added is not None else now
            gone = self._index(deleted) if deleted is not None else self.OPEN
            by_provider.setdefault(str(provider), []).append((str(provider), str(delivery), first, gone, int(count)))
        if undated:
            self.logger.warning(
                "%d software have neither an added date nor a first crawl: they count from the current quarter.",
                undated,
            )
        values: List[ProviderMetricValue] = []
        for provider, groups in sorted(by_provider.items()):
            for index in range(min(group[2] for group in groups), now + 1):
                listed = [group for group in groups if group[2] <= index < group[3]]
                total = sum(group[4] for group in listed)
                if not total:
                    continue
                period = self._period(index)
                for metric, delivery in self.DELIVERY_SHARES.items():
                    share = sum(group[4] for group in listed if group[1] == delivery.value) / total
                    if (measure := self._value(provider, period, metric, share)) is not None:
                        values.append(measure)
        self.logger.info("Marketplace history of %d providers: %d measures.", len(by_provider), len(values))
        return values

    def _synergy(self, statistics: Optional[MarketStatistics]) -> List[ProviderMetricValue]:
        """Count the providers the market statistics articles mention, per quarter.

        Args:
            statistics (Optional[MarketStatistics]): The stored market statistics.

        Returns:
            List[ProviderMetricValue]: The quarterly mentions of the providers Synergy names.
        """
        if statistics is None:
            self.logger.warning("No %s statistics stored: no mention derived.", self.STATISTICS_SOURCE)
            return []
        mentions: Dict[Tuple[CloudProvider, str], int] = {}
        for report in statistics.reports:
            if not ProviderMetricValue.PERIOD.match(report.period):
                continue
            for mention in report.mentions:
                named = self.MENTION_PROVIDERS.get(mention.name.casefold())
                if named is not None:
                    mentions[(named, report.period)] = mentions.get((named, report.period), 0) + 1
        values = [
            ProviderMetricValue(
                provider=provider,
                period=period,
                metric=ProviderMetric.MENTIONS,
                value=count,
                source=MetricSource.SYNERGY,
            )
            for (provider, period), count in sorted(mentions.items())
        ]
        self.logger.debug("%d Synergy mention counts read from %d reports.", len(values), len(statistics.reports))
        return values

    ############################
    # Publicly Exposed Methods #
    ############################

    async def derive(self, now: datetime) -> List[ProviderMetricValue]:
        """Compute every derived measure, with its whole history.

        Args:
            now (datetime): When the measures are computed (the last quarter measured is its quarter).

        Returns:
            List[ProviderMetricValue]: The derived measures (source derived), then the Synergy ones (source synergy).

        Raises:
            StorageReadError: If the crawled data cannot be read.
        """
        current = self._index(now)
        self.logger.debug("Deriving the provider metrics up to %s.", self._period(current))
        try:
            async with self.database.connect() as connection:
                parity = bool(await connection.scalar(select(func.count()).select_from(self.members)))
                if not parity:
                    self.logger.debug("No service concept stored: the parity is not derived.")
                products = (await connection.execute(self._product_statement())).all()
                software = (await connection.execute(self._software_statement())).all()
        except SQLAlchemyError as e:
            self.logger.error("The provider metrics cannot be derived: %s", e)
            raise StorageReadError("provider metrics", str(e)) from e
        values = self._catalogue_history(self._product_spans(products, current), current, parity)
        values += self._marketplace_history(software, current)
        values += self._synergy(await self.statistics.read(self.STATISTICS_SOURCE))
        if not values:
            self.logger.warning("No provider metric derived: nothing is crawled yet.")
        self.logger.info("%d provider metrics derived up to %s.", len(values), self._period(current))
        return values
