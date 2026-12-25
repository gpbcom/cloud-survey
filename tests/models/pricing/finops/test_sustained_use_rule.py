from __future__ import annotations

import pytest
from pydantic import ValidationError

from conftest import errors_of
from models.cloud.enums import CloudProvider
from models.markets.field_check import RawValue
from models.pricing.exception import (
    InvalidSustainedUseRuleError,
)
from models.pricing.finops.sustained_use_rule import SustainedUseRule

N1_RATES = [1.0, 0.8, 0.6, 0.4]


class TestSustainedUseRule:
    def rule(self) -> SustainedUseRule:
        return SustainedUseRule(provider=CloudProvider.GCP, pattern=r"\bN1\b", rates=N1_RATES)

    def test_an_always_on_machine_gets_the_whole_discount(self) -> None:
        assert self.rule().factor(1.0) == pytest.approx(0.7)

    def test_half_a_month_gets_the_first_two_quarters(self) -> None:
        assert self.rule().factor(0.5) == pytest.approx(0.9)

    def test_a_quarter_of_a_month_gets_nothing(self) -> None:
        assert self.rule().factor(0.25) == pytest.approx(1.0)
        assert self.rule().factor(0.0) == 1.0

    def test_the_rule_matches_its_provider_and_pattern_only(self) -> None:
        rule = self.rule()

        assert rule.matches(CloudProvider.GCP, "N1 Predefined Instance Core")
        assert not rule.matches(CloudProvider.GCP, "E2 Instance Core")
        assert not rule.matches(CloudProvider.AWS, "N1 Predefined Instance Core")

    @pytest.mark.parametrize(("field", "value"), [("pattern", "(unclosed"), ("rates", [1.2]), ("rates", [])])
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        raw = {"provider": "google-cloud-platform", "pattern": "N1", "rates": N1_RATES, field: value}
        with pytest.raises(ValidationError) as caught:
            SustainedUseRule.model_validate(raw)

        assert errors_of(caught.value) == [InvalidSustainedUseRuleError.__name__]
