from __future__ import annotations

from datetime import date
from typing import Dict, List
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.pricing.compare.price_comparison import PriceComparison
from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.file_loader import PricingFileLoader
from conf import GROWTH_SCENARIOS_PATH, PRICE_REGIONS_PATH
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.field_check import RawValue
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.compare_query import CompareQuery
from models.pricing.enums import CompareMode, CostPeriod, PriceValueMode, ResidencyRule
from models.pricing.growth.growth_catalog import GrowthCatalog
from models.pricing.location.region_catalog import RegionCatalog
from models.pricing.profiles.item_price_series import ItemPriceSeries

JAN, FEB = date(2025, 1, 31), date(2025, 2, 28)
STORED: Dict[CloudProvider, List[str]] = {
    CloudProvider.AWS: ["eu-west-3", "eu-west-3-wl1-cmn1", "us-east-1", "global"],
    CloudProvider.SCALEWAY: ["fr-par-1", "fr-par-2", "nl-ams-1"],
    CloudProvider.HUAWEI: ["ap-southeast-1", "eu-west-0"],
}
PROFILE = UsageProfile.model_validate({"name": "Web", "items": [{"label": "Servers", "unit": "hour", "quantity": 100}]})


def series(provider: CloudProvider, region: str, price: float) -> ItemPriceSeries:
    return ItemPriceSeries(label="Servers", provider=provider, region=region, points=[(JAN, price), (FEB, price)])


@pytest.fixture
def comparison() -> PriceComparison:
    files = PricingFileLoader()
    built = PriceComparison(
        MagicMock(),
        PricingConfigLoader().load().evolution,
        files.load(RegionCatalog, PRICE_REGIONS_PATH),
        files.load(GrowthCatalog, GROWTH_SCENARIOS_PATH),
        AssumptionSet(),
    )
    built._offers = AsyncMock(return_value={"Web": []})  # type: ignore[method-assign]
    return built


def query(**fields: RawValue) -> CompareQuery:
    return CompareQuery.model_validate({"country": "fr", "residency": "jurisdiction", "profile": "Web", **fields})


class TestChoices:
    def test_each_provider_gets_its_nearest_allowed_region(self, comparison: PriceComparison) -> None:
        choices = {choice.provider: choice for choice in comparison.choices(query(), STORED)}

        assert choices[CloudProvider.AWS].regions[0] == "eu-west-3"
        assert choices[CloudProvider.SCALEWAY].regions == ["fr-par-1", "fr-par-2"]
        assert choices[CloudProvider.HUAWEI].regions == ["eu-west-0"]

    def test_an_unknown_country_keeps_every_region(self, comparison: PriceComparison) -> None:
        choices = comparison.choices(query(country="zz", residency=ResidencyRule.COUNTRY.value), STORED)

        assert all(choice.label.startswith("every region") for choice in choices)


class TestProfile:
    async def test_each_provider_keeps_only_its_own_regions(self, comparison: PriceComparison) -> None:
        prices = [
            series(CloudProvider.AWS, "eu-west-3", 0.1),
            series(CloudProvider.AWS, "eu-west-3-wl1-cmn1", 0.3),
            series(CloudProvider.HUAWEI, "eu-west-0", 0.05),
            series(CloudProvider.AWS, "eu-west-0", 0.01),
        ]
        comparison.history.item_prices = AsyncMock(return_value=prices)  # type: ignore[method-assign]

        result = await comparison.run(
            query(providers=["amazon-web-services", "huawei-cloud"]), {"Web": PROFILE}, STORED
        )

        values = {line.provider: line.points[0][1] for line in result.lines}
        assert values == {CloudProvider.AWS: pytest.approx(10.0), CloudProvider.HUAWEI: pytest.approx(5.0)}
        assert result.unit == "$/month"
        assert {line.provider: dict(line.breakdown) for line in result.lines}[CloudProvider.AWS] == {
            "Servers": pytest.approx(10.0)
        }

    async def test_a_year_and_the_reference_index(self, comparison: PriceComparison) -> None:
        prices = [series(CloudProvider.AWS, "eu-west-3", 0.1), series(CloudProvider.HUAWEI, "eu-west-0", 0.05)]
        comparison.history.item_prices = AsyncMock(return_value=prices)  # type: ignore[method-assign]

        result = await comparison.run(
            query(
                providers=["amazon-web-services", "huawei-cloud"],
                period=CostPeriod.YEAR.value,
                value_mode=PriceValueMode.REFERENCE_INDEX.value,
                reference="amazon-web-services",
            ),
            {"Web": PROFILE},
            STORED,
        )

        assert result.reference is CloudProvider.AWS
        assert {line.provider: line.points[0][1] for line in result.lines} == {
            CloudProvider.AWS: pytest.approx(100.0),
            CloudProvider.HUAWEI: pytest.approx(50.0),
        }

    async def test_a_provider_without_region_allowed_is_named(self, comparison: PriceComparison) -> None:
        comparison.history.item_prices = AsyncMock(return_value=[])  # type: ignore[method-assign]

        result = await comparison.run(
            query(country="ch", residency="country", providers=["scaleway"]), {"Web": PROFILE}, STORED
        )

        assert result.lines == []
        assert any(note.startswith("scaleway: No region") for note in result.notes)


class TestGuards:
    @pytest.mark.parametrize(
        ("mode", "said"),
        [
            (CompareMode.PROFILE, "usage profile"),
            (CompareMode.GROWTH, "growth scenario"),
            (CompareMode.CATEGORY, "category"),
            (CompareMode.EQUIVALENTS, "services"),
        ],
    )
    async def test_a_comparison_without_its_subject_says_what_to_pick(
        self, comparison: PriceComparison, mode: CompareMode, said: str
    ) -> None:
        result = await comparison.run(query(mode=mode.value, profile=None), {}, STORED)

        assert result.lines == []
        assert said in result.notes[0]
