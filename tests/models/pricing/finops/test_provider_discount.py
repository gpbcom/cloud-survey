from __future__ import annotations

import pytest
from pydantic import ValidationError

from conftest import errors_of
from models.cloud.enums import CloudProvider
from models.markets.field_check import RawValue
from models.pricing.exception import (
    InvalidProviderDiscountError,
)
from models.pricing.finops.provider_discount import ProviderDiscount


class TestProviderDiscount:
    def test_an_enabled_discount_lowers_the_list_price(self) -> None:
        discount = ProviderDiscount(provider=CloudProvider.AWS, percent=8, enabled=True, note="EDP 2026")

        assert discount.factor() == pytest.approx(0.92)

    def test_a_disabled_discount_keeps_the_list_price(self) -> None:
        assert ProviderDiscount(provider=CloudProvider.AWS, percent=8).factor() == 1.0

    @pytest.mark.parametrize(("field", "value"), [("percent", 95), ("provider", "nimbus"), ("enabled", "yes")])
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            ProviderDiscount.model_validate({"provider": "amazon-web-services", field: value})

        assert errors_of(caught.value) == [InvalidProviderDiscountError.__name__]
