from __future__ import annotations

from datetime import date
from typing import List, Optional, Tuple

import pytest

from analytics.pricing.compare.price_scale import PriceScale
from models.cloud.enums import CloudProvider
from models.pricing.compare.compare_line import CompareLine
from models.pricing.enums import RegionAggregate

JAN, FEB = date(2025, 1, 31), date(2025, 2, 28)


def line(provider: CloudProvider, points: List[Tuple[date, float]], region: Optional[str] = None) -> CompareLine:
    return CompareLine(
        key=f"{provider.value}|{region}", label=provider.value, provider=provider, region=region, points=points
    )


REGIONS = [
    line(CloudProvider.AWS, [(JAN, 10.0), (FEB, 12.0)], "eu-west-3"),
    line(CloudProvider.AWS, [(JAN, 20.0), (FEB, 12.0)], "eu-central-1"),
    line(CloudProvider.AWS, [(JAN, 60.0)], "us-east-1"),
    line(CloudProvider.SCALEWAY, [(JAN, 8.0), (FEB, 9.0)], "fr-par"),
]


@pytest.fixture
def scale() -> PriceScale:
    return PriceScale()


class TestAggregate:
    @pytest.mark.parametrize(
        ("how", "january"),
        [
            (RegionAggregate.MEDIAN, 20.0),
            (RegionAggregate.CHEAPEST, 10.0),
            (RegionAggregate.MEAN, 30.0),
            (RegionAggregate.DEAREST, 60.0),
        ],
    )
    def test_the_regions_of_a_month_make_one_value(
        self, scale: PriceScale, how: RegionAggregate, january: float
    ) -> None:
        aws, scaleway = scale.aggregate(REGIONS, how)

        assert aws.points[0] == (JAN, january)
        assert aws.points[1] == (FEB, 12.0), "a month counts the regions priced that month"
        assert aws.region is None
        assert "3 regions" in aws.note, "the regions made one are named"
        assert scaleway.points == [(JAN, 8.0), (FEB, 9.0)]

    def test_by_region_keeps_every_line(self, scale: PriceScale) -> None:
        assert scale.aggregate(REGIONS, RegionAggregate.BY_REGION) == REGIONS


class TestReference:
    def test_the_reference_is_100_and_the_others_relative(self, scale: PriceScale) -> None:
        lines = scale.aggregate(REGIONS, RegionAggregate.CHEAPEST)

        aws, scaleway = scale.reference(lines, CloudProvider.AWS)

        assert aws.points == [(JAN, 100.0), (FEB, 100.0)]
        assert scaleway.points == [(JAN, pytest.approx(80.0)), (FEB, pytest.approx(75.0))]

    def test_a_month_without_reference_is_left_out(self, scale: PriceScale) -> None:
        lines = [line(CloudProvider.AWS, [(FEB, 10.0)]), line(CloudProvider.SCALEWAY, [(JAN, 8.0), (FEB, 5.0)])]

        assert scale.reference(lines, CloudProvider.AWS)[1].points == [(FEB, 50.0)]

    def test_a_reference_without_line_indexes_nothing(self, scale: PriceScale) -> None:
        assert scale.reference(REGIONS, CloudProvider.AZURE) == []

    def test_the_latest_value_of_a_line(self, scale: PriceScale) -> None:
        assert scale.latest(REGIONS[0]) == 12.0
        assert scale.latest(line(CloudProvider.AWS, [])) is None
