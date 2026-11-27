from __future__ import annotations

from decimal import Decimal
from typing import Dict, Optional

import pytest

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.markets.field_check import RawValue
from models.pricing.assumptions.billing_rule import BillingRule

PER_SECOND = BillingRule(increment_s=1, minimum_s=60)
PER_HOUR = BillingRule(increment_s=3600, minimum_s=3600)


@pytest.fixture(scope="module")
def quantifier() -> UsageQuantifier:
    return UsageQuantifier(PricingConfigLoader().load().evolution.durations)


def item(
    unit: str = "hour", quantity: float = 1460, usage: Optional[Dict[str, RawValue]] = None, **extra: RawValue
) -> UsageItem:
    return UsageItem.model_validate({"label": "Workers", "unit": unit, "quantity": quantity, "usage": usage, **extra})


def billed(
    quantifier: UsageQuantifier, value: UsageItem, rule: BillingRule = PER_SECOND, month: int = 0, **assumed: float
) -> Decimal:
    quantity, _ = quantifier.billed(value, UsageAssumptions.model_validate(assumed), rule, month)
    return quantity


class TestFixed:
    def test_a_fixed_quantity_is_billed_as_written_times_the_scale(self, quantifier: UsageQuantifier) -> None:
        assert billed(quantifier, item()) == Decimal(1460)
        assert billed(quantifier, item(), scale=2) == Decimal(2920)


class TestInstances:
    def test_two_instances_always_on_are_billed_730_hours_each(self, quantifier: UsageQuantifier) -> None:
        value = item(usage={"driver": "instances", "count": 2})

        assert float(billed(quantifier, value)) == pytest.approx(1460, rel=1e-4)

    def test_a_business_hours_schedule_is_billed_its_hours(self, quantifier: UsageQuantifier) -> None:
        value = item(usage={"driver": "instances", "count": 1})

        assert float(billed(quantifier, value, hours_per_day=10, active_days=22)) == pytest.approx(220)

    def test_a_short_daily_run_is_rounded_up_to_the_hour_where_billed_per_hour(
        self, quantifier: UsageQuantifier
    ) -> None:
        value = item(usage={"driver": "instances", "count": 1})

        per_second = billed(quantifier, value, PER_SECOND, hours_per_day=24, uptime=0.05, active_days=30)
        per_hour = billed(quantifier, value, PER_HOUR, hours_per_day=24, uptime=0.05, active_days=30)

        assert float(per_second) == pytest.approx(36)
        assert float(per_hour) == pytest.approx(60), "1.2 hours a day billed 2 hours"

    def test_a_vcpu_hour_unit_bills_each_vcpu(self, quantifier: UsageQuantifier) -> None:
        value = item(unit="vcpu-hour", usage={"driver": "instances", "count": 1}, minimums={"vcpu": 4})

        assert float(billed(quantifier, value, active_days=30)) == pytest.approx(4 * 720)

    def test_a_monthly_unit_bills_months(self, quantifier: UsageQuantifier) -> None:
        value = item(unit="month", usage={"driver": "instances", "count": 3})

        assert float(billed(quantifier, value)) == pytest.approx(3, rel=1e-4)

    def test_a_unit_without_time_keeps_its_fixed_quantity(self, quantifier: UsageQuantifier) -> None:
        quantity, note = quantifier.billed(
            item(unit="request", quantity=5, usage={"driver": "instances"}), UsageAssumptions(), PER_SECOND
        )

        assert quantity == Decimal(5)
        assert "no time" in note


class TestRuns:
    @pytest.mark.parametrize(("rule", "hours"), [(PER_SECOND, 300 * 7 / 60), (PER_HOUR, 300.0)])
    def test_each_run_is_rounded_up_by_the_billing_rule(
        self, quantifier: UsageQuantifier, rule: BillingRule, hours: float
    ) -> None:
        value = item(usage={"driver": "runs", "count": 300})

        assert float(billed(quantifier, value, rule, run_minutes=7)) == pytest.approx(hours)

    def test_a_run_shorter_than_the_minimum_is_billed_the_minimum(self, quantifier: UsageQuantifier) -> None:
        value = item(unit="second", usage={"driver": "runs", "count": 1000})

        assert float(billed(quantifier, value, PER_SECOND, run_minutes=0.1)) == pytest.approx(60_000)


class TestUsers:
    def test_requests_come_from_the_users_of_the_assumptions(self, quantifier: UsageQuantifier) -> None:
        value = item(unit="request", quantity=0, usage={"driver": "users"})

        assert float(billed(quantifier, value, users=5000, requests_per_user_day=40, active_days=30)) == 6_000_000

    def test_egress_per_user_is_spread_over_the_active_days(self, quantifier: UsageQuantifier) -> None:
        value = item(unit="gib", quantity=0, usage={"driver": "users", "count": 1000})

        assert float(billed(quantifier, value, egress_gib_per_user=0.5, active_days=30)) == pytest.approx(500)

    def test_the_item_rate_wins_over_the_assumptions(self, quantifier: UsageQuantifier) -> None:
        value = item(unit="request", quantity=0, usage={"driver": "users", "count": 10, "rate": 2})

        assert float(billed(quantifier, value, requests_per_user_day=40, active_days=30)) == 600

    def test_a_unit_without_rate_bills_nothing_and_says_so(self, quantifier: UsageQuantifier) -> None:
        quantity, note = quantifier.billed(
            item(unit="token", quantity=0, usage={"driver": "users", "count": 10}), UsageAssumptions(), PER_SECOND
        )

        assert quantity == 0
        assert "no rate" in note


class TestStorage:
    def test_the_data_stored_grows_each_month(self, quantifier: UsageQuantifier) -> None:
        value = item(unit="gib-month", quantity=100, usage={"driver": "storage"})

        assert float(billed(quantifier, value, storage_growth=0.1)) == pytest.approx(100)
        assert float(billed(quantifier, value, month=2, storage_growth=0.1)) == pytest.approx(121)

    def test_a_gib_hour_unit_is_converted(self, quantifier: UsageQuantifier) -> None:
        value = item(unit="gib-hour", quantity=0, usage={"driver": "storage", "count": 10})

        assert float(billed(quantifier, value)) == pytest.approx(7300)

    def test_a_unit_without_storage_keeps_its_fixed_quantity(self, quantifier: UsageQuantifier) -> None:
        quantity, note = quantifier.billed(
            item(unit="request", quantity=7, usage={"driver": "storage"}), UsageAssumptions(), PER_SECOND
        )

        assert quantity == 7
        assert "no storage" in note
