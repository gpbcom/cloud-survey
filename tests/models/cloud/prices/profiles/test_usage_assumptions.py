from __future__ import annotations

from decimal import Decimal
from typing import List

import pytest
from pydantic import ValidationError

from models.cloud.enums import UsageDriver
from models.cloud.prices.exception import (
    InvalidAssumptionsError,
    InvalidDriverCountError,
    InvalidDriverError,
    InvalidFallbacksError,
    InvalidHoursPerDayError,
    InvalidOptionalError,
    InvalidRunMinutesError,
    InvalidUptimeError,
    InvalidUsageError,
)
from models.cloud.prices.profiles.item_usage import ItemUsage
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.field_check import RawValue


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


class TestUsageAssumptions:
    def test_an_assumption_set_here_replaces_the_one_below(self) -> None:
        layered = UsageAssumptions(uptime=0.5).over(UsageAssumptions(uptime=1, hours_per_day=10))

        assert (layered.uptime, layered.hours_per_day) == (0.5, 10)
        assert layered.set_names() == ["hours_per_day", "uptime"]

    def test_an_assumption_no_level_sets_takes_its_default(self) -> None:
        assert UsageAssumptions().value("active_days") == pytest.approx(30.4167, abs=1e-4)
        assert UsageAssumptions().value("hours_per_day") * UsageAssumptions().value("active_days") == pytest.approx(730)

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [
            ("hours_per_day", 25, InvalidHoursPerDayError),
            ("uptime", 1.5, InvalidUptimeError),
            ("uptime", -0.1, InvalidUptimeError),
            ("run_minutes", 0, InvalidRunMinutesError),
        ],
    )
    def test_an_out_of_range_assumption_raises_its_error(self, field: str, value: float, error: type) -> None:
        with pytest.raises(ValidationError) as caught:
            UsageAssumptions.model_validate({field: value})

        assert errors_of(caught.value) == [error.__name__]


class TestItemUsage:
    def test_an_item_without_usage_keeps_its_fixed_quantity(self) -> None:
        item = UsageItem.model_validate({"label": "Disk", "unit": "gib-month", "quantity": 100})

        assert item.usage is None

    def test_an_item_reads_its_drivers_and_own_assumptions(self) -> None:
        item = UsageItem.model_validate(
            {
                "label": "Workers",
                "unit": "hour",
                "quantity": 0,
                "usage": {"driver": "instances", "count": "2", "assumptions": {"uptime": 0.3}},
            }
        )

        assert item.usage is not None
        assert (item.usage.driver, item.usage.count) == (UsageDriver.INSTANCES, Decimal(2))
        assert item.usage.assumptions == UsageAssumptions(uptime=0.3)

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [
            ("driver", "magic", InvalidDriverError),
            ("count", -1, InvalidDriverCountError),
            ("assumptions", "always", InvalidAssumptionsError),
        ],
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue, error: type) -> None:
        with pytest.raises(ValidationError) as caught:
            ItemUsage.model_validate({field: value})

        assert errors_of(caught.value) == [error.__name__]

    def test_a_usage_that_is_not_a_mapping_is_rejected(self) -> None:
        with pytest.raises(ValidationError) as caught:
            UsageItem.model_validate({"label": "x", "unit": "hour", "quantity": 1, "usage": "instances"})

        assert errors_of(caught.value) == [InvalidUsageError.__name__]

    def test_a_profile_reads_its_own_assumptions(self) -> None:
        profile = UsageProfile.model_validate({"name": "MVP", "assumptions": {"users": 500}})

        assert profile.assumptions == UsageAssumptions(users=500)


class TestExclusiveServiceFields:
    def test_an_item_reads_its_fallbacks_and_optional_flag(self) -> None:
        item = UsageItem.model_validate(
            {
                "label": "Documents",
                "unit": "hour",
                "quantity": 730,
                "optional": True,
                "fallbacks": [{"label": "Replica set", "unit": "hour", "quantity": 2190}],
            }
        )

        assert item.optional
        assert [fallback.label for fallback in item.fallbacks] == ["Replica set"]

    @pytest.mark.parametrize(
        "fallbacks",
        [
            "a replica set",
            [{"label": "A", "unit": "hour", "quantity": 1}, {"label": "A", "unit": "hour", "quantity": 2}],
            [
                {
                    "label": "A",
                    "unit": "hour",
                    "quantity": 1,
                    "fallbacks": [{"label": "B", "unit": "hour", "quantity": 1}],
                }
            ],
        ],
    )
    def test_bad_fallbacks_raise_their_error(self, fallbacks: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            UsageItem.model_validate({"label": "x", "unit": "hour", "quantity": 1, "fallbacks": fallbacks})

        assert InvalidFallbacksError.__name__ in errors_of(caught.value)

    def test_a_bad_optional_flag_raises_its_error(self) -> None:
        with pytest.raises(ValidationError) as caught:
            UsageItem.model_validate({"label": "x", "unit": "hour", "quantity": 1, "optional": "sometimes"})

        assert errors_of(caught.value) == [InvalidOptionalError.__name__]
