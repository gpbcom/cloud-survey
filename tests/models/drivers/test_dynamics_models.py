from __future__ import annotations

from datetime import date
from typing import List, Tuple, Union

import pytest
from pydantic import ValidationError

from models.drivers.dynamics.correlation_point import CorrelationPoint
from models.drivers.dynamics.criterion_evolution import CriterionEvolution
from models.drivers.enums import ProviderMetric
from models.drivers.query.driver_query import DriverQuery
from models.markets.charts.chart_line import ChartLine

TARGET, CRITERION = ProviderMetric.MARKET_SHARE, ProviderMetric.AI_SHARE


def point(period: str = "2024Q1", rho: float = 0.5) -> CorrelationPoint:
    return CorrelationPoint(period=period, rho=rho, q_value=0.1, observations=9)


class TestTimeFrame:
    def test_the_frame_is_open_and_the_mode_static_by_default(self) -> None:
        query = DriverQuery(target=TARGET, criteria=[CRITERION])

        assert (query.start, query.end, query.dynamic, query.providers) == (None, None, False, [])

    def test_a_frame_of_one_quarter_is_accepted(self) -> None:
        query = DriverQuery(target=TARGET, criteria=[CRITERION], start="2024Q1", end="2024Q1", dynamic=True)

        assert (query.start, query.end, query.dynamic) == ("2024Q1", "2024Q1", True)

    @pytest.mark.parametrize("field", ["start", "end"])
    @pytest.mark.parametrize("period", ["2024", "2024Q5", "Q1 2024", ""])
    def test_a_bound_must_be_a_quarter(self, field: str, period: str) -> None:
        with pytest.raises(ValidationError, match="YYYYQn"):
            DriverQuery.model_validate({"target": TARGET, "criteria": [CRITERION], field: period})

    def test_a_frame_cannot_start_after_its_end(self) -> None:
        with pytest.raises(ValidationError, match="2025Q1"):
            DriverQuery(target=TARGET, criteria=[CRITERION], start="2025Q1", end="2024Q4")


class TestCorrelationPoint:
    def test_a_point_keeps_its_figures(self) -> None:
        found = CorrelationPoint(
            period="2024Q1", rho=-0.4, low=-0.7, high=0.1, q_value=0.02, partial=-0.3, observations=12
        )

        assert (found.period, found.rho, found.low, found.high) == ("2024Q1", -0.4, -0.7, 0.1)
        assert (found.q_value, found.partial, found.observations) == (0.02, -0.3, 12)

    @pytest.mark.parametrize("rho", [-1.01, 1.01])
    def test_a_correlation_stays_between_minus_one_and_one(self, rho: float) -> None:
        with pytest.raises(ValidationError):
            point(rho=rho)

    def test_a_point_needs_a_quarter(self) -> None:
        with pytest.raises(ValidationError, match="YYYYQn"):
            point(period="2024-01")


class TestCriterionEvolution:
    def test_the_points_are_put_in_order(self) -> None:
        curve = CriterionEvolution(criterion=CRITERION, points=[point("2024Q3"), point("2023Q4"), point("2024Q1")])

        assert [found.period for found in curve.points] == ["2023Q4", "2024Q1", "2024Q3"]

    def test_raw_points_are_validated(self) -> None:
        curve = CriterionEvolution.model_validate(
            {"criterion": CRITERION, "points": [{"period": "2024Q3", "rho": 0.2, "q_value": 0.5, "observations": 6}]}
        )
        assert curve.points[0].period == "2024Q3"

        with pytest.raises(ValidationError):
            CriterionEvolution.model_validate({"criterion": CRITERION, "points": [{"period": "2024Q3", "rho": 2.0}]})


class TestChartLineBounds:
    def test_a_line_has_no_interval_by_default(self) -> None:
        assert ChartLine(key="a", label="A", color="#112233").bounds == []

    def test_the_intervals_are_put_in_order(self) -> None:
        line = ChartLine(
            key="a",
            label="A",
            color="#112233",
            bounds=[(date(2024, 6, 1), 0.1, 0.4), (date(2024, 3, 1), -0.2, 0.3)],
        )

        assert line.bounds == [(date(2024, 3, 1), -0.2, 0.3), (date(2024, 6, 1), 0.1, 0.4)]

    @pytest.mark.parametrize(
        "bounds",
        [
            [(date(2024, 3, 1), 0.5, 0.1)],
            [(date(2024, 3, 1), 0.5)],
            [("not a date", 0.1, 0.5)],
            [(date(2024, 3, 1), float("nan"), 0.5)],
        ],
    )
    def test_a_malformed_interval_is_refused(self, bounds: List[Tuple[Union[date, str, float], ...]]) -> None:
        with pytest.raises(ValidationError, match="line bounds"):
            ChartLine.model_validate({"key": "a", "label": "A", "color": "#112233", "bounds": bounds})
