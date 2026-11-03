from __future__ import annotations

import pytest

from analytics.drivers.catalog.driver_help_loader import DriverHelpLoader
from analytics.drivers.catalog.metric_catalog_loader import MetricCatalogLoader
from analytics.metrics.trends.trend_metric_bridge import TrendMetricBridge
from analytics.series.axis_rules import AxisRules
from models.drivers.enums import MetricFamily, ProviderMetric
from models.drivers.help.driver_help import DriverHelp
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.trends.enums import ChartScope, MetricKind


@pytest.fixture(scope="module")
def catalog() -> MetricCatalog:
    return MetricCatalogLoader().load()


@pytest.fixture(scope="module")
def help_() -> DriverHelp:
    return DriverHelpLoader().load()


class TestChartMetricCoverage:
    def test_every_metric_of_the_general_trends_card_is_a_criterion_and_a_target(self, catalog: MetricCatalog) -> None:
        charted = [metric for metric in AxisRules.Y_METRICS[ChartScope.ANALYSIS] if metric.kind is MetricKind.NUMERIC]

        missing = [metric.value for metric in charted if metric not in TrendMetricBridge.METRICS]
        assert missing == [], "every chart metric is measured per provider"
        for metric in charted:
            definition = catalog.get(TrendMetricBridge.METRICS[metric])
            assert definition is not None, f"{metric.value} has no definition in metrics.yaml"
            assert definition.target, f"{metric.value} must also be offered as a target"

    def test_the_catalogue_and_the_metrics_match_both_ways(self, catalog: MetricCatalog) -> None:
        defined = [definition.metric for definition in catalog.definitions]

        assert sorted(set(ProviderMetric) - set(defined)) == [], "a metric missing from metrics.yaml reads as a share"
        assert len(defined) == len(set(defined)), "a metric is defined once"

    def test_every_metric_says_how_to_read_it(self, catalog: MetricCatalog) -> None:
        unread = [definition.metric.value for definition in catalog.definitions if len(definition.reading) < 40]

        assert unread == []

    def test_every_family_and_period_is_explained(self, help_: DriverHelp) -> None:
        assert [family.value for family in MetricFamily if help_.family(family) is None] == []
        assert all(help_.text("periods", key) for key in ("quarterly", "trends", "company"))
