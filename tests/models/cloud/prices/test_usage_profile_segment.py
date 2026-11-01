from __future__ import annotations

from typing import Dict

import pytest
from pydantic import BaseModel, JsonValue, ValidationError

from models.cloud.enums import CompanySegment, PriceOrigin
from models.cloud.prices import exception as errors
from models.cloud.prices.profiles.usage_profile import UsageProfile

PROFILE: Dict[str, JsonValue] = {
    "name": "Startup MVP SaaS",
    "segment": "startup",
    "employees": "1-10",
    "items": [{"label": "Application server", "concept": "Virtual machines", "unit": "hour", "quantity": 730}],
}


def error_of(model: type[BaseModel], data: Dict[str, JsonValue]) -> type[Exception]:
    with pytest.raises(ValidationError) as caught:
        model.model_validate(data)
    error = caught.value.errors()[0].get("ctx", {}).get("error")
    assert isinstance(error, errors.PriceModelError), caught.value
    return type(error)


class TestCompanySegment:
    def test_the_segments_go_from_startups_to_the_public_sector(self) -> None:
        assert [segment.value for segment in CompanySegment] == [
            "startup",
            "scale-up",
            "sme",
            "mid-market",
            "large-enterprise",
            "public-sector",
        ]


class TestUsageProfileSegment:
    def test_the_segment_and_the_size_are_read(self) -> None:
        profile = UsageProfile.model_validate(PROFILE)

        assert profile.segment is CompanySegment.STARTUP
        assert profile.employees == "1-10"
        assert profile.origin is PriceOrigin.USER

    def test_a_profile_needs_no_segment_nor_size(self) -> None:
        profile = UsageProfile.model_validate({"name": "Web app"})

        assert profile.segment is None
        assert profile.employees == ""

    @pytest.mark.parametrize("segment", [None, "", "  "])
    def test_an_empty_segment_is_none(self, segment: JsonValue) -> None:
        assert UsageProfile.model_validate({**PROFILE, "segment": segment}).segment is None

    def test_a_segment_member_and_a_padded_size_are_accepted(self) -> None:
        profile = UsageProfile(name="Web app", segment=CompanySegment.SME, employees="  10-50  ")

        assert profile.segment is CompanySegment.SME
        assert profile.employees == "10-50"

    def test_a_profile_is_dumped_with_its_segment(self) -> None:
        dumped = UsageProfile.model_validate(PROFILE).model_dump(mode="json")

        assert dumped["segment"] == "startup"
        assert dumped["employees"] == "1-10"

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [
            ("segment", "enterprise", errors.InvalidSegmentError),
            ("segment", 3, errors.InvalidSegmentError),
            ("employees", "x" * 41, errors.InvalidEmployeesError),
            ("employees", 50, errors.InvalidEmployeesError),
            ("employees", None, errors.InvalidEmployeesError),
        ],
    )
    def test_each_field_raises_its_own_error(self, field: str, value: JsonValue, error: type[Exception]) -> None:
        assert error_of(UsageProfile, {**PROFILE, field: value}) is error

    def test_the_errors_name_their_field(self) -> None:
        assert str(errors.InvalidSegmentError("huge", "one of startup")) == (
            "The company segment 'huge' is invalid: one of startup is expected."
        )
        assert errors.InvalidEmployeesError("x", "a text").FIELD == "company size"
