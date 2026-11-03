from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, FrozenSet, List, Optional, Tuple

# First Party Imports.
from analytics.pipeline.companies.company_links import CompanyLinks
from analytics.series.time_axis import TimeAxis
from models.companies.enums import CompanyIndicator, FinancialGranularity, IndicatorUnit
from models.companies.values.indicator_value import IndicatorValue
from models.trends.chart_axes import ChartAxes
from models.trends.enums import ChartMetric, SeriesGrouping
from models.trends.metric_point import MetricPoint
from models.trends.metric_series import MetricSeries
from storage.storage import Storage


class CompanySeries:
    """Read the series of a company metric: the stored indicators of the companies, per company or per provider.

    Attributes:
        GAPS (ClassVar[Dict[FinancialGranularity, float]]): The longest distance joined by a line, in months, by
            period: a missing year or quarter breaks the line (and its rate of change).
        DATED (ClassVar[FrozenSet[CompanyIndicator]]): The indicators stated at a date, drawn as dots.
        ESTIMATES (ClassVar[Tuple[str, ...]]): The markers of an estimate or a run-rate in the inputs of a point.
        time (TimeAxis): The time axis.
        logger (Logger): The reader logger.

    Notes:
        - A point sits at the last day of its period (a fiscal year ending in March sits in March).
        - A company reporting in several currencies over time gets a series per currency: amounts of two currencies
          are never joined. Estimates and run-rates (researched figures a third party estimated, annualized revenues)
          are a series of their own, drawn as dots, never joined to the filed figures.
        - The indicators of the companies come from `CRAWLER_SOURCE=companies`
          (`docs/analysis/company-financials-and-rd.md`).
    """

    GAPS: ClassVar[Dict[FinancialGranularity, float]] = {
        FinancialGranularity.YEAR: 13.2,
        FinancialGranularity.QUARTER: 3.3,
        FinancialGranularity.TTM: 3.3,
    }
    DATED: ClassVar[FrozenSet[CompanyIndicator]] = frozenset(
        {
            CompanyIndicator.EMPLOYEES,
            CompanyIndicator.FUNDING_TOTAL,
            CompanyIndicator.VALUATION,
            CompanyIndicator.REVENUE_RUN_RATE,
        }
    )
    ESTIMATES: ClassVar[Tuple[str, ...]] = ("reported:estimate", "reported:run-rate")

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.time = TimeAxis()

    ############################
    # Internal Helpers Methods #
    ############################

    def _granularities(self, indicator: CompanyIndicator, axes: ChartAxes) -> List[FinancialGranularity]:
        """Get the periods read for an indicator.

        Args:
            indicator (CompanyIndicator): The indicator.
            axes (ChartAxes): The chart axes, naming the period picked.

        Returns:
            List[FinancialGranularity]: The period picked and the points stated at a date (the funding rounds by
                year).
        """
        if indicator is CompanyIndicator.FUNDING_RAISED:
            return [FinancialGranularity.YEAR]
        return [axes.granularity, FinancialGranularity.INSTANT]

    def _is_estimate(self, point: IndicatorValue) -> bool:
        """Tell whether a point rests on an estimate or a run-rate.

        Args:
            point (IndicatorValue): The point.

        Returns:
            bool: Whether its inputs name one.
        """
        return any(marker in point.inputs for marker in self.ESTIMATES)

    def _keys(self, company: str, axes: ChartAxes, links: CompanyLinks) -> List[str]:
        """Get the series keys of a company.

        Args:
            company (str): The company key.
            axes (ChartAxes): The chart axes.
            links (CompanyLinks): The providers of each company.

        Returns:
            List[str]: The company itself for a chart per company, the providers it runs otherwise.
        """
        return [company] if axes.series_by is SeriesGrouping.COMPANY else links.providers_of(company)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def series(
        self, storage: Storage, metric: ChartMetric, axes: ChartAxes, links: CompanyLinks
    ) -> List[MetricSeries]:
        """Read the series of a company metric.

        Args:
            storage (Storage): The open storage.
            metric (ChartMetric): A company metric.
            axes (ChartAxes): The chart axes (the companies, the period, the currency).
            links (CompanyLinks): The providers of each company.

        Returns:
            List[MetricSeries]: One series per company (or provider), currency and basis (filed or estimated), in
                increasing x order.

        Raises:
            StorageReadError: If the stored indicators cannot be read.
        """
        indicator = metric.indicator
        if indicator is None:
            self.logger.error("The metric %s is not a company metric: no company series.", metric.value)
            return []
        companies = links.companies(axes)
        if not companies:
            self.logger.warning("No company to draw the %s of.", indicator.value)
            return []
        points = await storage.indicators.list(companies, indicator, self._granularities(indicator, axes))
        grouped: Dict[Tuple[str, Optional[str], bool], Dict[float, float]] = {}
        for point in points:
            amount = point.unit is IndicatorUnit.CURRENCY
            value = point.value_usd if axes.in_usd and amount else point.value
            if value is None:
                continue
            currency = ("USD" if axes.in_usd else point.currency) if amount else None
            at = self.time.ordinal(point.period_end)
            for key in self._keys(point.company, axes, links):
                grouped.setdefault((key, currency, self._is_estimate(point)), {})[at] = value
        gap = self.GAPS.get(axes.granularity)
        series = [
            MetricSeries(
                key=key,
                currency=currency,
                estimate=estimate,
                dots=estimate or indicator in self.DATED,
                gap=gap,
                points=[MetricPoint(x=at, y=value) for at, value in sorted(values.items())],
            )
            for (key, currency, estimate), values in grouped.items()
        ]
        self.logger.debug(
            "%d series of %s for %d companies (%d points).", len(series), indicator.value, len(companies), len(points)
        )
        return series
