from __future__ import annotations

from datetime import date
from typing import Dict

import pytest

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from analytics.pricing.growth.growth_coster import GrowthCoster
from models.cloud.enums import CloudProvider, FreeTierKind
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.field_check import RawValue
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.enums import GrowthGap
from models.pricing.growth.growth_scenario import GrowthScenario
from models.pricing.growth.stage_prices import StagePrices
from models.pricing.profiles.free_offer import FreeOffer

SMALL = UsageProfile.model_validate({"name": "Small", "items": [{"label": "VM", "unit": "hour", "quantity": 100}]})
LARGE = UsageProfile.model_validate({"name": "Large", "items": [{"label": "VM", "unit": "hour", "quantity": 1000}]})
SCENARIO = GrowthScenario.model_validate(
    {
        "key": "saas",
        "title": "SaaS",
        "horizon_months": 12,
        "stages": [
            {"profile": "Small", "label": "Start-up"},
            {"profile": "Large", "label": "Scale-up", "start_month": 4, "ramp_months": 1},
        ],
    }
)
FOUNDED = date(2025, 1, 1)
LATEST = date(2025, 6, 30)
OPEN = {2025: RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"], label="eu-west-3 (Paris)")}


def months(start: int, end: int) -> Dict[date, float]:
    coster = GrowthCoster(calculator())
    return {coster._month_end(FOUNDED, index): 0.1 for index in range(start, end)}


def calculator() -> WorkloadCalculator:
    return WorkloadCalculator(AssumptionSet(), UsageQuantifier(PricingConfigLoader().load().evolution.durations))


def stages(**extra: RawValue) -> Dict[str, StagePrices]:
    table = {"eu-west-3": {"VM": months(0, 6)}}
    return {
        "Small": StagePrices.model_validate({"profile": SMALL, "tables": table, **extra}),
        "Large": StagePrices.model_validate({"profile": LARGE, "tables": table, **extra}),
    }


@pytest.fixture
def coster() -> GrowthCoster:
    return GrowthCoster(calculator())


class TestGrowthCoster:
    def test_the_stages_follow_each_other_through_their_ramp(self, coster: GrowthCoster) -> None:
        line = coster.cost(SCENARIO, FOUNDED, CloudProvider.AWS, stages(), OPEN, LATEST)

        values = [round(value, 2) for _, value in line.monthly]
        assert values[:6] == [10.0, 10.0, 10.0, 10.0, 55.0, 100.0]
        assert line.cumulative[-1][1] == pytest.approx(sum(value for _, value in line.monthly))
        assert line.regions == "eu-west-3 (Paris)"

    def test_the_months_past_the_history_are_priced_at_the_latest_prices(self, coster: GrowthCoster) -> None:
        line = coster.cost(SCENARIO, FOUNDED, CloudProvider.AWS, stages(), OPEN, LATEST)

        assert line.projected_from == date(2025, 7, 31)
        assert len(line.monthly) == 12
        assert line.monthly[-1][1] == pytest.approx(100.0)

    def test_a_service_not_launched_yet_has_no_cost(self, coster: GrowthCoster) -> None:
        line = coster.cost(
            SCENARIO, FOUNDED, CloudProvider.AWS, stages(launches={"VM": date(2025, 3, 15)}), OPEN, LATEST
        )

        assert line.gaps[:2] == [
            (date(2025, 1, 31), GrowthGap.NOT_LAUNCHED),
            (date(2025, 2, 28), GrowthGap.NOT_LAUNCHED),
        ]
        assert line.monthly[0][0] == date(2025, 3, 31)

    def test_a_month_before_the_archives_has_no_cost(self, coster: GrowthCoster) -> None:
        late = {
            "Small": StagePrices(profile=SMALL, tables={"eu-west-3": {"VM": months(2, 6)}}),
            "Large": StagePrices(profile=LARGE, tables={"eu-west-3": {"VM": months(2, 6)}}),
        }

        line = coster.cost(SCENARIO, FOUNDED, CloudProvider.AWS, late, OPEN, LATEST)

        assert line.gaps[0] == (date(2025, 1, 31), GrowthGap.NOT_ARCHIVED)

    def test_a_region_not_open_yet_has_no_cost(self, coster: GrowthCoster) -> None:
        choices = {
            2024: RegionChoice(provider=CloudProvider.AWS, reason="No region open."),
            2026: RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"]),
        }
        founded = date(2024, 7, 1)

        line = coster.cost(SCENARIO, founded, CloudProvider.AWS, stages(), choices, LATEST)

        assert line.gaps[0] == (date(2024, 7, 31), GrowthGap.REGION_NOT_OPEN)

    def test_a_provider_without_region_allowed_is_not_eligible(self, coster: GrowthCoster) -> None:
        never = {2025: RegionChoice(provider=CloudProvider.AWS, reason="No region in Switzerland.")}

        line = coster.cost(SCENARIO, FOUNDED, CloudProvider.AWS, stages(), never, LATEST)

        assert line.monthly == []
        assert {gap for _, gap in line.gaps} == {GrowthGap.NOT_ELIGIBLE}

    def test_the_sign_up_credit_pays_the_first_bills(self, coster: GrowthCoster) -> None:
        credit = FreeOffer(provider=CloudProvider.AWS, kind=FreeTierKind.CREDIT, usd=25, days=365)

        line = coster.cost(SCENARIO, FOUNDED, CloudProvider.AWS, stages(offers=[credit]), OPEN, LATEST)

        assert [round(value, 2) for _, value in line.monthly[:4]] == [0.0, 0.0, 5.0, 10.0]
        assert line.free_saved == pytest.approx(25.0)

    def test_the_redundancy_multiplies_the_cost(self, coster: GrowthCoster) -> None:
        line = coster.cost(SCENARIO, FOUNDED, CloudProvider.AWS, stages(), OPEN, LATEST, factor=2)

        assert line.monthly[0][1] == pytest.approx(20.0)

    def test_a_year_sums_the_twelve_months_from_the_founding(self, coster: GrowthCoster) -> None:
        founded = date(2025, 3, 1)
        points = [(coster._month_end(founded, index), 1.0) for index in range(15)]

        assert coster.per_year(points, founded) == [(date(2026, 2, 28), 12.0), (date(2026, 5, 31), 3.0)]
