from __future__ import annotations

from typing import Dict, List, Optional

import numpy
import pytest

from analytics.drivers.catalog.metric_catalog_loader import MetricCatalogLoader
from analytics.drivers.driver_analysis import DriverAnalysis
from analytics.drivers.matrix.quarter_calendar import QuarterCalendar
from models.cloud.enums import CloudProvider
from models.drivers.dynamics.criterion_evolution import CriterionEvolution
from models.drivers.enums import DriverScope, DriverWarningKind, ProviderMetric
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.metrics.provider_metric_value import ProviderMetricValue
from models.drivers.query.driver_query import DriverQuery
from models.drivers.results.driver_warning import DriverWarning

PROVIDERS: List[CloudProvider] = list(CloudProvider)
TARGET = ProviderMetric.MARKET_SHARE
DRIVER = ProviderMetric.AI_SHARE
NOISE = ProviderMetric.DATA_SHARE
SIZE = ProviderMetric.SECURITY_SHARE
FLAT = ProviderMetric.COMPUTE_SHARE
UNSEEN = ProviderMetric.DEVELOPER_SHARE
CALENDAR = QuarterCalendar()


@pytest.fixture(scope="module")
def analysis() -> DriverAnalysis:
    catalog: MetricCatalog = MetricCatalogLoader().load()
    return DriverAnalysis(catalog)


def measure(provider: CloudProvider, period: str, metric: ProviderMetric, value: float) -> ProviderMetricValue:
    return ProviderMetricValue(provider=provider, period=period, metric=metric, value=value)


def quarters(first: str, count: int) -> List[str]:
    return [CALENDAR.period(CALENDAR.index(first) + step) for step in range(count)]


def flipping(providers: int = 25) -> List[ProviderMetricValue]:
    """The target follows `DRIVER` until 2021Q4, then goes against it. `NOISE` is unrelated throughout."""
    generator = numpy.random.default_rng(3)
    values: List[ProviderMetricValue] = []
    for provider in PROVIDERS[:providers]:
        for period in quarters("2020Q1", 16):
            sign = 1.0 if period <= "2021Q4" else -1.0
            driver = float(generator.normal())
            values += [
                measure(provider, period, DRIVER, driver),
                measure(provider, period, NOISE, float(generator.normal())),
                measure(provider, period, TARGET, sign * driver + 0.2 * float(generator.normal())),
            ]
    return values


def query(
    scope: DriverScope = DriverScope.CROSS_SECTION,
    criteria: Optional[List[ProviderMetric]] = None,
    dynamic: bool = True,
    start: Optional[str] = None,
    end: Optional[str] = None,
    providers: Optional[List[CloudProvider]] = None,
) -> DriverQuery:
    return DriverQuery(
        target=TARGET,
        criteria=criteria or [DRIVER, NOISE],
        scope=scope,
        dynamic=dynamic,
        start=start,
        end=end,
        providers=providers or [],
        bootstrap=50,
        lag=0,
    )


def curve(found: List[CriterionEvolution], criterion: ProviderMetric) -> Dict[str, float]:
    return {
        point.period: point.rho for evolution in found if evolution.criterion is criterion for point in evolution.points
    }


class TestLatestQuarterScope:
    def test_a_correlation_that_flips_has_the_right_sign_on_each_side(self, analysis: DriverAnalysis) -> None:
        result = analysis.run(query(start="2020Q1", end="2023Q4"), flipping())

        rho = curve(result.evolution, DRIVER)
        assert all(rho[period] > 0.5 for period in quarters("2020Q1", 8))
        assert all(rho[period] < -0.5 for period in quarters("2022Q1", 8))

    def test_each_curve_covers_the_frame_only(self, analysis: DriverAnalysis) -> None:
        result = analysis.run(query(start="2021Q1", end="2022Q2"), flipping())

        assert list(curve(result.evolution, DRIVER)) == quarters("2021Q1", 6)

    def test_a_point_carries_the_figures_of_a_static_correlation(self, analysis: DriverAnalysis) -> None:
        result = analysis.run(query(start="2020Q1", end="2020Q1"), flipping())

        point = next(evolution for evolution in result.evolution if evolution.criterion is DRIVER).points[0]
        assert point.observations == 25
        assert point.low is not None
        assert point.high is not None
        assert point.low <= point.rho <= point.high
        assert point.q_value < 0.05

    def test_a_value_counts_for_the_past_four_quarters_then_stops(self, analysis: DriverAnalysis) -> None:
        values = [
            measure(provider, "2024Q4", metric, value)
            for rank, provider in enumerate(PROVIDERS[:6])
            for metric, value in ((TARGET, rank + 1.0), (DRIVER, rank + 2.0))
        ]
        values += [measure(provider, "2025Q4", TARGET, 3.0 + rank) for rank, provider in enumerate(PROVIDERS[:6])]

        result = analysis.run(query(criteria=[DRIVER]), values)

        rho = curve(result.evolution, DRIVER)
        assert list(rho) == quarters("2024Q4", 4), "the 2024Q4 criterion no longer counts at 2025Q4"
        assert rho["2025Q3"] == pytest.approx(1.0)

    def test_a_date_with_too_few_observations_stays_a_gap(self, analysis: DriverAnalysis) -> None:
        values = [
            measure(provider, period, metric, value)
            for period, providers in (("2020Q1", 6), ("2021Q1", 2), ("2022Q1", 6))
            for rank, provider in enumerate(PROVIDERS[:providers])
            for metric, value in ((TARGET, rank + 1.0), (DRIVER, rank + 2.0))
        ]

        rho = curve(analysis.run(query(criteria=[DRIVER]), values).evolution, DRIVER)

        assert list(rho) == [*quarters("2020Q1", 4), "2022Q1"], "2 providers cannot correlate during 2021"

    def test_the_providers_picked_are_the_only_ones_read(self, analysis: DriverAnalysis) -> None:
        picked = PROVIDERS[:8]

        result = analysis.run(query(providers=picked, start="2020Q1", end="2020Q2"), flipping())

        assert {point.observations for evolution in result.evolution for point in evolution.points} == {8}

    def test_four_observations_are_not_enough(self, analysis: DriverAnalysis) -> None:
        values = [
            measure(provider, "2024Q1", metric, rank + 1.0)
            for rank, provider in enumerate(PROVIDERS[:4])
            for metric in (TARGET, DRIVER)
        ]

        assert analysis.run(query(criteria=[DRIVER]), values).evolution == [], "a perfect 4 is not a finding"


class TestPanelScope:
    def test_each_date_pools_the_trailing_quarters(self, analysis: DriverAnalysis) -> None:
        result = analysis.run(query(DriverScope.PANEL, start="2022Q1", end="2023Q4"), flipping())

        latest = next(evolution for evolution in result.evolution if evolution.criterion is DRIVER).points[-1]
        assert latest.period == "2023Q4"
        assert latest.observations == 25 * analysis.dynamic.WINDOW_QUARTERS
        assert list(curve(result.evolution, DRIVER)) == quarters("2022Q1", 8)

    def test_the_frame_keeps_the_quarters_before_its_start_for_each_window(self, analysis: DriverAnalysis) -> None:
        result = analysis.run(query(DriverScope.PANEL, start="2023Q1", end="2023Q1"), flipping())

        point = next(evolution for evolution in result.evolution if evolution.criterion is DRIVER).points[0]
        assert point.period == "2023Q1"
        assert point.observations == 25 * analysis.dynamic.WINDOW_QUARTERS, "the window reaches before the start"

    def test_a_correlation_that_flips_ends_on_the_new_sign(self, analysis: DriverAnalysis) -> None:
        rho = curve(analysis.run(query(DriverScope.PANEL), flipping()).evolution, DRIVER)

        assert rho["2023Q4"] < 0 < rho["2021Q4"]


class TestWarnings:
    def warnings(self, analysis: DriverAnalysis, values: List[ProviderMetricValue]) -> List[DriverWarningKind]:
        return [warning.kind for warning in analysis.run(query(), values).warnings]

    def test_few_observations_are_called_fragile(self, analysis: DriverAnalysis) -> None:
        assert DriverWarningKind.FRAGILE_DATES in self.warnings(analysis, flipping(5))

    def test_enough_observations_are_not_called_fragile(self, analysis: DriverAnalysis) -> None:
        assert DriverWarningKind.FRAGILE_DATES not in self.warnings(analysis, flipping())

    def test_a_growing_sample_is_reported_with_its_criterion(self, analysis: DriverAnalysis) -> None:
        values = [
            measure(provider, period, metric, float(rank + index))
            for index, (period, providers) in enumerate((("2020Q1", 6), ("2023Q1", 20)))
            for rank, provider in enumerate(PROVIDERS[:providers])
            for metric in (TARGET, DRIVER)
        ]

        result = analysis.run(query(criteria=[DRIVER]), values)

        found = next(warning for warning in result.warnings if warning.kind is DriverWarningKind.CHANGING_SAMPLE)
        assert found.subjects == [DRIVER]
        assert "from 6 to 20" in found.message

    def test_a_stable_sample_is_not_reported(self, analysis: DriverAnalysis) -> None:
        assert DriverWarningKind.CHANGING_SAMPLE not in self.warnings(analysis, flipping())


class TestNoCurveMessages:
    def message(self, result_warnings: List[DriverWarning]) -> str:
        return next(warning.message for warning in result_warnings if warning.kind is DriverWarningKind.NO_CURVE)

    def few(self, providers: int) -> List[ProviderMetricValue]:
        """The target and `DRIVER` measured over 16 quarters by a few providers."""
        generator = numpy.random.default_rng(5)
        return [
            measure(provider, period, metric, float(generator.normal()))
            for provider in PROVIDERS[:providers]
            for period in quarters("2020Q1", 16)
            for metric in (TARGET, DRIVER)
        ]

    def test_every_curve_present_says_nothing(self, analysis: DriverAnalysis) -> None:
        result = analysis.run(query(criteria=[DRIVER]), flipping())

        assert DriverWarningKind.NO_CURVE not in [warning.kind for warning in result.warnings]

    def test_too_few_providers_states_the_count_and_a_remedy_that_works(self, analysis: DriverAnalysis) -> None:
        values = self.few(4)

        message = self.message(analysis.run(query(criteria=[DRIVER]), values).warnings)

        assert "at most 4 observations at any date, 5 are needed" in message
        assert "All 4 providers measuring" in message
        assert "Every quarter (panel) reaches" in message
        assert analysis.run(query(DriverScope.PANEL, criteria=[DRIVER]), values).evolution, "the remedy gives a curve"

    def test_a_scope_that_does_not_help_is_not_suggested(self, analysis: DriverAnalysis) -> None:
        values = [
            measure(provider, "2024Q1", metric, rank + 1.0)
            for rank, provider in enumerate(PROVIDERS[:4])
            for metric in (TARGET, DRIVER)
        ]

        message = self.message(analysis.run(query(criteria=[DRIVER]), values).warnings)

        assert "reaches" not in message
        assert "pick a target more providers measure" in message

    def test_more_providers_are_suggested_when_they_help(self, analysis: DriverAnalysis) -> None:
        message = self.message(analysis.run(query(criteria=[DRIVER], providers=PROVIDERS[:3]), flipping()).warnings)

        assert "at most 3 observations" in message
        assert "Picking more providers reaches 25 observations." in message

    def test_more_providers_that_do_not_help_are_said_not_to(self, analysis: DriverAnalysis) -> None:
        message = self.message(analysis.run(query(criteria=[DRIVER], providers=PROVIDERS[:6]), self.few(4)).warnings)

        assert "Picking more providers would not help: 4 measure" in message

    def test_a_wider_frame_is_suggested_when_it_helps(self, analysis: DriverAnalysis) -> None:
        values = self.few(4) + [
            measure(provider, "2019Q1", metric, rank + 1.0)
            for rank, provider in enumerate(PROVIDERS[:8])
            for metric in (TARGET, DRIVER)
        ]

        message = self.message(analysis.run(query(criteria=[DRIVER], start="2021Q1"), values).warnings)

        assert "Widening the time frame reaches 8 observations." in message

    def test_a_target_never_stored_is_named(self, analysis: DriverAnalysis) -> None:
        values = [measure(provider, "2024Q1", DRIVER, 1.0) for provider in PROVIDERS[:8]]

        message = self.message(analysis.run(query(criteria=[DRIVER]), values).warnings)

        assert "Nothing is stored for Market share yet" in message

    def test_providers_without_the_target_are_told_who_has_it(self, analysis: DriverAnalysis) -> None:
        message = self.message(analysis.run(query(criteria=[DRIVER], providers=[PROVIDERS[9]]), self.few(2)).warnings)

        assert "does not measure Market share" in message
        assert PROVIDERS[0].value in message

    def test_a_frame_outside_the_data_states_its_bounds(self, analysis: DriverAnalysis) -> None:
        message = self.message(analysis.run(query(criteria=[DRIVER], start="2030Q1"), self.few(6)).warnings)

        assert "is measured from 2020Q1 to 2023Q4, outside the time frame 2030Q1 to latest" in message

    def test_a_panel_without_a_year_of_history_says_so(self, analysis: DriverAnalysis) -> None:
        values = [
            measure(provider, "2024Q1", metric, rank + 1.0)
            for rank, provider in enumerate(PROVIDERS[:8])
            for metric in (TARGET, DRIVER)
        ]

        message = self.message(analysis.run(query(DriverScope.PANEL, criteria=[DRIVER]), values).warnings)

        assert "no yearly change" in message
        assert "two values of a provider a year apart" in message
        assert "Latest quarter reaches 8 observations" in message

    def test_a_criterion_without_a_curve_is_named_with_its_cause(self, analysis: DriverAnalysis) -> None:
        values = flipping() + [measure(provider, "2021Q1", SIZE, 1.0) for provider in PROVIDERS[:3]]
        values += [measure(provider, "2021Q1", FLAT, 2.0) for provider in PROVIDERS[:25]]

        message = self.message(analysis.run(query(criteria=[DRIVER, SIZE, FLAT, UNSEEN]), values).warnings)

        names = analysis.catalog.label
        assert f"{names(SIZE)} (at most 3 observations at a date, 5 are needed)" in message
        assert f"{names(FLAT)} (constant wherever it has 5 observations or more)" in message
        assert f"{names(UNSEEN)} (never measured at the same dates as the target)" in message
        assert names(DRIVER) not in message


class TestStaticMessages:
    def warning(self, result_warnings: List[DriverWarning], kind: DriverWarningKind) -> str:
        return next(warning.message for warning in result_warnings if warning.kind is kind)

    def test_too_few_observations_are_counted(self, analysis: DriverAnalysis) -> None:
        values = [
            measure(provider, "2024Q1", metric, rank + 1.0)
            for rank, provider in enumerate(PROVIDERS[:2])
            for metric in (TARGET, DRIVER)
        ]

        warnings = analysis.run(query(dynamic=False, criteria=[DRIVER]), values).warnings

        assert "2 observations with the target, at least 3 are needed" in self.warning(
            warnings, DriverWarningKind.UNCORRELATABLE
        )
        nothing = self.warning(warnings, DriverWarningKind.NOTHING_CORRELATED)
        assert "it has 2 observations" in nothing
        assert "holds 2 with it, at least 3 are needed" in nothing

    def test_a_constant_criterion_is_told_from_a_constant_target(self, analysis: DriverAnalysis) -> None:
        flat_criterion = [
            measure(provider, "2024Q1", metric, value)
            for rank, provider in enumerate(PROVIDERS[:6])
            for metric, value in ((TARGET, rank + 1.0), (DRIVER, 1.0))
        ]
        flat_target = [
            measure(provider, "2024Q1", metric, value)
            for rank, provider in enumerate(PROVIDERS[:6])
            for metric, value in ((TARGET, 1.0), (DRIVER, rank + 1.0))
        ]

        first = analysis.run(query(dynamic=False, criteria=[DRIVER]), flat_criterion).warnings
        second = analysis.run(query(dynamic=False, criteria=[DRIVER]), flat_target).warnings

        assert "the same value over its 6 observations" in self.warning(first, DriverWarningKind.UNCORRELATABLE)
        assert "the target takes the same value" in self.warning(second, DriverWarningKind.UNCORRELATABLE)

    def test_nothing_in_reach_names_what_to_change(self, analysis: DriverAnalysis) -> None:
        warnings = analysis.run(query(dynamic=False, criteria=[DRIVER], end="2010Q1"), flipping()).warnings

        assert "outside the time frame first to 2010Q1: widen the time frame" in self.warning(
            warnings, DriverWarningKind.NOTHING_CORRELATED
        )


class TestStaticMode:
    def test_no_curve_without_the_dynamic_mode(self, analysis: DriverAnalysis) -> None:
        assert analysis.run(query(dynamic=False), flipping()).evolution == []

    def test_a_frame_outside_the_data_gives_no_curve(self, analysis: DriverAnalysis) -> None:
        assert analysis.run(query(start="2030Q1", end="2031Q1"), flipping()).evolution == []

    def test_the_end_of_the_frame_gives_the_picture_of_that_date(self, analysis: DriverAnalysis) -> None:
        before = analysis.run(query(dynamic=False, end="2021Q4"), flipping())
        after = analysis.run(query(dynamic=False), flipping())

        rho_before = next(cell.rho for cell in before.correlations if cell.criterion is DRIVER)
        rho_after = next(cell.rho for cell in after.correlations if cell.criterion is DRIVER)
        assert rho_before > 0.5 > -0.5 > rho_after

    def test_a_value_outside_the_frame_changes_nothing_in_a_panel(self, analysis: DriverAnalysis) -> None:
        values = flipping()
        framed = query(DriverScope.PANEL, dynamic=False, start="2022Q1", end="2022Q4")
        moved = [
            measure(value.provider, value.period, value.metric, value.value + 50.0)
            if value.period > "2022Q4"
            else value
            for value in values
        ]

        first = analysis.run(framed, values)
        second = analysis.run(framed, moved)

        assert [cell.rho for cell in first.correlations] == [cell.rho for cell in second.correlations]
        assert first.observations == second.observations == 25 * 4

    def test_a_panel_frame_keeps_the_year_before_its_start(self, analysis: DriverAnalysis) -> None:
        framed = query(DriverScope.PANEL, dynamic=False, start="2020Q1", end="2021Q4")

        result = analysis.run(framed, flipping())

        assert result.observations == 25 * 4, "only 2021 has a value of a year earlier"

    def test_the_providers_picked_are_the_only_ones_read(self, analysis: DriverAnalysis) -> None:
        result = analysis.run(query(dynamic=False, providers=PROVIDERS[:9]), flipping())

        assert result.providers == 9
