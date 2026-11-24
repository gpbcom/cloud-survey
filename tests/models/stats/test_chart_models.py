from __future__ import annotations

from typing import Dict

import pytest
from pydantic import JsonValue, ValidationError

from models.cloud.enums import MarketPlayer, MarketSegment
from models.stats.charts.chart_catalog import ChartCatalog
from models.stats.charts.chart_spec import ChartSpec
from models.stats.charts.enums import ChartKind
from models.stats.charts.stated_share import StatedShare


def raw_spec(**fields: JsonValue) -> Dict[str, JsonValue]:
    base: Dict[str, JsonValue] = {
        "article": "an-article",
        "image": "chart.jpg",
        "vintage": "2020Q4",
        "kind": "trend",
        "size": [400, 300],
    }
    return {**base, **fields}


def raw_stated(**fields: JsonValue) -> Dict[str, JsonValue]:
    base: Dict[str, JsonValue] = {"article": "an-article", "quote": "a quote", "period": "2014"}
    return {**base, **fields}


class TestChartSpec:
    def test_the_defaults(self) -> None:
        spec = ChartSpec.model_validate(raw_spec())

        assert spec.kind is ChartKind.TREND
        assert spec.segment is MarketSegment.CLOUD_INFRASTRUCTURE
        assert not spec.perimeter
        assert spec.series == {}

    def test_the_quarters_of_a_time_axis_cross_the_years(self) -> None:
        spec = ChartSpec.model_validate(raw_spec(first="2019Q4", last="2020Q2"))

        assert spec.quarters() == ["2019Q4", "2020Q1", "2020Q2"]

    def test_a_chart_of_one_quarter(self) -> None:
        assert ChartSpec.model_validate(raw_spec(period="2017Q2")).quarters() == ["2017Q2"]
        assert ChartSpec.model_validate(raw_spec()).quarters() == []

    def test_a_colour_is_lower_cased(self) -> None:
        spec = ChartSpec.model_validate(raw_spec(series={"amazon": "#FF9900"}, market_color="#ABCDEF"))

        assert spec.series[MarketPlayer.AMAZON] == "#ff9900"
        assert spec.market_color == "#abcdef"

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("vintage", "2020"),
            ("first", "Q1 2020"),
            ("last", "2020Q5"),
            ("period", "2020-01"),
            ("x_axis", [[0, 1]]),
            ("y_axis", [[0, 5], [10, 5]]),
            ("x_axis", "left"),
            ("x_axis", [0, 1]),
            ("series", {"amazon": "orange"}),
            ("series", "orange"),
            ("market_color", "blue"),
            ("market_color", 3),
            ("tolerance", 0),
            ("radius", 0),
            ("market_bn", 0),
            ("kind", "radar"),
            ("segment", "a-market"),
            ("unknown", 1),
        ],
    )
    def test_an_invalid_field_is_refused(self, field: str, value: JsonValue) -> None:
        with pytest.raises(ValidationError):
            ChartSpec.model_validate(raw_spec(**{field: value}))


class TestStatedShare:
    def test_a_year_or_a_quarter(self) -> None:
        assert StatedShare.model_validate(raw_stated()).period == "2014"
        assert StatedShare.model_validate(raw_stated(period="2013Q4")).period == "2013Q4"

    def test_the_shares_are_by_player(self) -> None:
        stated = StatedShare.model_validate(raw_stated(shares={"amazon": 28, "ibm": 7.5}))

        assert stated.shares == {MarketPlayer.AMAZON: 28, MarketPlayer.IBM: 7.5}

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("period", "2013H1"),
            ("period", 2013),
            ("shares", {"amazon": 101}),
            ("shares", {"amazon": "a lot"}),
            ("shares", 3),
            ("shares", {"nobody": 3}),
            ("market_bn", -1),
            ("quote", ""),
            ("article", ""),
        ],
    )
    def test_an_invalid_field_is_refused(self, field: str, value: JsonValue) -> None:
        with pytest.raises(ValidationError):
            StatedShare.model_validate(raw_stated(**{field: value}))


class TestChartCatalog:
    def test_each_article_is_listed_once_in_order(self) -> None:
        catalog = ChartCatalog.model_validate(
            {
                "charts": [raw_spec(article="b"), raw_spec(article="a", image="other.jpg")],
                "stated": [raw_stated(article="b"), raw_stated(article="c")],
            }
        )

        assert catalog.articles() == ["b", "a", "c"]

    def test_an_empty_catalogue(self) -> None:
        assert ChartCatalog().articles() == []
