from __future__ import annotations

from datetime import UTC, datetime
from typing import Callable, Dict, List, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.metrics.trends.trend_metric_bridge import TrendMetricBridge
from analytics.series.time_axis import TimeAxis
from models.cloud.enums import CloudProvider, MarketPlayer
from models.companies.enums import FinancialGranularity
from models.drivers.enums import MetricSource, ProviderMetric
from models.drivers.metrics.provider_metric_value import ProviderMetricValue
from models.stats.market_report import MarketReport
from models.stats.market_statistics import MarketStatistics
from models.trends.enums import ChartMetric, MetricKind
from models.trends.metric_point import MetricPoint
from models.trends.metric_series import MetricSeries
from models.trends.trend_result import TrendResult

NOW = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)
AWS = CloudProvider.AWS
TTM, YEAR = FinancialGranularity.TTM, FinancialGranularity.YEAR
TIME = TimeAxis()

type Measures = Dict[Tuple[ProviderMetric, CloudProvider, str], float]


def at(year: int, month: int) -> float:
    """The ordinal of a month's start, as the charts place a quarter bucket or a fiscal period end."""
    return TIME.month(year, month)


def line(key: str, points: List[Tuple[float, float]], estimate: bool = False) -> MetricSeries:
    return MetricSeries(key=key, estimate=estimate, points=[MetricPoint(x=x, y=y) for x, y in points])


@pytest.fixture
def statistics(make_report: Callable[..., MarketReport]) -> MarketStatistics:
    return MarketStatistics(
        source="synergy",
        crawled_at=NOW,
        reports=[
            make_report("2026Q2", [(MarketPlayer.AMAZON, 28), (MarketPlayer.IBM, 2)], market_size_bn=140),
            make_report("2025H1", [(MarketPlayer.AMAZON, 30)], market_size_bn=200),
        ],
    )


@pytest.fixture
def charts() -> Dict[Tuple[ChartMetric, FinancialGranularity], TrendResult]:
    return {
        (ChartMetric.CATALOGUE_SIZE, TTM): TrendResult(
            series=[
                line(AWS.value, [(at(2026, 6), 312), (at(2026, 9), 317)]),
                line("not-a-provider", [(at(2026, 6), 1)]),
            ]
        ),
        (ChartMetric.COMPANY_EBITDA, TTM): TrendResult(series=[line(AWS.value, [(at(2026, 6), 168.9e9)])]),
        (ChartMetric.COMPANY_EBITDA, YEAR): TrendResult(
            series=[line(AWS.value, [(at(2026, 6), 150e9), (at(2025, 12), 140e9)])]
        ),
        (ChartMetric.COMPANY_REVENUE, TTM): TrendResult(
            series=[line(AWS.value, [(at(2026, 6), 600e9)], estimate=True), line(AWS.value, [(at(2026, 6), 650e9)])]
        ),
        (ChartMetric.COMPANY_TOTAL_ASSETS, FinancialGranularity.QUARTER): TrendResult(
            series=[line(AWS.value, [(at(2026, 3), 600e9), (at(2026, 6), 620e9)])]
        ),
        (ChartMetric.COMPANY_TOTAL_ASSETS, YEAR): TrendResult(series=[line(AWS.value, [(at(2025, 12), 580e9)])]),
        (ChartMetric.COMPANY_TOTAL_ASSETS, TTM): TrendResult(series=[line(AWS.value, [(at(2026, 6), 1.0)])]),
        (ChartMetric.COMPANY_EMPLOYEES, YEAR): TrendResult(
            series=[line(AWS.value, [(at(1879, 12), 3), (at(2024, 12), float("nan")), (at(2025, 12), 1.55e6)])]
        ),
    }


async def measured(
    statistics: MarketStatistics, charts: Dict[Tuple[ChartMetric, FinancialGranularity], TrendResult]
) -> Tuple[List[ProviderMetricValue], Measures]:
    bridge = TrendMetricBridge()
    storage = MagicMock()
    storage.statistics.read = AsyncMock(return_value=statistics)
    bridge.loader.load = AsyncMock(  # type: ignore[method-assign]
        side_effect=lambda _storage, axes, _query: charts.get((axes.y, axes.granularity), TrendResult())
    )
    values = await bridge.measure(storage, NOW)
    return values, {(value.metric, value.provider, value.period): value.value for value in values}


class TestTrendMetricBridge:
    def test_every_chart_metric_of_the_analysis_has_its_provider_metric(self) -> None:
        bridge = TrendMetricBridge()
        numeric = [metric for metric in bridge.rules.Y_METRICS[bridge.SCOPE] if metric.kind is MetricKind.NUMERIC]

        assert set(numeric) == set(TrendMetricBridge.METRICS)
        assert len(set(TrendMetricBridge.METRICS.values())) == len(TrendMetricBridge.METRICS), "one each"

    async def test_the_chart_points_become_quarterly_measures(
        self, statistics: MarketStatistics, charts: Dict[Tuple[ChartMetric, FinancialGranularity], TrendResult]
    ) -> None:
        values, by_key = await measured(statistics, charts)

        assert by_key[(ProviderMetric.PRODUCTS, AWS, "2026Q2")] == 312
        assert by_key[(ProviderMetric.PRODUCTS, AWS, "2026Q3")] == 317
        assert {value.source for value in values} == {MetricSource.TRENDS}
        assert {value.fetched_at for value in values} == {NOW}
        assert all(value.provider in CloudProvider for value in values), "the unknown series key is left out"

    async def test_a_twelve_month_figure_wins_and_a_fiscal_year_fills_the_gaps(
        self, statistics: MarketStatistics, charts: Dict[Tuple[ChartMetric, FinancialGranularity], TrendResult]
    ) -> None:
        _, by_key = await measured(statistics, charts)

        assert by_key[(ProviderMetric.COMPANY_EBITDA, AWS, "2026Q2")] == 168.9e9, "the trailing twelve months win"
        assert by_key[(ProviderMetric.COMPANY_EBITDA, AWS, "2025Q4")] == 140e9, "the fiscal year fills its quarter"
        assert by_key[(ProviderMetric.COMPANY_REVENUE, AWS, "2026Q2")] == 650e9, "a filed figure beats an estimate"

    async def test_a_level_is_read_at_each_quarter_end(
        self, statistics: MarketStatistics, charts: Dict[Tuple[ChartMetric, FinancialGranularity], TrendResult]
    ) -> None:
        _, by_key = await measured(statistics, charts)

        assets = {
            period: value
            for (metric, _, period), value in by_key.items()
            if metric is ProviderMetric.COMPANY_TOTAL_ASSETS
        }
        assert assets == {"2025Q4": 580e9, "2026Q1": 600e9, "2026Q2": 620e9}, "quarter ends, the year filling, no TTM"

    async def test_invalid_points_are_left_out(
        self, statistics: MarketStatistics, charts: Dict[Tuple[ChartMetric, FinancialGranularity], TrendResult]
    ) -> None:
        _, by_key = await measured(statistics, charts)

        employees = {
            period: value for (metric, _, period), value in by_key.items() if metric is ProviderMetric.COMPANY_EMPLOYEES
        }
        assert employees == {"2025Q4": 1.55e6}, "a quarter before 1900 and a missing value are left out"

    async def test_the_share_and_the_revenue_come_from_the_quarterly_reports_only(
        self, statistics: MarketStatistics, charts: Dict[Tuple[ChartMetric, FinancialGranularity], TrendResult]
    ) -> None:
        _, by_key = await measured(statistics, charts)

        assert by_key[(ProviderMetric.MARKET_SHARE, AWS, "2026Q2")] == 28
        assert by_key[(ProviderMetric.REVENUE, AWS, "2026Q2")] == pytest.approx(0.28 * 140)
        assert (ProviderMetric.MARKET_SHARE, AWS, "2025Q2") not in by_key, "a half-year is not a quarter"
        assert by_key[(ProviderMetric.MARKET_SHARE, CloudProvider.IBM, "2026Q2")] == 2, "every player of a provider"

    async def test_without_statistics_the_other_metrics_are_still_measured(
        self, charts: Dict[Tuple[ChartMetric, FinancialGranularity], TrendResult]
    ) -> None:
        bridge = TrendMetricBridge()
        storage = MagicMock()
        storage.statistics.read = AsyncMock(return_value=None)
        bridge.loader.load = AsyncMock(  # type: ignore[method-assign]
            side_effect=lambda _storage, axes, _query: charts.get((axes.y, axes.granularity), TrendResult())
        )

        values = await bridge.measure(storage, NOW)

        metrics = {value.metric for value in values}
        assert ProviderMetric.MARKET_SHARE not in metrics
        assert ProviderMetric.PRODUCTS in metrics

    async def test_a_refresh_replaces_the_trend_measures(self) -> None:
        bridge = TrendMetricBridge()
        measure = ProviderMetricValue(provider=AWS, period="2026Q2", metric=ProviderMetric.PRODUCTS, value=312)
        bridge.measure = AsyncMock(return_value=[measure])  # type: ignore[method-assign]
        storage = MagicMock()
        storage.metrics.replace_source = AsyncMock(return_value=1)

        assert await bridge.refresh(storage, NOW) == 1
        storage.metrics.replace_source.assert_awaited_once_with(MetricSource.TRENDS, [measure])
