from __future__ import annotations

from datetime import date
from typing import List

import pytest

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from models.cloud.enums import CloudProvider, FreeTierKind
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.enums import CostPeriod
from models.pricing.profiles.free_offer import FreeOffer
from models.pricing.profiles.item_price_series import ItemPriceSeries

JAN, FEB = date(2025, 1, 31), date(2025, 2, 28)
PROFILE = UsageProfile.model_validate(
    {
        "name": "Web",
        "items": [
            {"label": "Servers", "unit": "hour", "quantity": 1460},
            {"label": "Disk", "unit": "gib-month", "quantity": 100, "usage": {"driver": "storage"}},
        ],
    }
)


@pytest.fixture
def calculator() -> WorkloadCalculator:
    assumptions = AssumptionSet.model_validate({"defaults": {"storage_growth": 0.1}})
    return WorkloadCalculator(assumptions, UsageQuantifier(PricingConfigLoader().load().evolution.durations))


def series(label: str, price: float, region: str = "", provider: CloudProvider = CloudProvider.AWS) -> ItemPriceSeries:
    return ItemPriceSeries(label=label, provider=provider, region=region, points=[(JAN, price), (FEB, price)])


class TestCosts:
    def test_a_month_costs_the_quantities_billed_times_the_prices(self, calculator: WorkloadCalculator) -> None:
        costs = calculator.costs(PROFILE, [series("Servers", 0.1), series("Disk", 0.02)])

        assert len(costs) == 1
        assert costs[0].points == [(JAN, pytest.approx(148.0)), (FEB, pytest.approx(148.0))]
        assert costs[0].region is None
        assert dict(costs[0].breakdown) == {"Servers": pytest.approx(146.0), "Disk": pytest.approx(2.0)}

    def test_a_year_sums_twelve_months_the_storage_growing(self, calculator: WorkloadCalculator) -> None:
        costs = calculator.costs(PROFILE, [series("Servers", 0.1), series("Disk", 0.02)], CostPeriod.YEAR)

        disk = sum(100 * 1.1**month * 0.02 for month in range(12))
        assert costs[0].points[0][1] == pytest.approx(146 * 12 + disk)

    def test_a_provider_missing_an_item_has_no_cost(self, calculator: WorkloadCalculator) -> None:
        costs = calculator.costs(PROFILE, [series("Servers", 0.1)])

        assert costs[0].points == []
        assert costs[0].missing == ["Disk"]

    def test_the_redundancy_factor_multiplies_the_cost(self, calculator: WorkloadCalculator) -> None:
        costs = calculator.costs(PROFILE, [series("Servers", 0.1), series("Disk", 0.02)], factor=2)

        assert costs[0].points[0][1] == pytest.approx(296.0)

    def test_a_global_price_applies_in_every_region(self, calculator: WorkloadCalculator) -> None:
        prices: List[ItemPriceSeries] = [
            series("Servers", 0.1, "eu-west-3"),
            series("Servers", 0.08, "us-east-1"),
            series("Disk", 0.02, "global"),
        ]

        costs = calculator.costs(PROFILE, prices)

        assert [(cost.region, round(cost.points[0][1], 2)) for cost in costs] == [
            ("eu-west-3", 148.0),
            ("us-east-1", 118.8),
        ]

    def test_an_always_free_quota_lowers_the_bill(self, calculator: WorkloadCalculator) -> None:
        free = FreeOffer(provider=CloudProvider.AWS, kind=FreeTierKind.ALWAYS_FREE, label="Servers", quantity=750)
        trial = FreeOffer(provider=CloudProvider.AWS, kind=FreeTierKind.TRIAL_MONTHS, label="Disk", quantity=100)

        costs = calculator.costs(PROFILE, [series("Servers", 0.1), series("Disk", 0.02)], offers=[free, trial])

        assert costs[0].points[0][1] == pytest.approx(71.0 + 2.0), "the trial applies only in a growth scenario"
        assert costs[0].free_saved == pytest.approx(75.0)

    def test_a_trial_applies_while_the_account_is_young(self, calculator: WorkloadCalculator) -> None:
        trial = FreeOffer(
            provider=CloudProvider.AWS, kind=FreeTierKind.TRIAL_MONTHS, label="Servers", quantity=750, days=365
        )
        prices = {"Servers": 0.1, "Disk": 0.02}

        young = calculator.month_cost(PROFILE, CloudProvider.AWS, prices, offers=[trial], day=30)
        old = calculator.month_cost(PROFILE, CloudProvider.AWS, prices, offers=[trial], day=400)

        assert young is not None
        assert old is not None
        assert young[0] == pytest.approx(73.0)
        assert old[0] == pytest.approx(148.0)

    def test_a_month_without_a_price_has_no_cost(self, calculator: WorkloadCalculator) -> None:
        assert calculator.month_cost(PROFILE, CloudProvider.AWS, {"Servers": 0.1}) is None

    def test_a_profile_without_item_costs_nothing(self, calculator: WorkloadCalculator) -> None:
        assert calculator.costs(UsageProfile(name="Empty"), [series("Servers", 0.1)]) == []


class TestPartialAndZones:
    def test_a_partial_cost_leaves_out_the_items_without_price(self, calculator: WorkloadCalculator) -> None:
        costs = calculator.costs(PROFILE, [series("Servers", 0.1)], partial=True)

        assert costs[0].points[0][1] == pytest.approx(146.0)
        assert costs[0].missing == ["Disk"]

    def test_a_month_without_any_price_has_no_partial_cost(self, calculator: WorkloadCalculator) -> None:
        assert calculator.month_cost(PROFILE, CloudProvider.AWS, {}, partial=True) is None

    def test_the_cheapest_price_of_a_region_is_kept(self, calculator: WorkloadCalculator) -> None:
        prices = [
            series("Servers", 0.1, "eu-west-3"),
            series("Servers", 0.07, "eu-west-3"),
            series("Disk", 0.02, "eu-west-3"),
        ]

        costs = calculator.costs(PROFILE, prices)

        assert costs[0].points[0][1] == pytest.approx(1460 * 0.07 + 2.0)

    def test_a_region_pricing_an_item_itself_wins_over_its_global_price(self, calculator: WorkloadCalculator) -> None:
        prices = [
            series("Servers", 0.1, "eu-west-3"),
            series("Servers", 0.01, "global"),
            series("Disk", 0.02, "global"),
        ]

        assert calculator.costs(PROFILE, prices)[0].points[0][1] == pytest.approx(148.0)

    def test_a_provider_pricing_only_global_has_a_global_region(self, calculator: WorkloadCalculator) -> None:
        costs = calculator.costs(PROFILE, [series("Servers", 0.1, "global"), series("Disk", 0.02, "global")])

        assert [cost.region for cost in costs] == ["global"]
