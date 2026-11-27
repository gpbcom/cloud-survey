from __future__ import annotations

from datetime import date
from typing import List
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.pricing.compare.price_comparison import PriceComparison
from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.item_resolver import ItemResolver
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from analytics.pricing.file_loader import PricingFileLoader
from conf import GROWTH_SCENARIOS_PATH, PRICE_REGIONS_PATH
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.compare_query import CompareQuery
from models.pricing.growth.growth_catalog import GrowthCatalog
from models.pricing.location.region_catalog import RegionCatalog
from models.pricing.profiles.item_price_series import ItemPriceSeries

JAN, FEB, MAR = date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31)
SEP = ItemResolver.SEPARATOR
PROFILE = UsageProfile.model_validate(
    {
        "name": "Document store",
        "items": [
            {"label": "App", "concept": "Virtual machines", "unit": "hour", "quantity": 730},
            {
                "label": "Documents",
                "concept": "Managed document database",
                "unit": "hour",
                "quantity": 730,
                "fallbacks": [
                    {"label": "Replica set", "concept": "Virtual machines", "unit": "hour", "quantity": 2190},
                    {"label": "Disks", "concept": "Persistent block volumes", "unit": "gib-month", "quantity": 300},
                ],
            },
            {
                "label": "Quantum emulator",
                "concept": "Quantum emulators",
                "unit": "hour",
                "quantity": 10,
                "optional": True,
            },
        ],
    }
)


def series(provider: CloudProvider, label: str, price: float, months: List[date]) -> ItemPriceSeries:
    return ItemPriceSeries(label=label, provider=provider, region="", points=[(month, price) for month in months])


@pytest.fixture
def calculator() -> WorkloadCalculator:
    return WorkloadCalculator(AssumptionSet(), UsageQuantifier(PricingConfigLoader().load().evolution.durations))


class TestItemResolver:
    def test_the_fallbacks_are_priced_under_their_own_label(self) -> None:
        labels = [item.label for item in ItemResolver().priced_items(PROFILE)]

        assert labels == ["App", "Documents", "Quantum emulator", f"Documents{SEP}Replica set", f"Documents{SEP}Disks"]

    def test_a_provider_pricing_the_service_keeps_it(self) -> None:
        resolved, notes = ItemResolver().resolve(PROFILE, ["App", "Documents", "Quantum emulator"])

        assert [item.label for item in resolved.items] == ["App", "Documents", "Quantum emulator"]
        assert notes == []

    def test_a_provider_without_the_service_runs_its_fallbacks_and_leaves_the_optional_out(self) -> None:
        resolved, notes = ItemResolver().resolve(PROFILE, ["App", f"Documents{SEP}Replica set", f"Documents{SEP}Disks"])

        assert [item.label for item in resolved.items] == ["App", f"Documents{SEP}Replica set", f"Documents{SEP}Disks"]
        assert notes == [
            "Documents: no equivalent service, replaced by Replica set + Disks.",
            "Quantum emulator: no equivalent service, left out (optional).",
        ]

    def test_a_fallback_not_fully_priced_keeps_the_item_missing(self) -> None:
        resolved, notes = ItemResolver().resolve(PROFILE, ["App", f"Documents{SEP}Replica set", "Quantum emulator"])

        assert "Documents" in [item.label for item in resolved.items]
        assert notes == []


class TestCalculatorWithExclusiveServices:
    def test_each_provider_is_costed_with_what_it_would_run(self, calculator: WorkloadCalculator) -> None:
        prices = [
            series(CloudProvider.AZURE, "App", 0.1, [JAN]),
            series(CloudProvider.AZURE, "Documents", 0.5, [JAN]),
            series(CloudProvider.AZURE, "Quantum emulator", 2.0, [JAN]),
            series(CloudProvider.AWS, "App", 0.1, [JAN]),
            series(CloudProvider.AWS, f"Documents{SEP}Replica set", 0.1, [JAN]),
            series(CloudProvider.AWS, f"Documents{SEP}Disks", 0.08, [JAN]),
        ]

        aws, azure = calculator.costs(PROFILE, prices)

        assert azure.points == [(JAN, pytest.approx(73 + 365 + 20))]
        assert azure.substitutions == []
        assert aws.points == [(JAN, pytest.approx(73 + 219 + 24))], "the replica set and its disks, no emulator"
        assert aws.missing == []
        assert aws.substitutions == [
            "Documents: no equivalent service, replaced by Replica set + Disks.",
            "Quantum emulator: no equivalent service, left out (optional).",
        ]

    def test_a_service_launched_later_runs_its_fallbacks_until_then(self, calculator: WorkloadCalculator) -> None:
        prices = [
            series(CloudProvider.AWS, "App", 0.1, [JAN, FEB, MAR]),
            series(CloudProvider.AWS, "Documents", 0.2, [MAR]),
            series(CloudProvider.AWS, f"Documents{SEP}Replica set", 0.1, [JAN, FEB, MAR]),
            series(CloudProvider.AWS, f"Documents{SEP}Disks", 0.08, [JAN, FEB, MAR]),
        ]

        (aws,) = calculator.costs(PROFILE, prices)

        assert dict(aws.points) == {
            JAN: pytest.approx(73 + 219 + 24),
            FEB: pytest.approx(73 + 219 + 24),
            MAR: pytest.approx(73 + 146),
        }

    def test_a_provider_without_the_service_nor_its_fallbacks_misses_it(self, calculator: WorkloadCalculator) -> None:
        (aws,) = calculator.costs(PROFILE, [series(CloudProvider.AWS, "App", 0.1, [JAN])])

        assert aws.points == []
        assert aws.missing == ["Documents"]


class TestComparisonWithExclusiveServices:
    async def test_the_replacements_are_said_in_the_provider_notes(self) -> None:
        files = PricingFileLoader()
        comparison = PriceComparison(
            MagicMock(),
            PricingConfigLoader().load().evolution,
            files.load(RegionCatalog, PRICE_REGIONS_PATH),
            files.load(GrowthCatalog, GROWTH_SCENARIOS_PATH),
            AssumptionSet(),
        )
        comparison._offers = AsyncMock(return_value={"Document store": []})  # type: ignore[method-assign]
        comparison.history.item_prices = AsyncMock(  # type: ignore[method-assign]
            return_value=[
                series(CloudProvider.AWS, "App", 0.1, [JAN]).model_copy(update={"region": "eu-west-3"}),
                series(CloudProvider.AWS, f"Documents{SEP}Replica set", 0.1, [JAN]).model_copy(
                    update={"region": "eu-west-3"}
                ),
                series(CloudProvider.AWS, f"Documents{SEP}Disks", 0.08, [JAN]).model_copy(
                    update={"region": "eu-west-3"}
                ),
            ]
        )
        stored = {CloudProvider.AWS: ["eu-west-3"]}

        result = await comparison.run(
            CompareQuery(profile="Document store", providers=[CloudProvider.AWS]), {"Document store": PROFILE}, stored
        )

        assert result.lines[0].points[0][1] == pytest.approx(73 + 219 + 24)
        assert "amazon-web-services: Documents: no equivalent service, replaced by Replica set + Disks." in result.notes
