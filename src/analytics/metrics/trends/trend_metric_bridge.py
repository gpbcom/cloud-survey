from __future__ import annotations

# Standard Library Imports.
import math
import re
from datetime import datetime
from logging import Logger, getLogger
from typing import ClassVar, Dict, FrozenSet, List, Optional, Pattern, Tuple

# First Party Imports.
from analytics.pipeline.statistics_series import StatisticsSeries
from analytics.pipeline.trend_loader import TrendLoader
from analytics.series.axis_rules import AxisRules
from analytics.series.time_axis import TimeAxis
from models.cloud.enums import CloudProvider
from models.companies.enums import CompanyIndicator, FinancialGranularity
from models.drivers.enums import MetricSource, ProviderMetric
from models.drivers.metrics.provider_metric_value import ProviderMetricValue
from models.stats.market_statistics import MarketStatistics
from models.storage.enums import DatasetKind
from models.storage.pages.item_query import ItemQuery
from models.trends.chart_axes import ChartAxes
from models.trends.enums import COMPANY_METRICS, ChartMetric, ChartScope, MetricKind, SeriesGrouping
from models.trends.metric_series import MetricSeries
from storage.exception import StorageError
from storage.storage import Storage

type PointRank = Tuple[int, int]


class TrendMetricBridge:
    """Measure the providers with the trend charts' own pipeline, for the "Rise drivers" analysis.

    Attributes:
        SCOPE (ClassVar[ChartScope]): The charts whose y metrics are measured (the Analysis tab's general trends).
        METRICS (ClassVar[Dict[ChartMetric, ProviderMetric]]): The provider metric each chart metric is stored as.
        GRANULARITIES (ClassVar[Tuple[FinancialGranularity, ...]]): The periods of a company flow, the preferred
            first: the trailing twelve months, then the fiscal year where the quarters are missing.
        LEVEL_GRANULARITIES (ClassVar[Tuple[FinancialGranularity, ...]]): The periods of a company level, the
            preferred first: the value at the quarter end, then at the fiscal year end.
        LEVELS (ClassVar[FrozenSet[CompanyIndicator]]): The company indicators read at a date (balances, values and
            their ratios), which have no trailing twelve months.
        QUARTERLY (ClassVar[Pattern[str]]): The format of a quarterly market report period.
        statistics_source (str): The market statistics source of the share and the revenue.
        loader (TrendLoader): The trend charts' loader.
        statistics (StatisticsSeries): The builder of the market statistics series.
        rules (AxisRules): The rules repairing the chart axes.
        time (TimeAxis): The time axis, naming the quarter of each point.
        logger (Logger): The bridge logger.

    Notes:
        - Every y metric of the general trends card becomes a provider metric (source `trends`), with the figures the
          charts draw: one series per provider, one point per quarter. The catalogue and marketplace sizes are
          rebuilt from the item dates, so they have a full history, not only the current quarter.
        - The share and the revenue are read from the quarterly market reports only: a half-year or a year cannot
          go in a quarter, and its revenue covers more than a quarter.
        - A company figure goes to every provider the company runs (AWS gets Amazon's). In a quarter, a trailing
          twelve months figure wins over a fiscal year, and a filed figure over an estimate: both cover twelve
          months, so the series stays comparable. A level (assets, debt, cash, their ratios, the market
          capitalisation, the enterprise value) is its value at the quarter end, the fiscal year end filling the
          quarters without one. Dated points (employees, funding, valuations) come with either.
    """

    SCOPE: ClassVar[ChartScope] = ChartScope.ANALYSIS
    METRICS: ClassVar[Dict[ChartMetric, ProviderMetric]] = {
        ChartMetric.MARKETPLACE_SIZE: ProviderMetric.MARKETPLACE_SIZE,
        ChartMetric.CATALOGUE_SIZE: ProviderMetric.PRODUCTS,
        ChartMetric.PUBLISHERS: ProviderMetric.PUBLISHERS,
        ChartMetric.SHARE: ProviderMetric.MARKET_SHARE,
        ChartMetric.REVENUE: ProviderMetric.REVENUE,
        ChartMetric.PRODUCTS_ADDED: ProviderMetric.LAUNCHES,
        ChartMetric.PRODUCTS_DELETED: ProviderMetric.DELETIONS,
        ChartMetric.PRODUCTS_UPDATED: ProviderMetric.PRODUCTS_UPDATED,
        ChartMetric.SOFTWARE_ADDED: ProviderMetric.NEW_LISTINGS,
        ChartMetric.SOFTWARE_DELETED: ProviderMetric.SOFTWARE_DELETED,
        ChartMetric.SOFTWARE_UPDATED: ProviderMetric.SOFTWARE_UPDATED,
        **{metric: ProviderMetric(metric.value) for metric in COMPANY_METRICS},
    }
    GRANULARITIES: ClassVar[Tuple[FinancialGranularity, ...]] = (FinancialGranularity.TTM, FinancialGranularity.YEAR)
    LEVEL_GRANULARITIES: ClassVar[Tuple[FinancialGranularity, ...]] = (
        FinancialGranularity.QUARTER,
        FinancialGranularity.YEAR,
    )
    LEVELS: ClassVar[FrozenSet[CompanyIndicator]] = frozenset(
        {
            CompanyIndicator.CASH,
            CompanyIndicator.CURRENT_RATIO,
            CompanyIndicator.DEBT_TO_EQUITY,
            CompanyIndicator.ENTERPRISE_VALUE,
            CompanyIndicator.MARKET_CAP,
            CompanyIndicator.NET_DEBT,
            CompanyIndicator.QUICK_RATIO,
            CompanyIndicator.TOTAL_ASSETS,
            CompanyIndicator.TOTAL_DEBT,
            CompanyIndicator.TOTAL_EQUITY,
            CompanyIndicator.WORKING_CAPITAL,
        }
    )
    QUARTERLY: ClassVar[Pattern[str]] = re.compile(r"^\d{4}Q[1-4]$")

    def __init__(self, statistics_source: str = "synergy", logger: Optional[Logger] = None) -> None:
        """Initialize the bridge.

        Args:
            statistics_source (str): The market statistics source of the share and the revenue.
            logger (Optional[Logger]): The bridge logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.statistics_source = statistics_source
        self.loader = TrendLoader(statistics_source, self.logger)
        self.statistics = StatisticsSeries(self.logger)
        self.rules = AxisRules(self.logger)
        self.time = TimeAxis(self.logger)
        self.logger.debug(
            "Trend metric bridge ready: %d chart metrics, statistics of %s.", len(self.METRICS), statistics_source
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _axes(self, metric: ChartMetric, granularity: FinancialGranularity) -> ChartAxes:
        """Build the axes of a chart of one metric per provider and quarter.

        Args:
            metric (ChartMetric): The y metric.
            granularity (FinancialGranularity): The period of the company figures.

        Returns:
            ChartAxes: The axes, the amounts in US dollars so that providers compare.
        """
        self.logger.debug("Axes of %s per provider and quarter (%s figures).", metric.value, granularity.value)
        return ChartAxes(
            scope=self.SCOPE,
            x=ChartMetric.QUARTER,
            y=metric,
            series_by=SeriesGrouping.PROVIDER,
            granularity=granularity,
            in_usd=True,
        )

    def _quarterly(self, statistics: Optional[MarketStatistics]) -> Optional[MarketStatistics]:
        """Keep the quarterly market reports only.

        Args:
            statistics (Optional[MarketStatistics]): The stored statistics, `None` when never crawled.

        Returns:
            Optional[MarketStatistics]: The statistics of the quarters, `None` when never crawled.
        """
        if statistics is None:
            self.logger.warning("No %s statistics stored: no market share nor revenue.", self.statistics_source)
            return None
        reports = [report for report in statistics.reports if self.QUARTERLY.match(report.period)]
        self.logger.debug("%d of %d market reports are quarterly.", len(reports), len(statistics.reports))
        return statistics.model_copy(update={"reports": reports})

    async def _series(
        self,
        storage: Storage,
        metric: ChartMetric,
        granularity: FinancialGranularity,
        statistics: Optional[MarketStatistics],
    ) -> List[MetricSeries]:
        """Read the per-provider series of a metric, as the chart draws them.

        Args:
            storage (Storage): The open storage.
            metric (ChartMetric): The y metric.
            granularity (FinancialGranularity): The period of the company figures.
            statistics (Optional[MarketStatistics]): The quarterly market statistics.

        Returns:
            List[MetricSeries]: One series per provider (and basis for a company figure), empty when the chart
                cannot draw the metric per provider and quarter.

        Raises:
            StorageReadError: If the stored data cannot be read.
        """
        if metric.source is DatasetKind.STATISTICS:
            self.logger.debug("%s read from the quarterly market reports.", metric.value)
            return self.statistics.provider_series(statistics, metric, SeriesGrouping.PROVIDER)
        axes = self._axes(metric, granularity)
        repaired = self.rules.repair(axes)
        if repaired.y is not metric or repaired.series_by is not SeriesGrouping.PROVIDER:
            self.logger.error(
                "The trend charts cannot draw %s per provider and quarter (repaired to %s by %s): not measured.",
                metric.value,
                repaired.y.value,
                repaired.series_by.value,
            )
            return []
        result = await self.loader.load(storage, axes, ItemQuery())
        self.logger.debug("%d series of %s read (%s figures).", len(result.series), metric.value, granularity.value)
        return result.series

    def _keep(
        self,
        kept: Dict[Tuple[CloudProvider, str], Tuple[PointRank, float]],
        series: List[MetricSeries],
        rank: int,
    ) -> int:
        """Keep the points of series, a point per provider and quarter, the best ranked one.

        Args:
            kept (Dict[Tuple[CloudProvider, str], Tuple[PointRank, float]]): The points kept so far, updated.
            series (List[MetricSeries]): The series read.
            rank (int): The rank of their period (0 the preferred).

        Returns:
            int: The points left out (not a provider, not a finite value, or a quarter before 1900).
        """
        providers = {provider.value: provider for provider in CloudProvider}
        dropped = 0
        before = len(kept)
        for one in series:
            provider = providers.get(one.key)
            if provider is None:
                dropped += len(one.points)
                continue
            for point in one.points:
                period = self.time.label(ChartMetric.QUARTER, point.x)
                if not math.isfinite(point.y) or not ProviderMetricValue.PERIOD.match(period):
                    dropped += 1
                    continue
                key = (provider, period)
                order = (rank, int(one.estimate))
                if key not in kept or order < kept[key][0]:
                    kept[key] = (order, point.y)
        self.logger.debug(
            "%d series of rank %d: %d new quarters kept, %d points left out.",
            len(series),
            rank,
            len(kept) - before,
            dropped,
        )
        return dropped

    ############################
    # Publicly Exposed Methods #
    ############################

    async def measure(self, storage: Storage, now: datetime) -> List[ProviderMetricValue]:
        """Measure every metric of the general trends card, per provider and quarter.

        Args:
            storage (Storage): The open storage.
            now (datetime): When the measures are taken (their read time).

        Returns:
            List[ProviderMetricValue]: The measures, source `trends`.

        Raises:
            StorageReadError: If the stored data cannot be read.
        """
        metrics = [metric for metric in self.rules.Y_METRICS[self.SCOPE] if metric.kind is MetricKind.NUMERIC]
        self.logger.debug("Measuring %d trend chart metrics per provider and quarter.", len(metrics))
        needs = any(metric.source is DatasetKind.STATISTICS for metric in metrics)
        try:
            statistics = self._quarterly(await storage.statistics.read(self.statistics_source)) if needs else None
        except StorageError as e:
            self.logger.error(
                "The %s statistics cannot be read for the trend chart metrics: %s", self.statistics_source, e
            )
            raise
        values: List[ProviderMetricValue] = []
        for metric in metrics:
            stored = self.METRICS.get(metric)
            if stored is None:
                self.logger.error("The trend chart metric %s has no provider metric: not measured.", metric.value)
                continue
            match metric.indicator:
                case None:
                    self.logger.info("%s is a provider metric: its chart is read once.", metric.value)
                    granularities = self.GRANULARITIES[:1]
                case indicator if indicator in self.LEVELS:
                    self.logger.info("%s is a level: its quarter-end values are read first.", metric.value)
                    granularities = self.LEVEL_GRANULARITIES
                case _:
                    self.logger.info("%s is a flow: its trailing twelve months are read first.", metric.value)
                    granularities = self.GRANULARITIES
            kept: Dict[Tuple[CloudProvider, str], Tuple[PointRank, float]] = {}
            dropped = 0
            for rank, granularity in enumerate(granularities):
                try:
                    series = await self._series(storage, metric, granularity, statistics)
                except StorageError as e:
                    self.logger.error("The %s series of %s cannot be read: %s", granularity.value, metric.value, e)
                    raise
                dropped += self._keep(kept, series, rank)
            if dropped:
                self.logger.warning(
                    "%d points of %s left out (not a provider, not a number, or before 1900).", dropped, metric.value
                )
            if not kept:
                self.logger.warning("The trend charts draw no %s per provider: nothing measured.", metric.value)
            values.extend(
                ProviderMetricValue(
                    provider=provider,
                    period=period,
                    metric=stored,
                    value=value,
                    source=MetricSource.TRENDS,
                    fetched_at=now,
                )
                for (provider, period), (_, value) in sorted(kept.items())
            )
        self.logger.info("%d trend chart measures of %d metrics.", len(values), len(metrics))
        return values

    async def refresh(self, storage: Storage, now: datetime) -> int:
        """Measure every metric of the general trends card again and store it, replacing the former measures.

        Args:
            storage (Storage): The open storage.
            now (datetime): When the measures are taken.

        Returns:
            int: The measures written.

        Raises:
            StorageReadError: If the stored data cannot be read.
            StorageWriteError: If the measures cannot be written.
        """
        self.logger.debug("Refreshing the trend chart measures at %s.", now.isoformat())
        values = await self.measure(storage, now)
        if not values:
            self.logger.warning("No trend chart measure computed: the former ones are removed.")
        try:
            written = await storage.metrics.replace_source(MetricSource.TRENDS, values)
        except StorageError as e:
            self.logger.error("The %d trend chart measures cannot be stored: %s", len(values), e)
            raise
        self.logger.info("%d trend chart measures stored.", written)
        return written
