from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Callable

import pytest

from analytics.series.axis_rules import AxisRules
from analytics.series.chart_presets import ChartPresets
from analytics.series.time_axis import TimeAxis
from models.cloud.enums import MarketPlayer
from models.stats.market_report import MarketReport
from models.storage.enums import DatasetKind
from models.trends.chart_axes import ChartAxes
from models.trends.enums import (
    ChartKind,
    ChartMetric,
    ChartPreset,
    ChartScope,
    MatrixCell,
    MetricUnit,
    OptionBlock,
    SeriesGrouping,
    ValueTransform,
)


class TestAxisMetrics:
    @pytest.mark.parametrize("scope", list(ChartScope))
    def test_every_y_metric_is_an_x_metric(self, scope: ChartScope) -> None:
        assert set(AxisRules.Y_METRICS[scope]) <= set(AxisRules.X_METRICS[scope])

    @pytest.mark.parametrize(
        ("scope", "first"),
        [
            (
                ChartScope.STATISTICS,
                (
                    ChartMetric.PERIOD,
                    ChartMetric.PUBLISHED,
                    ChartMetric.SHARE,
                    ChartMetric.REVENUE,
                    ChartMetric.MARKET_SIZE,
                    ChartMetric.TWELVE_MONTH,
                    ChartMetric.GROWTH,
                ),
            ),
            (
                ChartScope.CATALOGUE,
                (
                    ChartMetric.QUARTER,
                    ChartMetric.MONTH,
                    ChartMetric.YEAR,
                    ChartMetric.CRAWL_DATE,
                    ChartMetric.LISTED,
                    ChartMetric.SHARE,
                    ChartMetric.MARKETPLACE_SIZE,
                ),
            ),
            (
                ChartScope.MARKETPLACE,
                (
                    ChartMetric.QUARTER,
                    ChartMetric.MONTH,
                    ChartMetric.YEAR,
                    ChartMetric.CRAWL_DATE,
                    ChartMetric.LISTED,
                    ChartMetric.SHARE,
                    ChartMetric.CATALOGUE_SIZE,
                ),
            ),
            (
                ChartScope.ANALYSIS,
                (
                    ChartMetric.QUARTER,
                    ChartMetric.MONTH,
                    ChartMetric.YEAR,
                    ChartMetric.CRAWL_DATE,
                    ChartMetric.SHARE,
                    ChartMetric.REVENUE,
                    ChartMetric.CATALOGUE_SIZE,
                    ChartMetric.MARKETPLACE_SIZE,
                    ChartMetric.PUBLISHERS,
                ),
            ),
        ],
    )
    def test_the_former_x_metrics_stay_first_in_their_order(
        self, scope: ChartScope, first: tuple[ChartMetric, ...]
    ) -> None:
        assert AxisRules.X_METRICS[scope][: len(first)] == first


class TestTimeAxis:
    def test_periods_and_buckets_line_up_on_their_last_month(self, make_report: Callable[..., MarketReport]) -> None:
        time = TimeAxis()
        june = time.month(2025, 6)

        assert time.period(make_report("2025Q2", [(MarketPlayer.AMAZON, 30)])) == june
        assert time.period(make_report("2025H1", [(MarketPlayer.AMAZON, 30)])) == june
        assert time.bucket(time.ordinal(date(2025, 4, 12)), ChartMetric.QUARTER) == june
        assert time.bucket(june, ChartMetric.MONTH) == june
        assert time.bucket(june, ChartMetric.YEAR) == time.month(2025, 12)
        assert time.bucket_of_start(date(2025, 4, 1), ChartMetric.QUARTER) == june

    def test_dates_keep_the_elapsed_fraction_of_the_month(self) -> None:
        time = TimeAxis()

        assert time.ordinal(date(2026, 3, 1)) == time.month(2026, 3)
        assert time.ordinal(datetime(2026, 3, 16, 12, tzinfo=UTC)) == pytest.approx(time.month(2026, 3) + 15.5 / 31)

    @pytest.mark.parametrize(
        ("metric", "label"),
        [
            (ChartMetric.YEAR, "2026"),
            (ChartMetric.QUARTER, "2026Q2"),
            (ChartMetric.PERIOD, "2026Q2"),
            (ChartMetric.MONTH, "2026-05"),
            (ChartMetric.PUBLISHED, "01 May 2026"),
        ],
    )
    def test_labels(self, metric: ChartMetric, label: str) -> None:
        assert TimeAxis().label(metric, TimeAxis().month(2026, 5)) == label


class TestAxisRules:
    def test_the_y_axis_never_repeats_the_x_axis(self) -> None:
        axes = ChartAxes(scope=ChartScope.CATALOGUE, x=ChartMetric.LISTED, y=ChartMetric.ADDED)

        assert dict(AxisRules().y_options(axes))[ChartMetric.LISTED] is OptionBlock.SAME_AS_X

    def test_a_crawl_date_axis_needs_crawl_metrics_by_provider(self) -> None:
        rules = AxisRules()
        axes = ChartAxes(scope=ChartScope.MARKETPLACE, x=ChartMetric.CRAWL_DATE, y=ChartMetric.ADDED)

        assert dict(rules.y_options(axes))[ChartMetric.PUBLISHERS] is OptionBlock.NOT_FROM_CRAWLS
        assert dict(rules.groupings(axes))[SeriesGrouping.CATEGORY] is OptionBlock.NOT_PER_GROUPING

    def test_the_market_share_is_not_known_per_delivery(self) -> None:
        axes = ChartAxes(scope=ChartScope.MARKETPLACE, series_by=SeriesGrouping.DELIVERY)

        assert dict(AxisRules().x_options(axes))[ChartMetric.SHARE] is OptionBlock.NOT_PER_GROUPING
        assert dict(AxisRules().y_options(axes))[ChartMetric.UPDATED] is OptionBlock.NOT_PER_GROUPING

    def test_areas_need_time_and_additive_values(self) -> None:
        axes = ChartAxes(scope=ChartScope.STATISTICS, chart=ChartKind.AREA, x=ChartMetric.PERIOD)

        assert dict(AxisRules().y_options(axes))[ChartMetric.GROWTH] is OptionBlock.NOT_ADDITIVE
        assert dict(AxisRules().x_options(axes))[ChartMetric.SHARE] is OptionBlock.NEEDS_TIME_AXIS

    def test_missing_datasets_block_their_metrics(self) -> None:
        axes = ChartAxes(scope=ChartScope.ANALYSIS, chart=ChartKind.BUBBLE, x=ChartMetric.SHARE)
        available = frozenset({DatasetKind.CATALOGUE})

        options = dict(AxisRules().y_options(axes, available))

        assert options[ChartMetric.MARKETPLACE_SIZE] is OptionBlock.NO_MARKETPLACES
        assert options[ChartMetric.CATALOGUE_SIZE] is None

    def test_transforms_and_forecast_need_time(self) -> None:
        rules = AxisRules()
        numeric = ChartAxes(scope=ChartScope.STATISTICS, x=ChartMetric.SHARE, y=ChartMetric.REVENUE)
        published = ChartAxes(scope=ChartScope.STATISTICS, x=ChartMetric.PUBLISHED, y=ChartMetric.GROWTH)

        assert dict(rules.transforms(numeric))[ValueTransform.RANK] is OptionBlock.NEEDS_TIME_AXIS
        assert dict(rules.transforms(published))[ValueTransform.YOY] is OptionBlock.NEEDS_CALENDAR_AXIS
        assert dict(rules.transforms(published))[ValueTransform.SHARE_OF_TOTAL] is OptionBlock.NOT_ADDITIVE
        assert rules.forecastable(numeric) is OptionBlock.NEEDS_TIME_AXIS
        assert rules.forecastable(published) is None

    def test_the_publisher_pairs_need_providers(self) -> None:
        axes = ChartAxes(scope=ChartScope.MARKETPLACE, chart=ChartKind.HEATMAP, cell=MatrixCell.OVERLAP)

        assert dict(AxisRules().groupings(axes))[SeriesGrouping.BLOC] is OptionBlock.NEEDS_PROVIDERS
        assert dict(AxisRules().column_options(axes))[SeriesGrouping.PROVIDER] is None

    def test_repair_keeps_valid_choices_and_replaces_the_others(self) -> None:
        rules = AxisRules()
        valid = ChartAxes(scope=ChartScope.CATALOGUE, x=ChartMetric.YEAR, y=ChartMetric.ADDED, forecast=True)
        invalid = ChartAxes(
            scope=ChartScope.CATALOGUE,
            chart=ChartKind.BUBBLE,
            x=ChartMetric.SHARE,
            y=ChartMetric.SHARE,
            series_by=SeriesGrouping.DELIVERY,
            transform=ValueTransform.YOY,
            forecast=True,
            log_scale=True,
        )

        repaired = rules.repair(invalid)

        assert rules.repair(valid) == valid
        assert repaired.chart is ChartKind.LINE
        assert repaired.series_by is SeriesGrouping.PROVIDER
        assert repaired.y is ChartMetric.LISTED
        assert repaired.transform is ValueTransform.RAW
        assert (repaired.forecast, repaired.log_scale) == (False, False)
        assert rules.is_valid(repaired)

    def test_repair_sets_the_bubble_size_and_the_matrix_columns(self) -> None:
        rules = AxisRules()
        bubble = ChartAxes(
            scope=ChartScope.ANALYSIS, chart=ChartKind.BUBBLE, x=ChartMetric.SHARE, y=ChartMetric.PUBLISHERS
        )
        mix = ChartAxes(
            scope=ChartScope.MARKETPLACE,
            chart=ChartKind.MIX,
            series_by=SeriesGrouping.CATEGORY,
            columns=SeriesGrouping.CATEGORY,
        )

        assert rules.repair(bubble).size is ChartMetric.MARKETPLACE_SIZE
        assert rules.repair(mix).cell is MatrixCell.ROW_SHARE
        assert rules.repair(mix).columns is SeriesGrouping.PROVIDER


class TestFacetRules:
    def test_the_facets_split_counted_items_over_calendar_buckets(self) -> None:
        rules = AxisRules()
        axes = ChartAxes(scope=ChartScope.MARKETPLACE, chart=ChartKind.AREA, series_by=SeriesGrouping.CATEGORY)

        options = dict(rules.facet_options(axes))

        assert options[None] is None
        assert options[SeriesGrouping.PROVIDER] is None
        assert options[SeriesGrouping.CATEGORY] is OptionBlock.SAME_AS_SERIES
        assert dict(rules.facet_options(ChartAxes(scope=ChartScope.STATISTICS))) == {None: None}

    def test_the_facets_need_lines_or_areas_of_counted_items_over_buckets(self) -> None:
        rules = AxisRules()
        marketplace = ChartAxes(scope=ChartScope.MARKETPLACE, series_by=SeriesGrouping.CATEGORY)

        bubble = marketplace.model_copy(update={"chart": ChartKind.BUBBLE})
        crawls = marketplace.model_copy(update={"x": ChartMetric.CRAWL_DATE})
        updated = marketplace.model_copy(update={"y": ChartMetric.UPDATED})
        analysis = ChartAxes(scope=ChartScope.ANALYSIS, y=ChartMetric.SHARE)

        assert dict(rules.facet_options(bubble))[SeriesGrouping.PROVIDER] is OptionBlock.NEEDS_TIME_AXIS
        assert dict(rules.facet_options(crawls))[SeriesGrouping.PROVIDER] is OptionBlock.NEEDS_CALENDAR_AXIS
        assert dict(rules.facet_options(updated))[SeriesGrouping.PROVIDER] is OptionBlock.NOT_PER_GROUPING
        assert dict(rules.facet_options(analysis))[SeriesGrouping.BLOC] is OptionBlock.NOT_PER_GROUPING

    def test_repair_keeps_a_valid_facet_and_drops_the_others(self) -> None:
        rules = AxisRules()
        faceted = ChartAxes(
            scope=ChartScope.MARKETPLACE,
            chart=ChartKind.AREA,
            series_by=SeriesGrouping.CATEGORY,
            facet_by=SeriesGrouping.PROVIDER,
        )

        assert rules.repair(faceted) == faceted
        assert rules.repair(faceted.model_copy(update={"chart": ChartKind.HEATMAP})).facet_by is None
        assert rules.repair(faceted.model_copy(update={"facet_by": SeriesGrouping.CATEGORY})).facet_by is None
        assert rules.repair(faceted.model_copy(update={"x": ChartMetric.CRAWL_DATE})).facet_by is None


class TestAudienceRules:
    def test_the_audience_groups_the_software_and_the_products(self) -> None:
        rules = AxisRules()
        marketplace = ChartAxes(scope=ChartScope.MARKETPLACE, chart=ChartKind.AREA)
        catalogue = ChartAxes(scope=ChartScope.CATALOGUE, chart=ChartKind.AREA)
        mix = ChartAxes(scope=ChartScope.MARKETPLACE, chart=ChartKind.MIX, cell=MatrixCell.ROW_SHARE)

        assert dict(rules.groupings(marketplace))[SeriesGrouping.AUDIENCE] is None
        assert dict(rules.groupings(catalogue))[SeriesGrouping.AUDIENCE] is None
        assert dict(rules.facet_options(catalogue))[SeriesGrouping.AUDIENCE] is None
        assert SeriesGrouping.DELIVERY not in dict(rules.groupings(catalogue))
        assert dict(rules.column_options(mix))[SeriesGrouping.AUDIENCE] is None
        assert dict(rules.facet_options(marketplace))[SeriesGrouping.AUDIENCE] is None

    @pytest.mark.parametrize(
        "preset", [ChartPreset.AUDIENCE_TRENDS, ChartPreset.AUDIENCE_MIX_BY_PROVIDER, ChartPreset.AUDIENCE_BY_PROVIDER]
    )
    def test_the_audience_presets_are_valid(self, preset: ChartPreset) -> None:
        axes = ChartPresets().axes(preset)

        assert AxisRules().is_valid(axes)
        assert SeriesGrouping.AUDIENCE in (axes.series_by, axes.columns)


class TestSeveralMetrics:
    def test_only_a_line_chart_draws_other_metrics(self) -> None:
        rules = AxisRules()
        line = ChartAxes(scope=ChartScope.ANALYSIS, y=ChartMetric.CATALOGUE_SIZE, extra_y=(ChartMetric.PUBLISHERS,))

        assert rules.repair(line) == line
        assert rules.repair(line.model_copy(update={"chart": ChartKind.AREA})).extra_y == ()
        blocks = dict(rules.extra_options(line.model_copy(update={"chart": ChartKind.AREA})))
        assert set(blocks.values()) == {OptionBlock.NEEDS_LINE_CHART}

    def test_a_chart_has_four_value_axes(self) -> None:
        rules = AxisRules()
        axes = ChartAxes(
            scope=ChartScope.ANALYSIS,
            y=ChartMetric.CATALOGUE_SIZE,
            extra_y=(
                ChartMetric.SHARE,
                ChartMetric.REVENUE,
                ChartMetric.COMPANY_ALTMAN_Z,
                ChartMetric.COMPANY_DEBT_TO_EQUITY,
                ChartMetric.PUBLISHERS,
            ),
        )

        repaired = rules.repair(axes)

        assert repaired.extra_y == (
            ChartMetric.SHARE,
            ChartMetric.REVENUE,
            ChartMetric.COMPANY_ALTMAN_Z,
            ChartMetric.PUBLISHERS,
        ), "the debt to equity would be a fifth unit"
        assert rules.units(repaired) == [MetricUnit.COUNT, MetricUnit.PERCENT, MetricUnit.BILLIONS, MetricUnit.SCORE]
        assert dict(rules.extra_options(repaired))[ChartMetric.COMPANY_DEBT_TO_EQUITY] is OptionBlock.TOO_MANY_UNITS
        indexed = rules.repair(axes.model_copy(update={"transform": ValueTransform.INDEXED}))
        assert indexed.extra_y == axes.extra_y, "one unit once indexed"

    def test_the_other_metrics_give_way_to_the_other_options(self) -> None:
        rules = AxisRules()
        axes = ChartAxes(
            scope=ChartScope.ANALYSIS,
            y=ChartMetric.CATALOGUE_SIZE,
            extra_y=(ChartMetric.PUBLISHERS, ChartMetric.CATALOGUE_SIZE, ChartMetric.PUBLISHERS),
            transform=ValueTransform.SHARE_OF_TOTAL,
        )

        repaired = rules.repair(axes)

        assert repaired.transform is ValueTransform.SHARE_OF_TOTAL
        assert repaired.extra_y == (), "the publishers cannot be shares of a total, nor repeat y"
        assert rules.repair(axes.model_copy(update={"transform": ValueTransform.RAW})).extra_y == (
            ChartMetric.PUBLISHERS,
        )

    def test_the_analysis_items_split_by_their_groupings(self) -> None:
        rules = AxisRules()
        products = ChartAxes(scope=ChartScope.ANALYSIS, y=ChartMetric.PRODUCTS_ADDED)
        software = products.model_copy(update={"y": ChartMetric.SOFTWARE_ADDED})

        assert dict(rules.groupings(products))[SeriesGrouping.DOMAIN] is None
        assert dict(rules.groupings(products))[SeriesGrouping.DELIVERY] is OptionBlock.NOT_PER_GROUPING
        assert dict(rules.groupings(software))[SeriesGrouping.DELIVERY] is None
        share = products.model_copy(update={"y": ChartMetric.SHARE})
        assert dict(rules.groupings(share))[SeriesGrouping.AUDIENCE] is OptionBlock.NOT_PER_GROUPING
        updated = products.model_copy(update={"y": ChartMetric.SOFTWARE_UPDATED})
        assert dict(rules.groupings(updated))[SeriesGrouping.CATEGORY] is OptionBlock.NOT_PER_GROUPING
        assert ChartKind.MIX in rules.kinds(ChartScope.ANALYSIS)


class TestAnalysisPresets:
    @pytest.mark.parametrize(
        "preset",
        [preset for preset, axes in ChartPresets.PRESETS.items() if axes.scope.dataset is DatasetKind.MARKETPLACE]
        + [preset for preset, axes in ChartPresets.PRESETS.items() if axes.scope is ChartScope.CATALOGUE],
    )
    def test_the_item_charts_translate_to_the_analysis_scope(self, preset: ChartPreset) -> None:
        presets = ChartPresets()
        axes = presets.axes(preset)

        translated = presets.in_analysis(axes)

        if preset is ChartPreset.CATALOGUE_DOMAINS_BY_PROVIDER:
            assert translated is None, "the analysis matrices count the marketplace software"
            return
        assert translated is not None
        assert translated.scope is ChartScope.ANALYSIS
        assert (translated.chart, translated.series_by, translated.facet_by, translated.transform) == (
            axes.chart,
            axes.series_by,
            axes.facet_by,
            axes.transform,
        )
        assert translated.y.source is axes.scope.dataset or translated.y.source is not None
        assert preset in presets.for_analysis()

    def test_the_item_metrics_are_bound_to_their_dataset(self) -> None:
        presets = ChartPresets()
        added = ChartAxes(scope=ChartScope.MARKETPLACE, y=ChartMetric.ADDED, series_by=SeriesGrouping.DELIVERY)

        translated = presets.in_analysis(added)

        assert translated is not None
        assert (translated.y, translated.series_by) == (ChartMetric.SOFTWARE_ADDED, SeriesGrouping.DELIVERY)
        assert presets.in_analysis(presets.axes(ChartPreset.SHARE_RACE)) is None
        assert ChartPreset.SHARE_RACE not in presets.for_analysis()


class TestCompanyMetrics:
    def test_the_company_metrics_are_drawn_per_company_or_per_provider(self) -> None:
        rules = AxisRules()
        axes = ChartPresets().axes(ChartPreset.COMPANY_FINANCIALS)

        groupings = dict(rules.groupings(axes))

        assert axes.series_by is SeriesGrouping.COMPANY
        assert groupings[SeriesGrouping.COMPANY] is None
        assert groupings[SeriesGrouping.PROVIDER] is None
        assert groupings[SeriesGrouping.BLOC] is OptionBlock.NOT_PER_GROUPING
        assert groupings[SeriesGrouping.DOMAIN] is OptionBlock.NOT_PER_GROUPING
        provider_metrics = axes.model_copy(update={"y": ChartMetric.SOFTWARE_ADDED})
        assert dict(rules.groupings(provider_metrics))[SeriesGrouping.COMPANY] is None, "under the parent company"
        assert set(rules.COMPANY_METRICS) <= set(rules.Y_METRICS[ChartScope.ANALYSIS])

    def test_the_company_metrics_go_on_either_axis(self) -> None:
        rules = AxisRules()
        axes = ChartPresets().axes(ChartPreset.COMPANY_FINANCIALS)

        x_blocks = dict(rules.x_options(axes))
        numeric = axes.model_copy(update={"x": ChartMetric.SHARE, "y": ChartMetric.CATALOGUE_SIZE})

        assert x_blocks[ChartMetric.QUARTER] is None
        assert x_blocks[ChartMetric.SHARE] is None
        assert x_blocks[ChartMetric.COMPANY_REVENUE] is None
        assert x_blocks[ChartMetric.CRAWL_DATE] is OptionBlock.NOT_FROM_CRAWLS
        assert dict(rules.y_options(numeric))[ChartMetric.COMPANY_REVENUE] is None
        assert dict(rules.extra_options(numeric))[ChartMetric.COMPANY_REVENUE] is None
        assert rules.repair(axes.model_copy(update={"chart": ChartKind.AREA})).y is not ChartMetric.COMPANY_NET_INCOME
        assert all(metric.indicator is None for metric, _ in rules.size_options(numeric))

    def test_a_company_metric_on_x_is_known_per_company_or_provider(self) -> None:
        rules = AxisRules()
        axes = ChartAxes(
            scope=ChartScope.ANALYSIS,
            x=ChartMetric.COMPANY_REVENUE,
            y=ChartMetric.CATALOGUE_SIZE,
            series_by=SeriesGrouping.COMPANY,
        )

        groupings = dict(rules.groupings(axes))
        by_bloc = dict(rules.x_options(axes.model_copy(update={"series_by": SeriesGrouping.BLOC})))

        assert rules.repair(axes).x is ChartMetric.COMPANY_REVENUE
        assert groupings[SeriesGrouping.COMPANY] is None
        assert groupings[SeriesGrouping.PROVIDER] is None
        assert groupings[SeriesGrouping.BLOC] is OptionBlock.NOT_PER_GROUPING
        assert by_bloc[ChartMetric.COMPANY_REVENUE] is OptionBlock.NOT_PER_GROUPING
        assert (
            dict(rules.x_options(axes.model_copy(update={"chart": ChartKind.AREA})))[ChartMetric.COMPANY_REVENUE]
            is OptionBlock.NEEDS_TIME_AXIS
        )

    def test_company_amounts_over_a_measured_x_axis_are_in_us_dollars(self) -> None:
        rules = AxisRules()
        axes = ChartAxes(scope=ChartScope.ANALYSIS, y=ChartMetric.COMPANY_NET_INCOME, series_by=SeriesGrouping.COMPANY)

        on_x = axes.model_copy(update={"x": ChartMetric.COMPANY_REVENUE, "y": ChartMetric.CATALOGUE_SIZE})
        other_y = axes.model_copy(update={"x": ChartMetric.SHARE, "extra_y": (ChartMetric.COMPANY_REVENUE,)})
        no_company = ChartAxes(scope=ChartScope.ANALYSIS, x=ChartMetric.SHARE, y=ChartMetric.CATALOGUE_SIZE)

        assert not rules.repair(axes).in_usd, "over time, each company keeps its own currency"
        assert rules.repair(on_x).in_usd
        assert rules.repair(other_y).in_usd
        assert not rules.repair(no_company).in_usd
        assert rules.is_valid(rules.repair(on_x))
