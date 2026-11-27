from __future__ import annotations

from typing import Dict, List

import pytest
from pydantic import ValidationError

from models.markets.field_check import RawValue
from models.pricing.credibility.cost_reference import CostReference
from models.pricing.credibility.credibility_check import CredibilityCheck
from models.pricing.credibility.reference_item import ReferenceItem
from models.pricing.enums import Comparability, CredibilityVerdict, ReferenceMethod
from models.pricing.exception import InvalidCostReferenceError, InvalidCredibilityCheckError, InvalidReferenceItemError

RAW: Dict[str, RawValue] = {
    "reference_key": "k",
    "profile": "Small web application",
    "provider": "amazon-web-services",
    "region": "eu-west-3",
    "monthly_usd": 76.62,
    "method": "recomputed-official-prices",
    "items": [
        {
            "label": "Web servers",
            "sku": "t4g.medium",
            "unit_price": 0.0376,
            "unit": "hour",
            "quantity": 1460,
            "subtotal_usd": 54.9,
        }
    ],
    "retrieved": "2026-11-27",
    "comparability": "exact",
}


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


class TestCostReference:
    def test_a_reference_is_read_with_its_items(self) -> None:
        reference = CostReference.model_validate(RAW)

        assert reference.method is ReferenceMethod.RECOMPUTED
        assert reference.comparability is Comparability.EXACT
        assert reference.items[0] == ReferenceItem(
            label="Web servers", sku="t4g.medium", unit_price=0.0376, unit="hour", quantity=1460, subtotal_usd=54.9
        )

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("provider", "redcentric"),
            ("monthly_usd", -1),
            ("method", "guessed"),
            ("retrieved", "yesterday"),
            ("comparability", "same"),
        ],
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            CostReference.model_validate({**RAW, field: value})

        assert errors_of(caught.value) == [InvalidCostReferenceError.__name__]

    def test_a_bad_item_raises_its_error(self) -> None:
        with pytest.raises(ValidationError) as caught:
            ReferenceItem.model_validate({"label": "", "unit_price": 1})

        assert errors_of(caught.value) == [InvalidReferenceItemError.__name__]


class TestCredibilityCheck:
    def test_a_check_without_simulation_keeps_no_deviation(self) -> None:
        check = CredibilityCheck.model_validate(
            {
                "profile": "Data archive",
                "provider": "scaleway",
                "region": "fr-par",
                "reference_usd": 100,
                "verdict": "not-simulated",
                "comparability": "loose",
            }
        )

        assert (check.simulated_usd, check.deviation, check.verdict) == (None, None, CredibilityVerdict.NOT_SIMULATED)

    def test_a_bad_verdict_raises_its_error(self) -> None:
        with pytest.raises(ValidationError) as caught:
            CredibilityCheck.model_validate(
                {
                    "profile": "x",
                    "provider": "scaleway",
                    "region": "r",
                    "reference_usd": 1,
                    "verdict": "fine",
                    "comparability": "exact",
                }
            )

        assert errors_of(caught.value) == [InvalidCredibilityCheckError.__name__]
