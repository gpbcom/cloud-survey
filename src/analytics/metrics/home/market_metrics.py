from __future__ import annotations

# Standard Library Imports.
import re
from datetime import datetime
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Pattern, Tuple

# First Party Imports.
from models.cloud.enums import CloudProvider, MarketSegment
from models.drivers.enums import MetricSource, ProviderMetric
from models.drivers.metrics.provider_metric_value import ProviderMetricValue
from models.stats.market_report import MarketReport
from models.stats.market_statistics import MarketStatistics
from storage.exception import StorageError
from storage.storage import Storage

type MeasureKey = Tuple[ProviderMetric, CloudProvider, str]


class HomeMarketMetrics:
    """Turn the stored home market reports into measures of the providers, per quarter.

    Attributes:
        SHARES (ClassVar[Dict[Tuple[str, MarketSegment], ProviderMetric]]): The metric of a source and a segment.
        REVENUE_SOURCE (ClassVar[str]): The source publishing revenues rather than shares.
        PERIOD (ClassVar[Pattern[str]]): The format of a period of a report.
        logger (Logger): The measures logger.

    Notes:
        - Each firm has its own metric: their definitions differ, and they are never spliced.
        - A half-year or a year lands on its closing quarter, and a quarter's own figure wins over it.
        - A source never crawled gives no measure: this is not a failure, only a shorter history.
    """

    SHARES: ClassVar[Dict[Tuple[str, MarketSegment], ProviderMetric]] = {
        ("idc-china", MarketSegment.PUBLIC_IAAS): ProviderMetric.CHINA_SHARE_IDC,
        ("canalys-china", MarketSegment.CLOUD_INFRASTRUCTURE): ProviderMetric.CHINA_SHARE_CANALYS,
        ("caict-china", MarketSegment.PUBLIC_IAAS): ProviderMetric.CHINA_SHARE_CAICT,
        ("china-ai-cloud", MarketSegment.AI_MODEL_CALLS): ProviderMetric.CHINA_MODEL_CALL_SHARE,
        ("iks-russia", MarketSegment.PUBLIC_IAAS): ProviderMetric.RUSSIA_SHARE_IKS,
        ("webhosting-info", MarketSegment.HOSTED_DOMAINS): ProviderMetric.HOME_HOSTED_DOMAINS_SHARE,
    }
    REVENUE_SOURCE: ClassVar[str] = "cnews-russia"
    PERIOD: ClassVar[Pattern[str]] = re.compile(r"^(\d{4})(?:([QH])([1-4]))?$")

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the measures.

        Args:
            logger (Optional[Logger]): The measures logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _quarter(self, period: str) -> Optional[Tuple[str, bool]]:
        """Place the period of a report on its closing quarter.

        Args:
            period (str): The quarter, half-year or year.

        Returns:
            Optional[Tuple[str, bool]]: The quarter, and whether the report is about this very quarter. `None` for a
                period which cannot be read.
        """
        found = self.PERIOD.match(period)
        if found is None:
            self.logger.warning("The period %s of a home market report cannot be read: left out.", period)
            return None
        year, kind, number = found.groups()
        match kind:
            case "Q":
                self.logger.debug("%s is a quarter.", period)
                return period, True
            case "H":
                self.logger.debug("%s is a half-year: placed on its closing quarter.", period)
                return f"{year}Q{int(number) * 2}", False
            case _:
                self.logger.debug("%s is a year: placed on its last quarter.", period)
                return f"{year}Q4", False

    def _keep(
        self,
        kept: Dict[MeasureKey, Tuple[bool, float]],
        key: MeasureKey,
        exact: bool,
        value: float,
    ) -> None:
        """Keep a measure unless a report of that very quarter already gave one.

        Args:
            kept (Dict[MeasureKey, Tuple[bool, float]]): The measures so far, updated.
            key (MeasureKey): The metric, the provider and the quarter.
            exact (bool): Whether the report is about this very quarter.
            value (float): The value.
        """
        known = kept.get(key)
        if known is not None and known[0] and not exact:
            self.logger.debug("%s kept: a report of the quarter gives it.", key)
            return
        kept[key] = (exact, value)

    def _read_shares(
        self, report: MarketReport, metric: ProviderMetric, kept: Dict[MeasureKey, Tuple[bool, float]]
    ) -> None:
        """Keep the shares of the crawled providers of a report.

        Args:
            report (MarketReport): The report.
            metric (ProviderMetric): The metric of its source and segment.
            kept (Dict[MeasureKey, Tuple[bool, float]]): The measures so far, updated.
        """
        placed = self._quarter(report.period)
        if placed is None:
            return
        for share in report.shares:
            provider = share.player.provider
            if provider is not None:
                self._keep(kept, (metric, provider, placed[0]), placed[1], share.share_pct)

    def _read_revenues(self, report: MarketReport, kept: Dict[MeasureKey, Tuple[bool, float]]) -> None:
        """Keep the revenues of the crawled providers of a report.

        Args:
            report (MarketReport): The report.
            kept (Dict[MeasureKey, Tuple[bool, float]]): The measures so far, updated.
        """
        placed = self._quarter(report.period)
        if placed is None:
            return
        for revenue in report.revenues:
            provider = revenue.player.provider
            if provider is not None:
                key = (ProviderMetric.RUSSIA_IAAS_REVENUE, provider, placed[0])
                self._keep(kept, key, placed[1], revenue.amount_bn)

    def _statistics_measures(
        self, source: str, statistics: MarketStatistics, kept: Dict[MeasureKey, Tuple[bool, float]]
    ) -> None:
        """Keep the measures of the stored reports of a source.

        Args:
            source (str): The source.
            statistics (MarketStatistics): Its stored reports.
            kept (Dict[MeasureKey, Tuple[bool, float]]): The measures so far, updated.
        """
        for report in statistics.reports:
            metric = self.SHARES.get((source, report.segment))
            if metric is not None:
                self._read_shares(report, metric, kept)
            if source == self.REVENUE_SOURCE:
                self._read_revenues(report, kept)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def measure(self, storage: Storage, now: datetime) -> List[ProviderMetricValue]:
        """Measure every home market metric, per provider and quarter.

        Args:
            storage (Storage): The open storage.
            now (datetime): When the measures are taken.

        Returns:
            List[ProviderMetricValue]: The measures, source `home-markets`.

        Raises:
            StorageReadError: If the stored reports cannot be read.
        """
        sources = list(dict.fromkeys([*(source for source, _ in self.SHARES), self.REVENUE_SOURCE]))
        kept: Dict[MeasureKey, Tuple[bool, float]] = {}
        for source in sources:
            statistics = await storage.statistics.read(source)
            if statistics is None:
                self.logger.info("The %s source was never crawled: no measure from it.", source)
                continue
            self._statistics_measures(source, statistics, kept)
        self.logger.debug("%d home market measures kept from %d sources.", len(kept), len(sources))
        return [
            ProviderMetricValue(
                provider=key[1],
                period=key[2],
                metric=key[0],
                value=value[1],
                source=MetricSource.HOME_MARKETS,
                fetched_at=now,
            )
            for key, value in sorted(kept.items())
        ]

    async def refresh(self, storage: Storage, now: datetime) -> int:
        """Measure the home market metrics again and store them, replacing the former measures.

        Args:
            storage (Storage): The open storage.
            now (datetime): When the measures are taken.

        Returns:
            int: The measures written.

        Raises:
            StorageReadError: If the stored data cannot be read.
            StorageWriteError: If the measures cannot be written.
        """
        values = await self.measure(storage, now)
        if not values:
            self.logger.warning("No home market measure computed: the former ones are removed.")
        try:
            written = await storage.metrics.replace_source(MetricSource.HOME_MARKETS, values)
        except StorageError as e:
            self.logger.error("The %d home market measures cannot be stored: %s", len(values), e)
            raise
        self.logger.info("%d home market measures stored.", written)
        return written
