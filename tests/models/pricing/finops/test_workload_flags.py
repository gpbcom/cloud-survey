from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from conftest import errors_of
from models.cloud.enums import StorageAccess
from models.cloud.prices.exception import InvalidAccessError, InvalidOfficeHoursError, InvalidWorkloadFlagError
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.markets.field_check import RawValue


class TestWorkloadFlags:
    def test_the_flags_and_office_hours_layer_like_every_assumption(self) -> None:
        stage = UsageAssumptions(scheduled=True, office_hours_per_day=12)
        item = UsageAssumptions(interruptible=True)

        layered = item.over(stage.over(UsageAssumptions()))

        assert (layered.flag("interruptible"), layered.flag("scheduled"), layered.flag("own_licences")) == (
            True,
            True,
            False,
        )
        assert (layered.value("office_hours_per_day"), layered.value("office_days")) == (12.0, 21.7)

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [
            ("interruptible", "often", InvalidWorkloadFlagError),
            ("own_licences", 1, InvalidWorkloadFlagError),
            ("office_hours_per_day", 40, InvalidOfficeHoursError),
        ],
    )
    def test_a_bad_flag_raises_its_error(self, field: str, value: RawValue, error: type) -> None:
        with pytest.raises(ValidationError) as caught:
            UsageAssumptions.model_validate({field: value})

        assert errors_of(caught.value) == [error.__name__]

    def test_a_storage_item_says_how_often_its_data_is_read(self) -> None:
        item = UsageItem(
            label="Logs", concept="Object storage", unit="gib-month", quantity=Decimal(10), access="archive"
        )

        assert item.access == StorageAccess.ARCHIVE
        with pytest.raises(ValidationError) as caught:
            UsageItem(label="Logs", concept="Object storage", unit="gib-month", quantity=Decimal(10), access="tepid")
        assert errors_of(caught.value) == [InvalidAccessError.__name__]
