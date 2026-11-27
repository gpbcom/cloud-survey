from __future__ import annotations

from datetime import date
from typing import List

import pytest
from pydantic import ValidationError

from models.cloud.enums import CloudProvider
from models.markets.field_check import RawValue
from models.pricing.compare.compare_line import CompareLine
from models.pricing.compare.compare_query import CompareQuery
from models.pricing.compare.compare_result import CompareResult
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.enums import CompareMode, PriceValueMode, Redundancy, RegionAggregate, ResidencyRule
from models.pricing.exception import InvalidCompareLineError, InvalidCompareQueryError, InvalidRegionChoiceError


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


class TestRegionChoice:
    def test_a_choice_with_regions_is_eligible(self) -> None:
        choice = RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"], distance_km=0, zones=3)

        assert choice.eligible()

    def test_a_choice_without_region_is_not_eligible(self) -> None:
        assert not RegionChoice(provider=CloudProvider.AWS, reason="No region in France.").eligible()

    @pytest.mark.parametrize(
        ("field", "value"),
        [("distance_km", -1), ("zones", 0), ("opened", 1990), ("label", "x" * 301), ("regions", "a")],
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            RegionChoice.model_validate({"provider": "scaleway", field: value})

        assert errors_of(caught.value) == [InvalidRegionChoiceError.__name__]


class TestCompareQuery:
    def test_the_defaults_compare_a_profile_in_absolute_dollars_anywhere(self) -> None:
        query = CompareQuery()

        assert query.mode is CompareMode.PROFILE
        assert query.value_mode is PriceValueMode.ABSOLUTE
        assert query.residency is ResidencyRule.ANYWHERE
        assert query.redundancy is Redundancy.SINGLE_ZONE
        assert query.aggregate is RegionAggregate.MEDIAN

    def test_the_overrides_are_read_per_provider(self) -> None:
        query = CompareQuery.model_validate({"overrides": {"scaleway": [" fr-par ", ""]}, "founded": "2016-01-01"})

        assert query.overrides == {CloudProvider.SCALEWAY: ["fr-par"]}
        assert query.founded == date(2016, 1, 1)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("mode", "cheapest"),
            ("providers", ["nowhere-cloud"]),
            ("country", "fra"),
            ("overrides", {"nowhere-cloud": ["x"]}),
            ("overrides", {"scaleway": "fr-par"}),
            ("reference", "nowhere-cloud"),
            ("founded", "soon"),
        ],
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            CompareQuery.model_validate({field: value})

        assert errors_of(caught.value) == [InvalidCompareQueryError.__name__]


class TestCompareLine:
    def test_the_points_are_sorted_by_month(self) -> None:
        line = CompareLine(
            key="aws",
            label="AWS",
            provider=CloudProvider.AWS,
            points=[(date(2020, 2, 29), 2.0), (date(2020, 1, 31), 1.0)],
        )

        assert [value for _, value in line.points] == [1.0, 2.0]

    def test_a_line_without_label_is_rejected(self) -> None:
        with pytest.raises(ValidationError) as caught:
            CompareLine.model_validate({"key": "aws", "label": "", "provider": "amazon-web-services"})

        assert errors_of(caught.value) == [InvalidCompareLineError.__name__]

    def test_a_result_holds_its_lines_and_choices(self) -> None:
        line = CompareLine(key="aws", label="AWS", provider=CloudProvider.AWS)
        result = CompareResult(
            lines=[line], choices=[RegionChoice(provider=CloudProvider.AWS)], reference=CloudProvider.AWS
        )

        assert result.lines == [line]
        assert result.reference is CloudProvider.AWS
