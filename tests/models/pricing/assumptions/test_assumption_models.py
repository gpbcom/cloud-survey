from __future__ import annotations

from typing import List

import pytest
from pydantic import ValidationError

from models.cloud.enums import CloudProvider, CompanySegment, PriceUnit
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.field_check import RawValue
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.assumptions.billing_rule import BillingRule
from models.pricing.exception import InvalidAssumptionSetError, InvalidBillingRuleError


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


def item(**usage: RawValue) -> UsageItem:
    return UsageItem.model_validate(
        {"label": "Workers", "concept": "Virtual machines", "unit": "hour", "quantity": 730, "os": "Linux", **usage}
    )


class TestBillingRule:
    @pytest.mark.parametrize(
        ("seconds", "increment", "minimum", "billed"),
        [(1.2, 1, 60, 60.0), (61.2, 1, 60, 62.0), (61, 60, 60, 120.0), (10, 3600, 0, 3600.0), (0, 1, 0, 0.0)],
    )
    def test_a_run_is_rounded_up_to_the_increment_and_the_minimum(
        self, seconds: float, increment: int, minimum: int, billed: float
    ) -> None:
        assert BillingRule(increment_s=increment, minimum_s=minimum).billed_seconds(seconds) == billed

    def test_a_rule_matches_its_provider_and_pattern(self) -> None:
        rule = BillingRule(provider=CloudProvider.AWS, pattern="windows")

        assert rule.matches(CloudProvider.AWS, "Virtual machines Windows Workers")
        assert not rule.matches(CloudProvider.AWS, "Virtual machines Linux")
        assert not rule.matches(CloudProvider.AZURE, "Virtual machines Windows")
        assert BillingRule().matches(CloudProvider.AZURE, "anything")

    @pytest.mark.parametrize(("field", "value"), [("pattern", "("), ("increment_s", 0), ("minimum_s", -1)])
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            BillingRule.model_validate({field: value})

        assert errors_of(caught.value) == [InvalidBillingRuleError.__name__]


class TestAssumptionSet:
    def test_an_item_layers_its_own_over_its_profile_stage_and_defaults(self) -> None:
        assumptions = AssumptionSet.model_validate(
            {
                "defaults": {"hours_per_day": 24, "uptime": 1, "users": 10},
                "stages": {"startup": {"users": 1000, "uptime": 0.9}},
            }
        )
        workers = item(usage={"driver": "instances", "count": 2, "assumptions": {"uptime": 0.25}})
        profile = UsageProfile(
            name="MVP", segment=CompanySegment.STARTUP, items=[workers], assumptions=UsageAssumptions(hours_per_day=10)
        )

        layered = assumptions.layered(workers, profile)

        assert (layered.value("users"), layered.value("hours_per_day"), layered.value("uptime")) == (1000, 10, 0.25)
        assert assumptions.layered(workers, profile, CompanySegment.SCALE_UP).value("users") == 10

    def test_the_first_matching_rule_wins_and_billing_is_continuous_without(self) -> None:
        aws = BillingRule(provider=CloudProvider.AWS, pattern="windows", increment_s=3600)
        fallback = BillingRule(provider=CloudProvider.AWS, increment_s=1, minimum_s=60)
        assumptions = AssumptionSet(billing=[aws, fallback])

        assert assumptions.rule(CloudProvider.AWS, item(os="Windows")) is aws
        assert assumptions.rule(CloudProvider.AWS, item()) is fallback
        assert assumptions.rule(CloudProvider.AZURE, item()).minimum_s == 0
        assert assumptions.rules_of(CloudProvider.AWS) == [aws, fallback]

    @pytest.mark.parametrize(("field", "value"), [("stages", {"unicorn": {}}), ("defaults", "24h"), ("billing", "x")])
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            AssumptionSet.model_validate({field: value})

        assert InvalidAssumptionSetError.__name__ in errors_of(caught.value)

    def test_an_item_unit_is_kept(self) -> None:
        assert item().unit is PriceUnit.HOUR
